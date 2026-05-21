"""Background thread that runs Schedule rows from the DB.

We support three repeat modes:

* ``once``    — fire exactly at ``start_at`` (an ISO 8601 timestamp).
* ``daily``   — fire every day at ``start_at`` (which can be either an
  HH:MM string or the time portion of an ISO timestamp).
* ``weekly``  — fire on the specified ``weekdays`` (CSV of 0..6, Mon..Sun)
  at the HH:MM portion of ``start_at``.

For each fire we call ``start_fn(stream_id)``; ``duration_minutes`` later we
call ``stop_fn(stream_id)``.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from threading import Event, RLock, Thread
from typing import Callable

from modules.applog.logger import get_logger
from modules.database.db import Database
from modules.database.models import Schedule

log = get_logger("scheduler")


StartFn = Callable[[str], None]
StopFn = Callable[[str], None]


class StreamScheduler:
    def __init__(
        self,
        db: Database,
        *,
        start_fn: StartFn,
        stop_fn: StopFn,
        tick_interval_s: float = 5.0,
    ) -> None:
        self._db = db
        self._start = start_fn
        self._stop = stop_fn
        self._tick = tick_interval_s
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._lock = RLock()
        self._fired: dict[str, float] = {}     # schedule_id -> last fire ts
        self._pending_stop: dict[str, float] = {}  # stream_id -> when to stop (epoch)

    # ---------- lifecycle ----------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()
        log.info("Scheduler started")

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=self._tick + 1)
        log.info("Scheduler stopped")

    # ---------- introspection ----------
    def schedules(self) -> list[Schedule]:
        return self._db.list_schedules()

    def upsert(self, schedule: Schedule) -> Schedule:
        schedule.next_run_at = _compute_next_run(schedule, now=datetime.now())
        self._db.upsert_schedule(schedule)
        return schedule

    def delete(self, schedule_id: str) -> None:
        self._db.delete_schedule(schedule_id)

    # ---------- internals ----------
    def _loop(self) -> None:
        while not self._stop_event.wait(self._tick):
            try:
                self._tick_once()
            except Exception:  # noqa: BLE001
                log.exception("Scheduler tick failed")

    def _tick_once(self) -> None:
        now_dt = datetime.now()
        now_ts = now_dt.timestamp()

        # Handle scheduled stops first
        with self._lock:
            to_stop = [sid for sid, ts in self._pending_stop.items() if now_ts >= ts]
            for sid in to_stop:
                self._pending_stop.pop(sid, None)
        for sid in to_stop:
            log.info("[scheduler] auto-stop stream %s", sid)
            try:
                self._stop(sid)
            except Exception:  # noqa: BLE001
                log.exception("stop_fn raised for %s", sid)

        # Then check schedules to start
        for sch in self._db.list_schedules():
            if not sch.enabled:
                continue
            target_ts = _compute_next_run(sch, now=now_dt)
            # Persist the next_run_at so the UI can show countdowns
            if abs(target_ts - sch.next_run_at) > 1:
                sch.next_run_at = target_ts
                self._db.upsert_schedule(sch)

            if target_ts == 0:
                continue
            if now_ts < target_ts:
                continue
            # Don't double-fire (within a 60s window)
            last = self._fired.get(sch.id, 0)
            if now_ts - last < 60:
                continue

            self._fired[sch.id] = now_ts
            log.info("[scheduler] firing schedule %s for stream %s", sch.id, sch.stream_id)
            try:
                self._start(sch.stream_id)
            except Exception:  # noqa: BLE001
                log.exception("start_fn raised for %s", sch.stream_id)

            if sch.duration_minutes > 0:
                with self._lock:
                    self._pending_stop[sch.stream_id] = now_ts + sch.duration_minutes * 60


def _parse_hhmm(text: str) -> tuple[int, int] | None:
    if not text:
        return None
    try:
        if "T" in text:
            t = datetime.fromisoformat(text)
            return t.hour, t.minute
        h_str, _, m_str = text.partition(":")
        return int(h_str), int(m_str)
    except (ValueError, TypeError):
        return None


def _compute_next_run(schedule: Schedule, *, now: datetime) -> float:
    """Return epoch ts of the next fire, or 0 if not applicable."""
    if not schedule.enabled or not schedule.stream_id:
        return 0.0
    repeat = schedule.repeat.lower()
    if repeat == "once":
        try:
            dt = datetime.fromisoformat(schedule.start_at)
            return dt.timestamp() if dt > now else 0.0
        except ValueError:
            return 0.0

    hm = _parse_hhmm(schedule.start_at)
    if hm is None:
        return 0.0
    hour, minute = hm

    today_at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if repeat == "daily":
        candidate = today_at if today_at > now else today_at + timedelta(days=1)
        return candidate.timestamp()

    if repeat == "weekly":
        weekdays_csv = schedule.weekdays.strip()
        weekdays = set()
        for x in weekdays_csv.split(","):
            x = x.strip()
            if x.isdigit():
                weekdays.add(int(x) % 7)
        if not weekdays:
            return 0.0
        for offset in range(0, 8):
            candidate = today_at + timedelta(days=offset)
            if candidate <= now:
                continue
            if candidate.weekday() in weekdays:
                return candidate.timestamp()
        return 0.0

    return 0.0


def time_until(target_ts: float) -> str:
    """Human-friendly countdown formatter."""
    if target_ts <= 0:
        return "—"
    delta = target_ts - time.time()
    if delta < 0:
        return "now"
    d, rem = divmod(int(delta), 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h:02d}h {m:02d}m"
    return f"{h:02d}:{m:02d}:{s:02d}"
