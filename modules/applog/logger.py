"""Logging setup with rotating files and an in-process realtime dispatcher.

The dispatcher lets UI components subscribe to log records (the *Logs* view
uses it to render lines as they happen). All standard `logging.getLogger()`
calls funnel through the same handlers.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Deque, Iterable

_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-22s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_BUFFER_SIZE = 2000


@dataclass(frozen=True)
class LogRecordView:
    """Lightweight log record for the UI."""

    timestamp: float
    level: str
    name: str
    message: str

    @property
    def time_str(self) -> str:
        return time.strftime("%H:%M:%S", time.localtime(self.timestamp))


class LogDispatcher(logging.Handler):
    """Thread-safe pub/sub log handler. UI components subscribe to it."""

    def __init__(self, buffer_size: int = _BUFFER_SIZE) -> None:
        super().__init__()
        self._buffer: Deque[LogRecordView] = deque(maxlen=buffer_size)
        self._subscribers: list[Callable[[LogRecordView], None]] = []
        self._lock = threading.RLock()
        self.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            view = LogRecordView(
                timestamp=record.created,
                level=record.levelname,
                name=record.name,
                message=record.getMessage(),
            )
            with self._lock:
                self._buffer.append(view)
                subs = list(self._subscribers)
            for sub in subs:
                try:
                    sub(view)
                except Exception:  # noqa: BLE001
                    # never raise from a log handler
                    pass
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def subscribe(self, fn: Callable[[LogRecordView], None]) -> Callable[[], None]:
        with self._lock:
            self._subscribers.append(fn)

        def _unsubscribe() -> None:
            with self._lock:
                if fn in self._subscribers:
                    self._subscribers.remove(fn)

        return _unsubscribe

    def history(self) -> Iterable[LogRecordView]:
        with self._lock:
            return list(self._buffer)


_dispatcher: LogDispatcher | None = None


def get_dispatcher() -> LogDispatcher:
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = LogDispatcher()
    return _dispatcher


def setup_logging(log_dir: Path, level: int = logging.INFO) -> None:
    """Wire up rotating file handlers + dispatcher + console.

    Idempotent: safe to call multiple times.
    """
    log_dir.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    # Reset existing handlers (avoid duplicate output on hot reload)
    for h in list(root.handlers):
        root.removeHandler(h)
    root.setLevel(level)

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    # Main rotating log
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "app.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=10,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)
    root.addHandler(file_handler)

    # Errors-only file
    error_handler = logging.handlers.RotatingFileHandler(
        log_dir / "error.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    error_handler.setFormatter(formatter)
    error_handler.setLevel(logging.WARNING)
    root.addHandler(error_handler)

    # Console
    console = logging.StreamHandler(stream=sys.stderr)
    console.setFormatter(formatter)
    console.setLevel(level)
    root.addHandler(console)

    # Dispatcher for UI
    dispatcher = get_dispatcher()
    dispatcher.setLevel(level)
    root.addHandler(dispatcher)

    # Quiet down noisy 3rd-party loggers
    for noisy in ("urllib3", "asyncio", "PIL", "qasync"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def install_excepthook(log: logging.Logger) -> None:
    """Route uncaught exceptions to the log."""

    def _hook(exc_type, exc, tb) -> None:  # noqa: ANN001
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook
