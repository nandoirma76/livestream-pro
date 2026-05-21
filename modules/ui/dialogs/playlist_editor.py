"""Modal for editing a Playlist (rename + drag/drop reorder items)."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.core.app_context import AppContext
from modules.database.models import Playlist


class PlaylistEditorDialog(QDialog):
    def __init__(
        self,
        ctx: AppContext,
        playlist: Playlist | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._existing = playlist is not None
        self._playlist: Playlist = Playlist() if playlist is None else _clone(playlist)

        self.setWindowTitle("Edit playlist" if self._existing else "New playlist")
        self.setMinimumSize(640, 540)

        layout = QVBoxLayout(self)
        title = QLabel(self.windowTitle())
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        form = QFormLayout()
        self._name = QLineEdit(self._playlist.name)
        form.addRow("Name", self._name)
        self._shuffle = QCheckBox("Shuffle when streaming")
        self._shuffle.setChecked(self._playlist.shuffle)
        form.addRow("", self._shuffle)
        self._loop = QCheckBox("Loop the playlist (recommended for 24/7)")
        self._loop.setChecked(self._playlist.loop)
        form.addRow("", self._loop)
        layout.addLayout(form)

        layout.addWidget(QLabel("Items — drag to reorder."))
        self._list = QListWidget()
        self._list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self._list, 1)

        actions = QHBoxLayout()
        add_btn = QPushButton("Add files...")
        add_btn.setObjectName("ghost")
        add_btn.clicked.connect(self._on_add_files)
        actions.addWidget(add_btn)

        remove_btn = QPushButton("Remove selected")
        remove_btn.setObjectName("ghost")
        remove_btn.clicked.connect(self._on_remove_selected)
        actions.addWidget(remove_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("ghost")
        clear_btn.clicked.connect(self._list.clear)
        actions.addWidget(clear_btn)

        actions.addStretch(1)
        layout.addLayout(actions)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        # Populate existing items
        if self._existing:
            for it in self._ctx.playlists.items(self._playlist.id):
                self._list.addItem(it.file_path)

    # ---------- handlers ----------
    def _on_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Add videos",
            "",
            "Video files (*.mp4 *.mkv *.mov *.avi *.flv *.webm *.m4v *.ts);;All files (*)",
        )
        for f in files:
            self._list.addItem(f)

    def _on_remove_selected(self) -> None:
        for item in self._list.selectedItems():
            self._list.takeItem(self._list.row(item))

    def _on_accept(self) -> None:
        self._playlist.name = self._name.text().strip() or "Playlist"
        self._playlist.shuffle = self._shuffle.isChecked()
        self._playlist.loop = self._loop.isChecked()
        self._ctx.playlists.update(self._playlist)
        files = [self._list.item(i).text() for i in range(self._list.count())]
        self._ctx.playlists.set_items(self._playlist.id, files)
        self.accept()


def _clone(p: Playlist) -> Playlist:
    return Playlist(**p.to_row())
