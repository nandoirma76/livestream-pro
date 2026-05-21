"""A pill-shaped status badge (LIVE / OFFLINE / ERROR / STARTING)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from modules.core.stream_manager import StreamStatus


_STATE_MAP = {
    StreamStatus.LIVE: ("LIVE", "badgeLive"),
    StreamStatus.STARTING: ("STARTING", "badgeStarting"),
    StreamStatus.RECONNECTING: ("RECONNECTING", "badgeStarting"),
    StreamStatus.STOPPING: ("STOPPING", "badgeStarting"),
    StreamStatus.STOPPED: ("OFFLINE", "badgeOffline"),
    StreamStatus.IDLE: ("IDLE", "badgeOffline"),
    StreamStatus.ERROR: ("ERROR", "badgeError"),
}


class StatusBadge(QLabel):
    def __init__(self, status: StreamStatus = StreamStatus.IDLE, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumWidth(80)
        self.set_status(status)

    def set_status(self, status: StreamStatus) -> None:
        text, klass = _STATE_MAP.get(status, ("UNKNOWN", "badgeOffline"))
        self.setText(text)
        self.setProperty("class", klass)
        self.style().unpolish(self)
        self.style().polish(self)
