"""Watchdog for long-running streams.

Runs on a daemon thread. On every tick it:

1. Polls every active stream and bumps a ``last_progress_at`` stamp from the
   metrics.
2. If a stream is supposed to be live but the FFmpeg process has died, or no
   progress was reported in ``stall_threshold_s`` seconds, asks the stream
   manager to restart it (with exponential backoff).
3. Every ``memory_cleanup_interval_minutes`` it triggers a Python GC sweep
   and asks the OS to drop file-system caches when possible.
4. Optionally pings ``network_check_url`` to detect total internet outages
   so streams aren't restarted into a dead network.
"""
from __future__ import annotations

import gc
import time
from dataclasses import dataclass, field
from threading import Event, RLock, Thread
from typing import Callable

import requests

from modules.applog.logger import get_logger
from modules.ffmpeg_manager.stream_process import StreamProcessState

log = get_logger("recovery.watchdog")


@dataclass
class _StreamWatchEntry:
    stream_id: str
    last_progress_at: float = 0.0
    last_frames: int = 0
    backoff_s: float = 2.0
    restart_attempts: int = 0
    last_restart_at: float = 0.0


@dataclass
class WatchdogStats:
    last_tick: float = 0.0
    restarts_triggered: int = 0
    network_failures: int = 0
    memory_cleanups: int = 0
    started_at: float = field(default_factory=time.time)


# Callable signatures the watchdog needs from the stream manager.
StateFn = Callable[[str], StreamProcessState | None]  # stream_id -> state
MetricsFn = Callable[[str], int]                       # stream_id -> frame counter
RestartFn = Callable[[str, str], None]                  # stream_id, reason -> None
EnabledFn = Callable[[], list[str]]                     # list of stream_ids that *should* be live


class Watchdog:
    def __init__(
        self,
        *,
        state_fn: StateFn,
        frames_fn: MetricsFn,
        restart_fn: RestartFn,
        enabled_ids_fn: EnabledFn,
        interval_s: float = 5.0,
        stall_threshold_s: float = 25.0,
        memory_cleanup_minutes: int = 30,
        network_check_url: str | None = "https://www.google.com/generate_204",
        max_backoff_s: float = 60.0,
    ) -> None:
        self._state_fn = state_fn
        self._frames_fn = frames_fn
        self._restart_fn = restart_fn
        self._enabled_ids_fn = enabled_ids_fn
        self._interval = interval_s
        self._stall = stall_threshold_s
        self._memory_interval = max(1, memory_cleanup_minutes) * 60.0
        self._network_url = network_check_url or ""
        self._max_backoff = max_backoff_s

        self._entries: dict[str, _StreamWatchEntry] = {}
        self._lock = RLock()
        self._stop = Event()
        self._thread: Thread | None = None
        self._last_mem_cleanup_at = time.time()
        self.stats = WatchdogStats()

    # ---------- lifecycle ----------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = Thread(target=self._loop, name="watchdog", daemon=True)
        self._thread.start()
        log.info("Watchdog started (interval=%.1fs, stall=%.1fs)", self._interval, self._stall)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self._interval + 1)
        log.info("Watchdog stopped")

    # ---------- internals ----------
    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self._tick()
            except Exception:  # noqa: BLE001
                log.exception("Watchdog tick failed")

    def _tick(self) -> None:
        now = time.time()
        self.stats.last_tick = now

        ids = self._enabled_ids_fn()
        if not ids:
            return

        net_ok = self._network_ok()

        with self._lock:
            for sid in ids:
                entry = self._entries.setdefault(sid, _StreamWatchEntry(stream_id=sid))
                state = self._state_fn(sid)
                frames = self._frames_fn(sid)
                if frames > entry.last_frames:
                    entry.last_frames = frames
                    entry.last_progress_at = now
                    entry.restart_attempts = 0
                    entry.backoff_s = 2.0
                    continue

                if not net_ok:
                    log.warning("[%s] Network appears down; skipping restart", sid)
                    continue

                needs_restart = False
                reason = ""
                if state in (StreamProcessState.CRASHED, StreamProcessState.STOPPED):
                    needs_restart = True
                    reason = f"process state={state.value if state else 'unknown'}"
                elif state == StreamProcessState.LIVE and entry.last_progress_at:
                    if now - entry.last_progress_at > self._stall:
                        needs_restart = True
                        reason = f"no progress for {now - entry.last_progress_at:.1f}s"

                if needs_restart and (now - entry.last_restart_at) >= entry.backoff_s:
                    entry.restart_attempts += 1
                    entry.last_restart_at = now
                    entry.backoff_s = min(self._max_backoff, entry.backoff_s * 2)
                    self.stats.restarts_triggered += 1
                    log.warning(
                        "[%s] Watchdog restart #%d (%s); next backoff=%.1fs",
                        sid, entry.restart_attempts, reason, entry.backoff_s,
                    )
                    try:
                        self._restart_fn(sid, reason)
                    except Exception:  # noqa: BLE001
                        log.exception("[%s] restart_fn raised", sid)

        # Periodic memory cleanup
        if (now - self._last_mem_cleanup_at) >= self._memory_interval:
            self._memory_cleanup()
            self._last_mem_cleanup_at = now

    def _network_ok(self) -> bool:
        if not self._network_url:
            return True
        try:
            resp = requests.get(self._network_url, timeout=4)
            if resp.status_code < 500:
                return True
        except requests.RequestException:
            pass
        self.stats.network_failures += 1
        return False

    def _memory_cleanup(self) -> None:
        before = _proc_mem_mb()
        gc.collect()
        after = _proc_mem_mb()
        self.stats.memory_cleanups += 1
        log.info("Memory cleanup: %.1f MB -> %.1f MB (gc)", before, after)


def _proc_mem_mb() -> float:
    try:
        import psutil
        return psutil.Process().memory_info().rss / (1024 * 1024)
    except Exception:  # noqa: BLE001
        return 0.0
