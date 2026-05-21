"""Live Manager view — list of channels with start/stop, bulk actions."""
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

from modules.analytics.analytics import Analytics
from modules.core.app_context import AppContext
from modules.ui.dialogs.stream_editor import StreamEditorDialog
from modules.ui.widgets.status_badge import StatusBadge


class LiveManagerView(QWidget):
    COLS = ("Name", "Platform", "Status", "Resolution", "Bitrate", "FPS", "Duration", "Auto-restart")

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        # Header
        header = QHBoxLayout()
        title = QLabel("Live Manager")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Channels — create, edit, and broadcast.")
        subtitle.setObjectName("pageSubtitle")
        title_col = QVBoxLayout()
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col)
        header.addStretch(1)

        self._new_btn = QPushButton("+ New stream")
        self._new_btn.setObjectName("primary")
        self._new_btn.clicked.connect(self._on_new)
        header.addWidget(self._new_btn)

        self._edit_btn = QPushButton("Edit")
        self._edit_btn.setObjectName("ghost")
        self._edit_btn.clicked.connect(self._on_edit)
        header.addWidget(self._edit_btn)

        self._dup_btn = QPushButton("Clone")
        self._dup_btn.setObjectName("ghost")
        self._dup_btn.clicked.connect(self._on_clone)
        header.addWidget(self._dup_btn)

        self._delete_btn = QPushButton("Delete")
        self._delete_btn.setObjectName("danger")
        self._delete_btn.clicked.connect(self._on_delete)
        header.addWidget(self._delete_btn)

        root.addLayout(header)

        # Bulk action row
        bulk = QHBoxLayout()
        self._start_sel_btn = QPushButton("▶ Start selected")
        self._start_sel_btn.setObjectName("success")
        self._start_sel_btn.clicked.connect(self._on_start_selected)
        bulk.addWidget(self._start_sel_btn)

        self._stop_sel_btn = QPushButton("⏹ Stop selected")
        self._stop_sel_btn.setObjectName("danger")
        self._stop_sel_btn.clicked.connect(self._on_stop_selected)
        bulk.addWidget(self._stop_sel_btn)

        self._restart_sel_btn = QPushButton("↻ Restart selected")
        self._restart_sel_btn.setObjectName("ghost")
        self._restart_sel_btn.clicked.connect(self._on_restart_selected)
        bulk.addWidget(self._restart_sel_btn)

        bulk.addStretch(1)

        self._start_all_btn = QPushButton("▶▶ Start all enabled")
        self._start_all_btn.setObjectName("ghost")
        self._start_all_btn.clicked.connect(self._on_start_enabled)
        bulk.addWidget(self._start_all_btn)

        self._stop_all_btn = QPushButton("⏹⏹ Stop all")
        self._stop_all_btn.setObjectName("ghost")
        self._stop_all_btn.clicked.connect(self._ctx.stream_manager.stop_all)
        bulk.addWidget(self._stop_all_btn)

        root.addLayout(bulk)

        # Table
        self._table = QTableWidget(0, len(self.COLS))
        self._table.setHorizontalHeaderLabels(list(self.COLS))
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._table.setAlternatingRowColors(True)
        self._table.doubleClicked.connect(lambda _: self._on_edit())
        for col, width in enumerate((220, 100, 100, 110, 100, 70, 110, 90)):
            self._table.setColumnWidth(col, width)
        root.addWidget(self._table, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(900)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ---------- handlers ----------
    def _selected_ids(self) -> list[str]:
        rows = sorted({i.row() for i in self._table.selectedIndexes()})
        ids: list[str] = []
        for r in rows:
            item = self._table.item(r, 0)
            if item is not None:
                ids.append(item.data(Qt.ItemDataRole.UserRole))
        return ids

    def _on_new(self) -> None:
        dlg = StreamEditorDialog(self._ctx, parent=self)
        if dlg.exec() == StreamEditorDialog.DialogCode.Accepted:
            self._refresh()

    def _on_edit(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        stream = self._ctx.stream_manager.get(ids[0])
        if stream is None:
            return
        dlg = StreamEditorDialog(self._ctx, stream=stream, parent=self)
        if dlg.exec() == StreamEditorDialog.DialogCode.Accepted:
            self._refresh()

    def _on_clone(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        original = self._ctx.stream_manager.get(ids[0])
        if original is None:
            return
        data = original.to_row()
        data.pop("id", None)
        data["name"] = f"{original.name} (copy)"
        from modules.database.models import Stream
        clone = Stream(**data)
        # carry over the credential too
        key = self._ctx.stream_manager.stream_key(original.id)
        self._ctx.stream_manager.save(clone, stream_key=key)
        self._refresh()

    def _on_delete(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        if QMessageBox.question(
            self, "Delete streams",
            f"Delete {len(ids)} stream(s)? This also removes their stream keys and history.",
        ) != QMessageBox.StandardButton.Yes:
            return
        for sid in ids:
            self._ctx.stream_manager.delete(sid)
        self._refresh()

    def _on_start_selected(self) -> None:
        ids = self._selected_ids()
        self._ctx.stream_manager.start_many(ids)

    def _on_stop_selected(self) -> None:
        ids = self._selected_ids()
        self._ctx.stream_manager.stop_many(ids)

    def _on_restart_selected(self) -> None:
        for sid in self._selected_ids():
            self._ctx.stream_manager.restart(sid, "manual restart")

    def _on_start_enabled(self) -> None:
        sm = self._ctx.stream_manager
        for s in sm.list_streams():
            if s.enabled:
                sm.start(s.id)

    # ---------- refresh ----------
    def _refresh(self) -> None:
        sm = self._ctx.stream_manager
        streams = sm.list_streams()

        prev_selected = set(self._selected_ids())
        self._table.setRowCount(len(streams))
        for row, s in enumerate(streams):
            status = sm.status(s.id)
            metrics = sm.metrics(s.id)

            name_item = QTableWidgetItem(s.name)
            name_item.setData(Qt.ItemDataRole.UserRole, s.id)
            if not s.enabled:
                name_item.setForeground(Qt.GlobalColor.gray)
            self._table.setItem(row, 0, name_item)
            self._table.setItem(row, 1, QTableWidgetItem(s.platform))
            self._table.setCellWidget(row, 2, StatusBadge(status))
            self._table.setItem(row, 3, QTableWidgetItem(s.resolution))
            self._table.setItem(row, 4, QTableWidgetItem(f"{s.bitrate_kbps} kbps"))
            self._table.setItem(row, 5, QTableWidgetItem(str(s.fps)))
            self._table.setItem(row, 6, QTableWidgetItem(
                Analytics.format_duration(metrics.duration_s) if metrics else "—",
            ))
            self._table.setItem(row, 7, QTableWidgetItem("Yes" if s.auto_restart else "No"))

            if s.id in prev_selected:
                self._table.selectRow(row)
