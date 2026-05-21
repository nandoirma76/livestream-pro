"""Dashboard view — overview of live streams, system usage, performance graph."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Deque

import psutil
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.analytics.analytics import Analytics
from modules.core.app_context import AppContext
from modules.core.stream_manager import StreamStatus
from modules.ui.widgets.glass_panel import GlassPanel
from modules.ui.widgets.stat_card import StatCard
from modules.ui.widgets.status_badge import StatusBadge


@dataclass
class _NetSample:
    timestamp: float
    bytes_total: int


class DashboardView(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        self.setObjectName("dashboardView")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        page_title = QLabel("Dashboard")
        page_title.setObjectName("pageTitle")
        page_subtitle = QLabel("Overview — all channels at a glance.")
        page_subtitle.setObjectName("pageSubtitle")
        title_box.addWidget(page_title)
        title_box.addWidget(page_subtitle)
        header_row.addLayout(title_box)
        header_row.addStretch(1)

        self._start_all_btn = QPushButton("Start enabled")
        self._start_all_btn.setObjectName("success")
        self._start_all_btn.clicked.connect(self._on_start_enabled)
        header_row.addWidget(self._start_all_btn)

        self._stop_all_btn = QPushButton("Stop all")
        self._stop_all_btn.setObjectName("danger")
        self._stop_all_btn.clicked.connect(self._ctx.stream_manager.stop_all)
        header_row.addWidget(self._stop_all_btn)

        root.addLayout(header_row)

        # Stat cards
        cards = QGridLayout()
        cards.setSpacing(12)
        self._card_active = StatCard("Active streams", "0", "of 0", accent="#7c5cff")
        self._card_cpu = StatCard("CPU usage", "0%", "system", accent="#ff7e8e")
        self._card_ram = StatCard("RAM usage", "0%", "system", accent="#57d29a")
        self._card_net = StatCard("Net upload", "0 KB/s", "system", accent="#ffb347")
        self._card_uptime = StatCard("Total uptime", "0h 0m", "all-time", accent="#7eb8ff")
        self._card_bytes = StatCard("Data streamed", "0 B", "all-time", accent="#c87fff")

        cards.addWidget(self._card_active, 0, 0)
        cards.addWidget(self._card_cpu, 0, 1)
        cards.addWidget(self._card_ram, 0, 2)
        cards.addWidget(self._card_net, 0, 3)
        cards.addWidget(self._card_uptime, 0, 4)
        cards.addWidget(self._card_bytes, 0, 5)
        for col in range(6):
            cards.setColumnStretch(col, 1)
        root.addLayout(cards)

        # Performance graph
        graph_panel = GlassPanel(object_name="glassPanel", padding=12)
        gp_layout = graph_panel.body_layout()
        gp_layout.addWidget(QLabel("Performance — last 5 minutes (CPU %, RAM %, Net KB/s)"))
        self._plot = pg.PlotWidget(background=None)
        self._plot.setMinimumHeight(200)
        self._plot.showGrid(x=False, y=True, alpha=0.2)
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.hideAxis("bottom")
        self._cpu_curve = self._plot.plot(pen=pg.mkPen("#ff7e8e", width=2), name="CPU %")
        self._ram_curve = self._plot.plot(pen=pg.mkPen("#57d29a", width=2), name="RAM %")
        self._net_curve = self._plot.plot(pen=pg.mkPen("#ffb347", width=2), name="Net KB/s")
        legend = pg.LegendItem(offset=(-10, 10))
        legend.setParentItem(self._plot.getPlotItem())
        legend.addItem(self._cpu_curve, "CPU %")
        legend.addItem(self._ram_curve, "RAM %")
        legend.addItem(self._net_curve, "Net KB/s ÷ 10")
        gp_layout.addWidget(self._plot)
        root.addWidget(graph_panel, 1)

        # Streams table
        streams_panel = GlassPanel(object_name="glassPanel", padding=12)
        sp_layout = streams_panel.body_layout()
        sp_layout.addWidget(QLabel("Live streams"))
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["Channel", "Platform", "Status", "FPS", "Bitrate", "Duration"]
        )
        self._table.horizontalHeader().setStretchLastSection(False)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        self._table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        for col, width in enumerate((220, 110, 100, 80, 110, 110)):
            self._table.setColumnWidth(col, width)
        sp_layout.addWidget(self._table)
        root.addWidget(streams_panel, 1)

        # Polling / metrics state
        self._net_samples: Deque[_NetSample] = deque(maxlen=600)
        self._history: Deque[tuple[float, float, float, float]] = deque(maxlen=300)
        self._start_ts = time.time()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._tick()

    # ---------- handlers ----------
    def _on_start_enabled(self) -> None:
        sm = self._ctx.stream_manager
        for s in sm.list_streams():
            if s.enabled:
                sm.start(s.id)

    # ---------- polling ----------
    def _tick(self) -> None:
        now = time.time()
        sm = self._ctx.stream_manager
        all_streams = sm.list_streams()
        active_count = sum(1 for s in all_streams if sm.status(s.id) in (
            StreamStatus.LIVE, StreamStatus.STARTING, StreamStatus.RECONNECTING,
        ))
        self._card_active.set_value(str(active_count))
        self._card_active.set_delta(f"of {len(all_streams)}", ok=active_count > 0)

        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
        try:
            io = psutil.net_io_counters()
            sample = _NetSample(now, io.bytes_sent + io.bytes_recv)
        except Exception:  # noqa: BLE001
            sample = _NetSample(now, 0)
        kbps = 0.0
        if self._net_samples:
            prev = self._net_samples[-1]
            dt = max(0.5, sample.timestamp - prev.timestamp)
            kbps = (sample.bytes_total - prev.bytes_total) / 1024.0 / dt
        self._net_samples.append(sample)

        self._card_cpu.set_value(f"{cpu:.1f}%")
        self._card_ram.set_value(f"{ram:.1f}%")
        self._card_net.set_value(f"{kbps:,.1f} KB/s")

        # Aggregate uptime & bytes from runtimes
        total_uptime = 0.0
        total_bytes = 0
        for rt in sm.runtimes():
            metrics = sm.metrics(rt.stream.id)
            if metrics:
                total_uptime += metrics.duration_s
                total_bytes += metrics.total_size_bytes
        self._card_uptime.set_value(Analytics.format_duration(total_uptime))
        self._card_bytes.set_value(Analytics.format_bytes(total_bytes))

        # Graph history
        self._history.append((now, cpu, ram, kbps))
        ts = [h[0] - now for h in self._history]
        self._cpu_curve.setData(ts, [h[1] for h in self._history])
        self._ram_curve.setData(ts, [h[2] for h in self._history])
        self._net_curve.setData(ts, [h[3] / 10.0 for h in self._history])

        # Refresh table
        self._table.setRowCount(len(all_streams))
        for row, s in enumerate(all_streams):
            status = sm.status(s.id)
            metrics = sm.metrics(s.id)

            name_item = QTableWidgetItem(s.name)
            self._table.setItem(row, 0, name_item)
            self._table.setItem(row, 1, QTableWidgetItem(s.platform))
            badge = StatusBadge(status)
            self._table.setCellWidget(row, 2, badge)
            self._table.setItem(row, 3, QTableWidgetItem(
                f"{metrics.fps:.1f}" if metrics else "—"
            ))
            self._table.setItem(row, 4, QTableWidgetItem(
                f"{metrics.bitrate_kbps:.0f} kbps" if metrics else "—"
            ))
            self._table.setItem(row, 5, QTableWidgetItem(
                Analytics.format_duration(metrics.duration_s) if metrics else "—"
            ))
            for col in (0, 1, 3, 4, 5):
                item = self._table.item(row, col)
                if item is not None:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
