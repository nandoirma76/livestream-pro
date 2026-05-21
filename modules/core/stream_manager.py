"""Orchestrates many concurrent FFmpeg streaming sessions.

Each ``Stream`` row in the DB can have at most one ``StreamRuntime`` (the
live wrapper around a StreamProcess). The manager exposes start/stop/restart
operations plus snapshots for the UI.

The manager is thread-safe; it is mutated from:

* the UI thread (start/stop/restart buttons),
* the scheduler thread (auto start/stop),
* the watchdog thread (auto restart).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Iterable

from modules.applog.logger import get_logger
from modules.database.db import Database
from modules.database.models import Stream, StreamHistoryEntry
from modules.ffmpeg_manager.encoder import (
    ENCODER_PRESETS,
    build_stream_command,
)
from modules.ffmpeg_manager.ffmpeg_locator import FFmpegLocator
from modules.ffmpeg_manager.gpu_detector import GpuDetector
from modules.ffmpeg_manager.stream_process import (
    StreamMetrics,
    StreamProcess,
    StreamProcessState,
)
from modules.notifications.notify import NotificationCenter
from modules.playlist.playlist_manager import PlaylistManager
from modules.security.crypto import CredentialStore

log = get_logger("core.stream_manager")


class StreamStatus(str, Enum):
    IDLE = "idle"
    STARTING = "starting"
    LIVE = "live"
    RECONNECTING = "reconnecting"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass
class StreamRuntime:
    stream: Stream
    process: StreamProcess | None
    status: StreamStatus
    history_id: str = ""
    last_started_at: float = 0.0
    bytes_at_start: int = 0


class StreamManager:
    def __init__(
        self,
        *,
        db: Database,
        credentials: CredentialStore,
        playlists: PlaylistManager,
        locator: FFmpegLocator,
        gpu: GpuDetector,
        notifications: NotificationCenter,
        project_root: Path,
    ) -> None:
        self._db = db
        self._cred = credentials
        self._playlists = playlists
        self._locator = locator
        self._gpu = gpu
        self._notify = notifications
        self._root = project_root
        self._runtimes: dict[str, StreamRuntime] = {}
        self._lock = RLock()

    # ---------- DB CRUD ----------
    def list_streams(self) -> list[Stream]:
        return self._db.list_streams()

    def get(self, stream_id: str) -> Stream | None:
        return self._db.get_stream(stream_id)

    def save(self, stream: Stream, *, stream_key: str | None = None) -> Stream:
        self._db.upsert_stream(stream)
        if stream_key is not None:
            self._cred.set(stream.id, {"stream_key": stream_key, "rtmp_url": stream.rtmp_url})
        else:
            # Make sure credentials at least has the rtmp_url cached
            payload = self._cred.get(stream.id)
            payload["rtmp_url"] = stream.rtmp_url
            payload.setdefault("stream_key", "")
            self._cred.set(stream.id, payload)
        return stream

    def delete(self, stream_id: str) -> None:
        self.stop(stream_id)
        self._db.delete_stream(stream_id)
        self._cred.delete(stream_id)
        with self._lock:
            self._runtimes.pop(stream_id, None)

    def stream_key(self, stream_id: str) -> str:
        return self._cred.get(stream_id).get("stream_key", "")

    def has_stream_key(self, stream_id: str) -> bool:
        return bool(self.stream_key(stream_id))

    # ---------- snapshots ----------
    def runtime(self, stream_id: str) -> StreamRuntime | None:
        with self._lock:
            return self._runtimes.get(stream_id)

    def runtimes(self) -> list[StreamRuntime]:
        with self._lock:
            return list(self._runtimes.values())

    def status(self, stream_id: str) -> StreamStatus:
        rt = self.runtime(stream_id)
        return rt.status if rt else StreamStatus.IDLE

    def metrics(self, stream_id: str) -> StreamMetrics | None:
        rt = self.runtime(stream_id)
        if rt and rt.process:
            return rt.process.metrics_snapshot()
        return None

    def frames(self, stream_id: str) -> int:
        m = self.metrics(stream_id)
        return m.frames if m else 0

    def process_state(self, stream_id: str) -> StreamProcessState | None:
        rt = self.runtime(stream_id)
        if rt and rt.process:
            return rt.process.state
        return None

    def enabled_live_targets(self) -> list[str]:
        """Stream IDs that the watchdog should ensure stay live."""
        out: list[str] = []
        with self._lock:
            for sid, rt in self._runtimes.items():
                if rt.stream.auto_restart and rt.status in (
                    StreamStatus.LIVE,
                    StreamStatus.STARTING,
                    StreamStatus.RECONNECTING,
                ):
                    out.append(sid)
        return out

    # ---------- operations ----------
    def start(self, stream_id: str) -> None:
        stream = self._db.get_stream(stream_id)
        if stream is None:
            log.warning("start(): stream %s not found", stream_id)
            return
        key = self.stream_key(stream_id)
        if not key:
            self._notify.error(
                f"Cannot start '{stream.name}'",
                "Stream key is missing. Set it in Live Manager → Edit.",
            )
            return
        try:
            input_path = self._resolve_input(stream)
        except ValueError as exc:
            self._notify.error(f"Cannot start '{stream.name}'", str(exc))
            return

        try:
            ffmpeg_path = self._locator.find().path
        except Exception as exc:  # noqa: BLE001
            self._notify.error(
                "FFmpeg not found",
                "Install FFmpeg from Settings → FFmpeg first.",
            )
            log.error("FFmpeg lookup failed: %s", exc)
            return

        encoder = stream.encoder
        if encoder in ("", "auto"):
            encoder = self._gpu.detect().best_h264

        preset = ENCODER_PRESETS.get(stream.encoder_preset.lower())
        width, height = _parse_resolution(stream.resolution)
        fps = stream.fps or (preset.fps if preset else 30)
        bitrate = stream.bitrate_kbps or (preset.bitrate_kbps if preset else 3500)
        abitrate = stream.audio_bitrate_kbps or (preset.audio_bitrate_kbps if preset else 128)

        argv = build_stream_command(
            ffmpeg_path=ffmpeg_path,
            input_path=input_path,
            rtmp_url=stream.rtmp_url,
            stream_key=key,
            encoder=encoder,
            width=width, height=height, fps=fps,
            bitrate_kbps=bitrate, audio_bitrate_kbps=abitrate,
            loop=stream.loop,
            mute_original_audio=stream.mute_original_audio,
            background_music=stream.background_music or None,
            background_music_volume=stream.background_music_volume,
            watermark_path=stream.watermark_path or None,
            overlay_text=stream.overlay_text or None,
            extra_args=_split_extra(stream.extra_ffmpeg_args),
        )

        with self._lock:
            existing = self._runtimes.get(stream_id)
            if existing and existing.process and existing.process.is_alive():
                log.debug("[%s] already live, skip start", stream.name)
                return
            proc = StreamProcess(
                argv=argv,
                name=stream.name,
                work_dir=self._stream_workdir(stream),
                on_state_change=lambda st, sid=stream_id: self._on_state_change(sid, st),
            )
            history = StreamHistoryEntry(stream_id=stream_id, started_at=time.time(), status="ok")
            self._db.append_history(history)
            rt = StreamRuntime(
                stream=stream,
                process=proc,
                status=StreamStatus.STARTING,
                history_id=history.id,
                last_started_at=time.time(),
            )
            self._runtimes[stream_id] = rt

        log.info("[%s] starting (encoder=%s preset=%s %sx%s@%d)",
                 stream.name, encoder, stream.encoder_preset, width, height, fps)
        proc.start()
        self._notify.info(f"Starting '{stream.name}'", f"→ {stream.platform}")

    def stop(self, stream_id: str) -> None:
        with self._lock:
            rt = self._runtimes.get(stream_id)
            if rt is None or rt.process is None:
                return
            rt.status = StreamStatus.STOPPING
        log.info("[%s] stopping", rt.stream.name)
        rt.process.stop()
        self._finalize_history(stream_id, status="stopped")

    def restart(self, stream_id: str, reason: str = "manual restart") -> None:
        log.info("[%s] restart (%s)", stream_id, reason)
        self.stop(stream_id)
        time.sleep(0.3)
        self.start(stream_id)

    def start_many(self, stream_ids: Iterable[str]) -> None:
        for sid in stream_ids:
            self.start(sid)

    def stop_many(self, stream_ids: Iterable[str]) -> None:
        for sid in stream_ids:
            self.stop(sid)

    def stop_all(self) -> None:
        with self._lock:
            sids = list(self._runtimes.keys())
        for sid in sids:
            self.stop(sid)

    # ---------- internals ----------
    def _resolve_input(self, stream: Stream) -> str:
        if not stream.video_source:
            raise ValueError("No video source set")
        if stream.source_type == "playlist":
            concat = self._playlists.materialize_concat_file(
                stream.video_source, shuffle=stream.shuffle
            )
            return f"concat:{concat.as_posix()}"
        path = Path(stream.video_source)
        if not path.exists():
            raise ValueError(f"Video file not found: {path}")
        return str(path)

    def _stream_workdir(self, stream: Stream) -> Path:
        d = self._root / "streams" / stream.id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _on_state_change(self, stream_id: str, state: StreamProcessState) -> None:
        with self._lock:
            rt = self._runtimes.get(stream_id)
            if rt is None:
                return
            old = rt.status
            new_status = _map_state(state)
            rt.status = new_status

        log.debug("[%s] proc state %s -> status %s", stream_id, state.value, new_status.value)

        if new_status == StreamStatus.LIVE and old != StreamStatus.LIVE:
            self._notify.success(f"LIVE: {rt.stream.name}", rt.stream.platform)
        elif new_status == StreamStatus.ERROR:
            metrics = rt.process.metrics_snapshot() if rt.process else None
            err = metrics.last_error if metrics else "Stream crashed"
            self._notify.error(f"Stream crashed: {rt.stream.name}", err)
            self._finalize_history(stream_id, status="crashed", error=err)
        elif new_status == StreamStatus.STOPPED and old != StreamStatus.STOPPED:
            self._finalize_history(stream_id, status="stopped")

    def _finalize_history(self, stream_id: str, *, status: str, error: str = "") -> None:
        with self._lock:
            rt = self._runtimes.get(stream_id)
            if rt is None or not rt.history_id:
                return
            metrics = rt.process.metrics_snapshot() if rt.process else StreamMetrics()
            entry = StreamHistoryEntry(
                id=rt.history_id,
                stream_id=stream_id,
                started_at=rt.last_started_at,
                ended_at=time.time(),
                status=status,
                bytes_sent=metrics.total_size_bytes,
                avg_bitrate_kbps=metrics.bitrate_kbps,
                avg_fps=metrics.fps,
                dropped_frames=metrics.dropped_frames,
                error_message=error,
            )
            try:
                self._db.update_history(entry)
            except Exception:  # noqa: BLE001
                log.exception("Failed to persist history for %s", stream_id)
            rt.history_id = ""


def _parse_resolution(text: str) -> tuple[int, int]:
    try:
        w_str, _, h_str = text.lower().partition("x")
        return int(w_str), int(h_str)
    except (ValueError, AttributeError):
        return 1280, 720


def _split_extra(text: str) -> list[str]:
    return [tok for tok in text.split() if tok]


def _map_state(state: StreamProcessState) -> StreamStatus:
    return {
        StreamProcessState.IDLE: StreamStatus.IDLE,
        StreamProcessState.STARTING: StreamStatus.STARTING,
        StreamProcessState.LIVE: StreamStatus.LIVE,
        StreamProcessState.STOPPING: StreamStatus.STOPPING,
        StreamProcessState.STOPPED: StreamStatus.STOPPED,
        StreamProcessState.CRASHED: StreamStatus.ERROR,
    }.get(state, StreamStatus.IDLE)
