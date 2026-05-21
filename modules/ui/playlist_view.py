"""Playlist Manager view."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.core.app_context import AppContext
from modules.ui.dialogs.playlist_editor import PlaylistEditorDialog


class PlaylistView(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        title_row = QHBoxLayout()
        title = QLabel("Playlist Manager")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Curated video queues for each channel.")
        subtitle.setObjectName("pageSubtitle")
        col = QVBoxLayout()
        col.addWidget(title)
        col.addWidget(subtitle)
        title_row.addLayout(col)
        title_row.addStretch(1)

        new_btn = QPushButton("+ New playlist")
        new_btn.setObjectName("primary")
        new_btn.clicked.connect(self._on_new)
        title_row.addWidget(new_btn)

        edit_btn = QPushButton("Edit")
        edit_btn.setObjectName("ghost")
        edit_btn.clicked.connect(self._on_edit)
        title_row.addWidget(edit_btn)

        dup_btn = QPushButton("Duplicate")
        dup_btn.setObjectName("ghost")
        dup_btn.clicked.connect(self._on_duplicate)
        title_row.addWidget(dup_btn)

        delete_btn = QPushButton("Delete")
        delete_btn.setObjectName("danger")
        delete_btn.clicked.connect(self._on_delete)
        title_row.addWidget(delete_btn)

        import_btn = QPushButton("Import")
        import_btn.setObjectName("ghost")
        import_btn.clicked.connect(self._on_import)
        title_row.addWidget(import_btn)

        export_btn = QPushButton("Export")
        export_btn.setObjectName("ghost")
        export_btn.clicked.connect(self._on_export)
        title_row.addWidget(export_btn)

        root.addLayout(title_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: playlist list
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("Playlists"))
        self._list = QListWidget()
        self._list.itemSelectionChanged.connect(self._refresh_items)
        left_layout.addWidget(self._list, 1)
        splitter.addWidget(left)

        # Right: items
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(QLabel("Items"))
        self._items = QTableWidget(0, 2)
        self._items.setHorizontalHeaderLabels(["#", "File"])
        self._items.verticalHeader().setVisible(False)
        self._items.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._items.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._items.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        right_layout.addWidget(self._items, 1)
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        self._refresh()

    # ---------- helpers ----------
    def _selected_id(self) -> str | None:
        item = self._list.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def _refresh(self) -> None:
        playlists = self._ctx.playlists.list()
        self._list.clear()
        for p in playlists:
            item_count = len(self._ctx.playlists.items(p.id))
            from PySide6.QtWidgets import QListWidgetItem
            li = QListWidgetItem(f"{p.name}  ·  {item_count} item(s)")
            li.setData(Qt.ItemDataRole.UserRole, p.id)
            self._list.addItem(li)
        self._refresh_items()

    def _refresh_items(self) -> None:
        sid = self._selected_id()
        if sid is None:
            self._items.setRowCount(0)
            return
        items = self._ctx.playlists.items(sid)
        self._items.setRowCount(len(items))
        for row, it in enumerate(items):
            num = QTableWidgetItem(str(row + 1))
            num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._items.setItem(row, 0, num)
            self._items.setItem(row, 1, QTableWidgetItem(it.file_path))

    # ---------- actions ----------
    def _on_new(self) -> None:
        dlg = PlaylistEditorDialog(self._ctx, parent=self)
        if dlg.exec() == PlaylistEditorDialog.DialogCode.Accepted:
            self._refresh()

    def _on_edit(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        playlist = self._ctx.playlists.get(sid)
        if playlist is None:
            return
        dlg = PlaylistEditorDialog(self._ctx, playlist=playlist, parent=self)
        if dlg.exec() == PlaylistEditorDialog.DialogCode.Accepted:
            self._refresh()

    def _on_duplicate(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        self._ctx.playlists.duplicate(sid)
        self._refresh()

    def _on_delete(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        if QMessageBox.question(
            self, "Delete playlist",
            "Delete this playlist? Streams pointing at it will need a new source.",
        ) != QMessageBox.StandardButton.Yes:
            return
        self._ctx.playlists.delete(sid)
        self._refresh()

    def _on_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import playlist", "", "Playlist JSON (*.json)",
        )
        if not path:
            return
        try:
            self._ctx.playlists.import_(Path(path))
            self._refresh()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(exc))

    def _on_export(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export playlist", "playlist.json", "Playlist JSON (*.json)",
        )
        if not path:
            return
        self._ctx.playlists.export(sid, Path(path))
