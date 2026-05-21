"""Analytics view — rollups + per-session history."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QGridLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.analytics.analytics import Analytics
from modules.core.app_context import AppContext
from modules.ui.widgets.glass_panel import GlassPanel
from modules.ui.widgets.stat_card import StatCard


class AnalyticsView(QWidget):
    COLS = ("Stream", "Started", "Duration", "Status", "Avg FPS", "Avg bitrate", "Data sent", "Error")

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        col = QVBoxLayout()
        title = QLabel("Analytics")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Aggregated stats across all streaming sessions.")
        subtitle.setObjectName("pageSubtitle")
        col.addWidget(title)
        col.addWidget(subtitle)
        root.addLayout(col)

        # Stat cards
        cards = QGridLayout()
        cards.setSpacing(12)
        self._card_total = StatCard("Total sessions", "0", "")
        self._card_uptime = StatCard("Total streaming time", "0h", "")
        self._card_data = StatCard("Total data sent", "0 B", "")
        self._card_fps = StatCard("Average FPS", "0.0", "")
        self._card_bitrate = StatCard("Average bitrate", "0 kbps", "")
        self._card_failed = StatCard("Failed sessions", "0", "")
        for col_idx, c in enumerate(
            (self._card_total, self._card_uptime, self._card_data,
             self._card_fps, self._card_bitrate, self._card_failed)
        ):
            cards.addWidget(c, 0, col_idx)
            cards.setColumnStretch(col_idx, 1)
        root.addLayout(cards)

        panel = GlassPanel(padding=12)
        layout = panel.body_layout()
        layout.addWidget(QLabel("Recent sessions"))
        self._table = QTableWidget(0, len(self.COLS))
        self._table.setHorizontalHeaderLabels(list(self.COLS))
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table)
        root.addWidget(panel, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(2500)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    def _refresh(self) -> None:
        summary = self._ctx.analytics.summary()
        self._card_total.set_value(str(summary.total_sessions))
        self._card_uptime.set_value(Analytics.format_duration(summary.total_duration_s))
        self._card_data.set_value(Analytics.format_bytes(summary.total_bytes_sent))
        self._card_fps.set_value(f"{summary.avg_fps:.1f}")
        self._card_bitrate.set_value(f"{summary.avg_bitrate_kbps:.0f} kbps")
        self._card_failed.set_value(str(summary.failed_count + summary.crashed_count))

        streams_by_id = {s.id: s for s in self._ctx.stream_manager.list_streams()}
        rows = self._ctx.analytics.recent(limit=200)
        self._table.setRowCount(len(rows))
        import time as _t
        for i, entry in enumerate(rows):
            stream = streams_by_id.get(entry.stream_id)
            name = stream.name if stream else "(deleted)"
            started = _t.strftime("%Y-%m-%d %H:%M", _t.localtime(entry.started_at))
            self._table.setItem(i, 0, QTableWidgetItem(name))
            self._table.setItem(i, 1, QTableWidgetItem(started))
            self._table.setItem(i, 2, QTableWidgetItem(Analytics.format_duration(entry.duration_s)))
            self._table.setItem(i, 3, QTableWidgetItem(entry.status))
            self._table.setItem(i, 4, QTableWidgetItem(f"{entry.avg_fps:.1f}"))
            self._table.setItem(i, 5, QTableWidgetItem(f"{entry.avg_bitrate_kbps:.0f} kbps"))
            self._table.setItem(i, 6, QTableWidgetItem(Analytics.format_bytes(entry.bytes_sent)))
            self._table.setItem(i, 7, QTableWidgetItem(entry.error_message))
