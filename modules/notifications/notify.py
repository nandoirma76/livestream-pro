"""Lightweight notification dispatcher used by the UI tray + toast."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from threading import RLock
from typing import Callable, Deque, Iterable, Literal

NotificationLevel = Literal["info", "success", "warning", "error"]


@dataclass(frozen=True)
class Notification:
    level: NotificationLevel
    title: str
    message: str
    created_at: float

    @property
    def time_str(self) -> str:
        return time.strftime("%H:%M:%S", time.localtime(self.created_at))


class NotificationCenter:
    def __init__(self, max_history: int = 200) -> None:
        self._history: Deque[Notification] = deque(maxlen=max_history)
        self._subscribers: list[Callable[[Notification], None]] = []
        self._lock = RLock()
        self._enabled = True

    def enable(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = enabled

    def subscribe(self, fn: Callable[[Notification], None]) -> Callable[[], None]:
        with self._lock:
            self._subscribers.append(fn)

        def _unsubscribe() -> None:
            with self._lock:
                if fn in self._subscribers:
                    self._subscribers.remove(fn)

        return _unsubscribe

    def history(self) -> Iterable[Notification]:
        with self._lock:
            return list(self._history)

    def post(self, level: NotificationLevel, title: str, message: str = "") -> Notification:
        n = Notification(level=level, title=title, message=message, created_at=time.time())
        with self._lock:
            self._history.append(n)
            subs = list(self._subscribers) if self._enabled else []
        for sub in subs:
            try:
                sub(n)
            except Exception:  # noqa: BLE001
                pass
        return n

    # Convenience helpers
    def info(self, title: str, message: str = "") -> Notification:
        return self.post("info", title, message)

    def success(self, title: str, message: str = "") -> Notification:
        return self.post("success", title, message)

    def warning(self, title: str, message: str = "") -> Notification:
        return self.post("warning", title, message)

    def error(self, title: str, message: str = "") -> Notification:
        return self.post("error", title, message)
