"""Small stat card used on the Dashboard."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class StatCard(QFrame):
    def __init__(
        self,
        title: str,
        value: str = "—",
        delta: str = "",
        *,
        accent: str = "#7c5cff",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        self._title = QLabel(title.upper())
        self._title.setObjectName("statTitle")
        header.addWidget(self._title)
        header.addStretch(1)
        self._accent = QLabel("●")
        self._accent.setStyleSheet(f"color: {accent}; font-size: 14px;")
        header.addWidget(self._accent)
        outer.addLayout(header)

        self._value = QLabel(value)
        self._value.setObjectName("statValue")
        outer.addWidget(self._value)

        self._delta = QLabel(delta)
        self._delta.setObjectName("statDelta")
        outer.addWidget(self._delta)

    def set_value(self, text: str) -> None:
        self._value.setText(text)

    def set_delta(self, text: str, *, ok: bool = True) -> None:
        self._delta.setText(text)
        color = "#6cd66a" if ok else "#ff7e8e"
        self._delta.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")

    def set_title(self, text: str) -> None:
        self._title.setText(text.upper())
