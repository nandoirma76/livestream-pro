"""Roll-ups over the stream_history table."""
from __future__ import annotations

import time
from dataclasses import dataclass

from modules.database.db import Database
from modules.database.models import StreamHistoryEntry


@dataclass(frozen=True)
class AnalyticsSummary:
    total_sessions: int
    total_duration_s: float
    total_bytes_sent: int
    avg_fps: float
    avg_bitrate_kbps: float
    failed_count: int
    crashed_count: int
    longest_session_s: float
    last_session_at: float


class Analytics:
    def __init__(self, db: Database) -> None:
        self._db = db

    def summary(self) -> AnalyticsSummary:
        rows: list[StreamHistoryEntry] = self._db.recent_history(limit=5000)
        if not rows:
            return AnalyticsSummary(0, 0.0, 0, 0.0, 0.0, 0, 0, 0.0, 0.0)

        total_duration = 0.0
        total_bytes = 0
        fps_acc = 0.0
        fps_n = 0
        br_acc = 0.0
        br_n = 0
        failed = 0
        crashed = 0
        longest = 0.0
        last_session_at = 0.0
        for r in rows:
            duration = r.duration_s
            total_duration += duration
            longest = max(longest, duration)
            total_bytes += r.bytes_sent
            if r.avg_fps:
                fps_acc += r.avg_fps
                fps_n += 1
            if r.avg_bitrate_kbps:
                br_acc += r.avg_bitrate_kbps
                br_n += 1
            if r.status == "failed":
                failed += 1
            elif r.status == "crashed":
                crashed += 1
            last_session_at = max(last_session_at, r.started_at)

        return AnalyticsSummary(
            total_sessions=len(rows),
            total_duration_s=total_duration,
            total_bytes_sent=total_bytes,
            avg_fps=(fps_acc / fps_n) if fps_n else 0.0,
            avg_bitrate_kbps=(br_acc / br_n) if br_n else 0.0,
            failed_count=failed,
            crashed_count=crashed,
            longest_session_s=longest,
            last_session_at=last_session_at,
        )

    def history_for(self, stream_id: str, limit: int = 50) -> list[StreamHistoryEntry]:
        return self._db.history_for(stream_id, limit=limit)

    def recent(self, limit: int = 200) -> list[StreamHistoryEntry]:
        return self._db.recent_history(limit=limit)

    @staticmethod
    def format_duration(seconds: float) -> str:
        seconds = int(seconds)
        d, rem = divmod(seconds, 86400)
        h, rem = divmod(rem, 3600)
        m, s = divmod(rem, 60)
        if d:
            return f"{d}d {h:02d}h {m:02d}m"
        return f"{h:02d}:{m:02d}:{s:02d}"

    @staticmethod
    def format_bytes(num: float) -> str:
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if num < 1024:
                return f"{num:.1f} {unit}"
            num /= 1024
        return f"{num:.1f} PB"

    @staticmethod
    def now() -> float:
        return time.time()
