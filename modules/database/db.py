"""SQLite database access with WAL mode and a thread-safe lock.

We use raw SQL rather than an ORM to keep the dependency surface small. The
schema is created lazily on first use and migrated forward by checking
``PRAGMA user_version``.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from modules.applog.logger import get_logger
from modules.database.models import (
    Playlist,
    PlaylistItem,
    Schedule,
    Stream,
    StreamHistoryEntry,
)

log = get_logger("database")


_SCHEMA_VERSION = 1


_CREATE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS streams (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        platform TEXT NOT NULL DEFAULT 'Custom',
        rtmp_url TEXT NOT NULL DEFAULT '',
        video_source TEXT NOT NULL DEFAULT '',
        source_type TEXT NOT NULL DEFAULT 'file',
        encoder_preset TEXT NOT NULL DEFAULT 'medium',
        bitrate_kbps INTEGER NOT NULL DEFAULT 3500,
        audio_bitrate_kbps INTEGER NOT NULL DEFAULT 128,
        resolution TEXT NOT NULL DEFAULT '1280x720',
        fps INTEGER NOT NULL DEFAULT 30,
        encoder TEXT NOT NULL DEFAULT 'auto',
        loop INTEGER NOT NULL DEFAULT 1,
        shuffle INTEGER NOT NULL DEFAULT 0,
        background_music TEXT NOT NULL DEFAULT '',
        background_music_volume REAL NOT NULL DEFAULT 0.6,
        mute_original_audio INTEGER NOT NULL DEFAULT 0,
        auto_restart INTEGER NOT NULL DEFAULT 1,
        enabled INTEGER NOT NULL DEFAULT 1,
        watermark_path TEXT NOT NULL DEFAULT '',
        overlay_text TEXT NOT NULL DEFAULT '',
        extra_ffmpeg_args TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS playlists (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        shuffle INTEGER NOT NULL DEFAULT 0,
        loop INTEGER NOT NULL DEFAULT 1,
        created_at REAL NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS playlist_items (
        id TEXT PRIMARY KEY,
        playlist_id TEXT NOT NULL,
        file_path TEXT NOT NULL,
        duration_s REAL NOT NULL DEFAULT 0,
        position INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS schedules (
        id TEXT PRIMARY KEY,
        stream_id TEXT NOT NULL,
        start_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL DEFAULT 60,
        repeat TEXT NOT NULL DEFAULT 'once',
        weekdays TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1,
        created_at REAL NOT NULL,
        next_run_at REAL NOT NULL DEFAULT 0,
        FOREIGN KEY (stream_id) REFERENCES streams(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS stream_history (
        id TEXT PRIMARY KEY,
        stream_id TEXT NOT NULL,
        started_at REAL NOT NULL,
        ended_at REAL NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'ok',
        bytes_sent INTEGER NOT NULL DEFAULT 0,
        avg_bitrate_kbps REAL NOT NULL DEFAULT 0,
        avg_fps REAL NOT NULL DEFAULT 0,
        dropped_frames INTEGER NOT NULL DEFAULT 0,
        error_message TEXT NOT NULL DEFAULT ''
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_playlist_items_playlist ON playlist_items(playlist_id, position)",
    "CREATE INDEX IF NOT EXISTS idx_schedules_stream ON schedules(stream_id)",
    "CREATE INDEX IF NOT EXISTS idx_stream_history_stream ON stream_history(stream_id, started_at)",
)


class Database:
    """Thin SQLite wrapper. Thread-safe via a re-entrant lock."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(path),
            check_same_thread=False,
            isolation_level=None,  # autocommit; we manage transactions explicitly
            timeout=30.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        log.info("Database opened at %s", path)

    # ---------- public connection helpers ----------
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN")
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.executemany(sql, seq)

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def fetchone(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass

    # ---------- schema ----------
    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            for stmt in _CREATE_STATEMENTS:
                self._conn.execute(stmt)
            self._conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    # =====================================================
    #                       STREAMS
    # =====================================================
    def upsert_stream(self, stream: Stream) -> None:
        stream.updated_at = time.time()
        cols = list(stream.to_row().keys())
        placeholders = ",".join("?" for _ in cols)
        col_names = ",".join(cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "id")
        sql = (
            f"INSERT INTO streams ({col_names}) VALUES ({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}"
        )
        self.execute(sql, [stream.to_row()[c] for c in cols])

    def list_streams(self) -> list[Stream]:
        rows = self.fetchall("SELECT * FROM streams ORDER BY created_at ASC")
        return [Stream.from_row(dict(r)) for r in rows]

    def get_stream(self, stream_id: str) -> Stream | None:
        row = self.fetchone("SELECT * FROM streams WHERE id=?", (stream_id,))
        return Stream.from_row(dict(row)) if row else None

    def delete_stream(self, stream_id: str) -> None:
        with self.transaction() as c:
            c.execute("DELETE FROM stream_history WHERE stream_id=?", (stream_id,))
            c.execute("DELETE FROM schedules WHERE stream_id=?", (stream_id,))
            c.execute("DELETE FROM streams WHERE id=?", (stream_id,))

    # =====================================================
    #                       PLAYLISTS
    # =====================================================
    def upsert_playlist(self, playlist: Playlist) -> None:
        cols = list(playlist.to_row().keys())
        placeholders = ",".join("?" for _ in cols)
        col_names = ",".join(cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "id")
        sql = (
            f"INSERT INTO playlists ({col_names}) VALUES ({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}"
        )
        self.execute(sql, [playlist.to_row()[c] for c in cols])

    def list_playlists(self) -> list[Playlist]:
        rows = self.fetchall("SELECT * FROM playlists ORDER BY created_at ASC")
        return [Playlist.from_row(dict(r)) for r in rows]

    def get_playlist(self, playlist_id: str) -> Playlist | None:
        row = self.fetchone("SELECT * FROM playlists WHERE id=?", (playlist_id,))
        return Playlist.from_row(dict(row)) if row else None

    def delete_playlist(self, playlist_id: str) -> None:
        with self.transaction() as c:
            c.execute("DELETE FROM playlist_items WHERE playlist_id=?", (playlist_id,))
            c.execute("DELETE FROM playlists WHERE id=?", (playlist_id,))

    def replace_playlist_items(
        self, playlist_id: str, items: Sequence[PlaylistItem]
    ) -> None:
        with self.transaction() as c:
            c.execute("DELETE FROM playlist_items WHERE playlist_id=?", (playlist_id,))
            for i, it in enumerate(items):
                it.playlist_id = playlist_id
                it.position = i
                cols = list(it.to_row().keys())
                placeholders = ",".join("?" for _ in cols)
                c.execute(
                    f"INSERT INTO playlist_items ({','.join(cols)}) VALUES ({placeholders})",
                    [it.to_row()[c] for c in cols],
                )

    def list_playlist_items(self, playlist_id: str) -> list[PlaylistItem]:
        rows = self.fetchall(
            "SELECT * FROM playlist_items WHERE playlist_id=? ORDER BY position ASC",
            (playlist_id,),
        )
        return [PlaylistItem.from_row(dict(r)) for r in rows]

    # =====================================================
    #                       SCHEDULES
    # =====================================================
    def upsert_schedule(self, schedule: Schedule) -> None:
        cols = list(schedule.to_row().keys())
        placeholders = ",".join("?" for _ in cols)
        col_names = ",".join(cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "id")
        sql = (
            f"INSERT INTO schedules ({col_names}) VALUES ({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}"
        )
        self.execute(sql, [schedule.to_row()[c] for c in cols])

    def list_schedules(self) -> list[Schedule]:
        rows = self.fetchall("SELECT * FROM schedules ORDER BY created_at ASC")
        return [Schedule.from_row(dict(r)) for r in rows]

    def delete_schedule(self, schedule_id: str) -> None:
        self.execute("DELETE FROM schedules WHERE id=?", (schedule_id,))

    # =====================================================
    #                  STREAM HISTORY
    # =====================================================
    def append_history(self, entry: StreamHistoryEntry) -> None:
        cols = list(entry.to_row().keys())
        placeholders = ",".join("?" for _ in cols)
        self.execute(
            f"INSERT INTO stream_history ({','.join(cols)}) VALUES ({placeholders})",
            [entry.to_row()[c] for c in cols],
        )

    def update_history(self, entry: StreamHistoryEntry) -> None:
        cols = [c for c in entry.to_row().keys() if c != "id"]
        sets = ",".join(f"{c}=?" for c in cols)
        params = [entry.to_row()[c] for c in cols] + [entry.id]
        self.execute(f"UPDATE stream_history SET {sets} WHERE id=?", params)

    def history_for(self, stream_id: str, limit: int = 50) -> list[StreamHistoryEntry]:
        rows = self.fetchall(
            "SELECT * FROM stream_history WHERE stream_id=? ORDER BY started_at DESC LIMIT ?",
            (stream_id, limit),
        )
        return [StreamHistoryEntry.from_row(dict(r)) for r in rows]

    def recent_history(self, limit: int = 200) -> list[StreamHistoryEntry]:
        rows = self.fetchall(
            "SELECT * FROM stream_history ORDER BY started_at DESC LIMIT ?", (limit,)
        )
        return [StreamHistoryEntry.from_row(dict(r)) for r in rows]
