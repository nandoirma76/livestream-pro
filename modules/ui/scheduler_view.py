"""Scheduler view — list of schedule rows with countdowns."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.core.app_context import AppContext
from modules.scheduler.scheduler import time_until
from modules.ui.dialogs.schedule_editor import ScheduleEditorDialog


class SchedulerView(QWidget):
    COLS = ("Stream", "Repeat", "Start", "Duration", "Next run", "Enabled")

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        col = QVBoxLayout()
        title = QLabel("Stream Scheduler")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Auto-start and auto-stop streams on a daily / weekly cadence.")
        subtitle.setObjectName("pageSubtitle")
        col.addWidget(title)
        col.addWidget(subtitle)
        header.addLayout(col)
        header.addStretch(1)

        new_btn = QPushButton("+ New schedule")
        new_btn.setObjectName("primary")
        new_btn.clicked.connect(self._on_new)
        header.addWidget(new_btn)
        edit_btn = QPushButton("Edit")
        edit_btn.setObjectName("ghost")
        edit_btn.clicked.connect(self._on_edit)
        header.addWidget(edit_btn)
        delete_btn = QPushButton("Delete")
        delete_btn.setObjectName("danger")
        delete_btn.clicked.connect(self._on_delete)
        header.addWidget(delete_btn)
        root.addLayout(header)

        self._table = QTableWidget(0, len(self.COLS))
        self._table.setHorizontalHeaderLabels(list(self.COLS))
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        root.addWidget(self._table, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ---------- helpers ----------
    def _selected_id(self) -> str | None:
        rows = sorted({i.row() for i in self._table.selectedIndexes()})
        if not rows:
            return None
        item = self._table.item(rows[0], 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _refresh(self) -> None:
        schedules = self._ctx.scheduler.schedules()
        streams_by_id = {s.id: s for s in self._ctx.stream_manager.list_streams()}
        self._table.setRowCount(len(schedules))
        for row, sch in enumerate(schedules):
            stream = streams_by_id.get(sch.stream_id)
            stream_name = stream.name if stream else "(missing)"
            name_item = QTableWidgetItem(stream_name)
            name_item.setData(Qt.ItemDataRole.UserRole, sch.id)
            self._table.setItem(row, 0, name_item)
            self._table.setItem(row, 1, QTableWidgetItem(sch.repeat))
            self._table.setItem(row, 2, QTableWidgetItem(sch.start_at))
            self._table.setItem(row, 3, QTableWidgetItem(f"{sch.duration_minutes} min"))
            self._table.setItem(row, 4, QTableWidgetItem(time_until(sch.next_run_at)))
            self._table.setItem(row, 5, QTableWidgetItem("Yes" if sch.enabled else "No"))

    # ---------- actions ----------
    def _on_new(self) -> None:
        if not self._ctx.stream_manager.list_streams():
            QMessageBox.information(self, "No streams",
                                    "Create a stream first in Live Manager.")
            return
        dlg = ScheduleEditorDialog(self._ctx, parent=self)
        if dlg.exec() == ScheduleEditorDialog.DialogCode.Accepted:
            self._refresh()

    def _on_edit(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        match = next((s for s in self._ctx.scheduler.schedules() if s.id == sid), None)
        if match is None:
            return
        dlg = ScheduleEditorDialog(self._ctx, schedule=match, parent=self)
        if dlg.exec() == ScheduleEditorDialog.DialogCode.Accepted:
            self._refresh()

    def _on_delete(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        if QMessageBox.question(self, "Delete schedule", "Delete this schedule?") != QMessageBox.StandardButton.Yes:
            return
        self._ctx.scheduler.delete(sid)
        self._refresh()
