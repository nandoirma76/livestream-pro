"""Subprocess wrapper around an FFmpeg streaming session.

* Spawns FFmpeg with the prepared argv.
* Reads ``-progress pipe:1`` lines on stdout to populate live metrics.
* Captures stderr (which is where FFmpeg writes its human-readable log) and
  pipes it both to the application log and to subscribers (the *Logs* view).
* Provides start/stop/restart/wait helpers.

Designed to live in its own thread per stream; uses ``threading.Thread`` for
the stdout/stderr readers and exposes thread-safe snapshots of metrics.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Sequence

from modules.applog.logger import get_logger

log = get_logger("ffmpeg.process")


class StreamProcessState(str, Enum):
    IDLE = "idle"
    STARTING = "starting"
    LIVE = "live"
    STOPPING = "stopping"
    STOPPED = "stopped"
    CRASHED = "crashed"


@dataclass
class StreamMetrics:
    started_at: float = 0.0
    last_update: float = 0.0
    frames: int = 0
    fps: float = 0.0
    bitrate_kbps: float = 0.0
    total_size_bytes: int = 0
    out_time_us: int = 0
    dropped_frames: int = 0
    speed: float = 0.0
    last_error: str = ""

    @property
    def duration_s(self) -> float:
        if not self.started_at:
            return 0.0
        return max(0.0, time.time() - self.started_at)


_PROGRESS_KEYS = {
    "frame", "fps", "bitrate", "total_size", "out_time_us",
    "drop_frames", "speed", "progress",
}


_BITRATE_RE = re.compile(r"([0-9.]+)\s*kbits/s", re.IGNORECASE)


class StreamProcess:
    """One FFmpeg process; reusable across restarts via :meth:`start`."""

    def __init__(
        self,
        argv: Sequence[str],
        *,
        name: str = "stream",
        work_dir: Path | None = None,
        on_state_change: Callable[[StreamProcessState], None] | None = None,
        on_log_line: Callable[[str], None] | None = None,
        on_metrics: Callable[[StreamMetrics], None] | None = None,
    ) -> None:
        self._argv = list(argv)
        self._name = name
        self._work_dir = work_dir
        self._proc: subprocess.Popen[str] | None = None
        self._state = StreamProcessState.IDLE
        self._state_lock = threading.RLock()
        self._metrics = StreamMetrics()
        self._metrics_lock = threading.RLock()
        self._stdout_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self._wait_thread: threading.Thread | None = None
        self._on_state = on_state_change or (lambda _: None)
        self._on_log = on_log_line or (lambda _: None)
        self._on_metrics = on_metrics or (lambda _: None)

    # ---------- public API ----------
    @property
    def state(self) -> StreamProcessState:
        with self._state_lock:
            return self._state

    @property
    def name(self) -> str:
        return self._name

    @property
    def argv(self) -> list[str]:
        return list(self._argv)

    def metrics_snapshot(self) -> StreamMetrics:
        with self._metrics_lock:
            return StreamMetrics(**self._metrics.__dict__)

    def start(self) -> None:
        with self._state_lock:
            if self._state in (StreamProcessState.STARTING, StreamProcessState.LIVE):
                log.debug("[%s] start() called but already %s", self._name, self._state)
                return
            self._set_state(StreamProcessState.STARTING)

        log.info("[%s] launching FFmpeg ...", self._name)
        try:
            creationflags = 0
            preexec_fn = None
            if sys.platform == "win32":
                creationflags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
            else:
                preexec_fn = os.setsid  # so we can SIGTERM the whole group
            self._proc = subprocess.Popen(
                self._argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                cwd=str(self._work_dir) if self._work_dir else None,
                text=True,
                bufsize=1,
                creationflags=creationflags,
                preexec_fn=preexec_fn,
            )
        except (OSError, ValueError) as exc:
            log.error("[%s] failed to spawn FFmpeg: %s", self._name, exc)
            with self._metrics_lock:
                self._metrics.last_error = str(exc)
            self._set_state(StreamProcessState.CRASHED)
            return

        with self._metrics_lock:
            self._metrics = StreamMetrics(started_at=time.time(), last_update=time.time())
        self._set_state(StreamProcessState.LIVE)

        self._stdout_thread = threading.Thread(
            target=self._read_progress, name=f"{self._name}-stdout", daemon=True,
        )
        self._stderr_thread = threading.Thread(
            target=self._read_stderr, name=f"{self._name}-stderr", daemon=True,
        )
        self._wait_thread = threading.Thread(
            target=self._wait_for_exit, name=f"{self._name}-wait", daemon=True,
        )
        self._stdout_thread.start()
        self._stderr_thread.start()
        self._wait_thread.start()

    def stop(self, timeout: float = 8.0) -> None:
        with self._state_lock:
            if self._state in (StreamProcessState.IDLE, StreamProcessState.STOPPED):
                return
            self._set_state(StreamProcessState.STOPPING)

        proc = self._proc
        if proc is None:
            self._set_state(StreamProcessState.STOPPED)
            return

        log.info("[%s] stopping FFmpeg (pid=%s) ...", self._name, proc.pid)
        try:
            if sys.platform == "win32":
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, OSError):
            pass

        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            log.warning("[%s] FFmpeg did not exit; killing.", self._name)
            try:
                if sys.platform == "win32":
                    proc.kill()
                else:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, OSError):
                pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass

        self._set_state(StreamProcessState.STOPPED)

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    # ---------- internals ----------
    def _set_state(self, state: StreamProcessState) -> None:
        with self._state_lock:
            if self._state == state:
                return
            self._state = state
        log.debug("[%s] state -> %s", self._name, state.value)
        try:
            self._on_state(state)
        except Exception:  # noqa: BLE001
            log.exception("on_state_change subscriber raised")

    def _read_progress(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        scratch: dict[str, str] = {}
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            if "=" not in line:
                continue
            k, _, v = line.partition("=")
            scratch[k.strip()] = v.strip()
            if k.strip() != "progress":
                continue
            # End of a progress chunk
            self._apply_progress(scratch)
            scratch = {}

    def _apply_progress(self, fields: dict[str, str]) -> None:
        with self._metrics_lock:
            m = self._metrics
            try:
                if "frame" in fields:
                    m.frames = int(fields["frame"])
                if "fps" in fields:
                    m.fps = float(fields["fps"])
                if "bitrate" in fields:
                    match = _BITRATE_RE.search(fields["bitrate"])
                    if match:
                        m.bitrate_kbps = float(match.group(1))
                if "total_size" in fields:
                    m.total_size_bytes = int(fields["total_size"])
                if "out_time_us" in fields:
                    m.out_time_us = int(fields["out_time_us"])
                if "drop_frames" in fields:
                    m.dropped_frames = int(fields["drop_frames"])
                if "speed" in fields:
                    raw_speed = fields["speed"].rstrip("x")
                    if raw_speed not in {"N/A", ""}:
                        try:
                            m.speed = float(raw_speed)
                        except ValueError:
                            pass
            except ValueError:
                pass
            m.last_update = time.time()
            snap = StreamMetrics(**m.__dict__)
        try:
            self._on_metrics(snap)
        except Exception:  # noqa: BLE001
            log.exception("on_metrics subscriber raised")

    def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        for raw in proc.stderr:
            line = raw.rstrip()
            if not line:
                continue
            if any(tag in line.lower() for tag in ("error", "failed", "could not", "invalid")):
                log.warning("[%s] %s", self._name, line)
                with self._metrics_lock:
                    self._metrics.last_error = line[-240:]
            else:
                log.debug("[%s] %s", self._name, line)
            try:
                self._on_log(line)
            except Exception:  # noqa: BLE001
                log.exception("on_log_line subscriber raised")

    def _wait_for_exit(self) -> None:
        proc = self._proc
        if proc is None:
            return
        rc = proc.wait()
        log.info("[%s] FFmpeg exited rc=%s", self._name, rc)
        with self._state_lock:
            if self._state == StreamProcessState.STOPPING:
                self._set_state(StreamProcessState.STOPPED)
            else:
                if rc == 0:
                    self._set_state(StreamProcessState.STOPPED)
                else:
                    self._set_state(StreamProcessState.CRASHED)
