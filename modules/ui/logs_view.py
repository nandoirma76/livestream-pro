"""Logs view — realtime log feed from the dispatcher."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QTextCharFormat, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.applog.logger import LogRecordView, get_dispatcher


_LEVEL_COLORS = {
    "DEBUG": "#7eb8ff",
    "INFO": "#e8ecf4",
    "WARNING": "#ffb347",
    "ERROR": "#ff7e8e",
    "CRITICAL": "#ff4d6d",
}


class _LogBridge(QObject):
    """Bridges background log events onto the Qt main thread."""

    record_arrived = Signal(object)  # LogRecordView

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)


class LogsView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        title = QLabel("Logs")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Realtime application & FFmpeg log feed.")
        subtitle.setObjectName("pageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Min level:"))
        self._level = QComboBox()
        self._level.addItems(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])
        self._level.setCurrentText("INFO")
        controls.addWidget(self._level)

        controls.addWidget(QLabel("Filter:"))
        self._filter = QLineEdit()
        self._filter.setPlaceholderText("substring match (logger name or message)")
        controls.addWidget(self._filter, 1)

        self._auto = QCheckBox("Auto-scroll")
        self._auto.setChecked(True)
        controls.addWidget(self._auto)

        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("ghost")
        clear_btn.clicked.connect(self._clear)
        controls.addWidget(clear_btn)

        root.addLayout(controls)

        self._view = QPlainTextEdit()
        self._view.setReadOnly(True)
        self._view.setMaximumBlockCount(10000)
        font = self._view.font()
        font.setFamily("Cascadia Mono")
        font.setPointSize(10)
        self._view.setFont(font)
        root.addWidget(self._view, 1)

        # Hook up dispatcher
        self._bridge = _LogBridge(self)
        self._bridge.record_arrived.connect(self._on_record)
        dispatcher = get_dispatcher()
        self._unsubscribe = dispatcher.subscribe(self._bridge.record_arrived.emit)

        # Backfill from history
        for view in dispatcher.history():
            self._on_record(view)

    # ---------- handlers ----------
    def _level_threshold(self) -> int:
        levels = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
        return levels.get(self._level.currentText(), 20)

    def _on_record(self, record: LogRecordView) -> None:
        from logging import getLevelName
        level_num = getLevelName(record.level)
        if isinstance(level_num, int) and level_num < self._level_threshold():
            return
        flt = self._filter.text().strip().lower()
        if flt and flt not in record.name.lower() and flt not in record.message.lower():
            return

        fmt = QTextCharFormat()
        fmt.setForeground(QColor(_LEVEL_COLORS.get(record.level, "#e8ecf4")))
        cursor = self._view.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(
            f"{record.time_str}  {record.level:<7}  {record.name:<22}  {record.message}\n",
            fmt,
        )
        if self._auto.isChecked():
            self._view.verticalScrollBar().setValue(self._view.verticalScrollBar().maximum())

    def _clear(self) -> None:
        self._view.clear()

    def closeEvent(self, event) -> None:  # noqa: D401
        try:
            self._unsubscribe()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)
