"""Dataclass models that map to SQLite rows."""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any


def _new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class Stream:
    """A single live-stream channel."""

    id: str = field(default_factory=_new_id)
    name: str = "Untitled"
    platform: str = "Custom"  # YouTube, TikTok, Facebook, Twitch, Kick, Custom
    rtmp_url: str = ""
    # Note: stream_key is not stored here; it lives in CredentialStore by id.
    video_source: str = ""        # file path or playlist id
    source_type: str = "file"     # "file" | "playlist"
    encoder_preset: str = "medium"  # low/medium/high/ultra
    bitrate_kbps: int = 3500
    audio_bitrate_kbps: int = 128
    resolution: str = "1280x720"
    fps: int = 30
    encoder: str = "auto"  # auto/libx264/h264_nvenc/h264_amf/h264_qsv
    loop: bool = True
    shuffle: bool = False
    background_music: str = ""
    background_music_volume: float = 0.6
    mute_original_audio: bool = False
    auto_restart: bool = True
    enabled: bool = True
    watermark_path: str = ""
    overlay_text: str = ""
    extra_ffmpeg_args: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Stream":
        # SQLite stores bools as ints
        kwargs = dict(row)
        for k in ("loop", "shuffle", "mute_original_audio", "auto_restart", "enabled"):
            if k in kwargs and kwargs[k] is not None:
                kwargs[k] = bool(kwargs[k])
        return cls(**kwargs)


@dataclass
class Playlist:
    id: str = field(default_factory=_new_id)
    name: str = "Playlist"
    shuffle: bool = False
    loop: bool = True
    created_at: float = field(default_factory=time.time)

    def to_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Playlist":
        kwargs = dict(row)
        for k in ("shuffle", "loop"):
            if k in kwargs and kwargs[k] is not None:
                kwargs[k] = bool(kwargs[k])
        return cls(**kwargs)


@dataclass
class PlaylistItem:
    id: str = field(default_factory=_new_id)
    playlist_id: str = ""
    file_path: str = ""
    duration_s: float = 0.0
    position: int = 0

    def to_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "PlaylistItem":
        return cls(**row)


@dataclass
class Schedule:
    id: str = field(default_factory=_new_id)
    stream_id: str = ""
    # ISO 8601 timestamp for one-shot, or HH:MM for recurring
    start_at: str = ""
    duration_minutes: int = 60
    repeat: str = "once"  # once | daily | weekly
    weekdays: str = ""    # CSV of weekday ints (0=Mon..6=Sun) for weekly
    enabled: bool = True
    created_at: float = field(default_factory=time.time)
    next_run_at: float = 0.0

    def to_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Schedule":
        kwargs = dict(row)
        if "enabled" in kwargs and kwargs["enabled"] is not None:
            kwargs["enabled"] = bool(kwargs["enabled"])
        return cls(**kwargs)


@dataclass
class StreamHistoryEntry:
    id: str = field(default_factory=_new_id)
    stream_id: str = ""
    started_at: float = 0.0
    ended_at: float = 0.0
    status: str = "ok"  # ok | failed | crashed | stopped
    bytes_sent: int = 0
    avg_bitrate_kbps: float = 0.0
    avg_fps: float = 0.0
    dropped_frames: int = 0
    error_message: str = ""

    @property
    def duration_s(self) -> float:
        if self.ended_at and self.started_at:
            return max(0.0, self.ended_at - self.started_at)
        return 0.0

    def to_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "StreamHistoryEntry":
        return cls(**row)


def dumps(obj: Any) -> str:
    """JSON encode a dataclass/dict for export."""
    if hasattr(obj, "to_row"):
        return json.dumps(obj.to_row())
    return json.dumps(obj)
