"""Playlist CRUD + helpers (shuffle, reorder, import/export, concat-file)."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Iterable

from modules.applog.logger import get_logger
from modules.database.db import Database
from modules.database.models import Playlist, PlaylistItem

log = get_logger("playlist")


_SUPPORTED_EXT = {".mp4", ".mkv", ".mov", ".avi", ".flv", ".webm", ".m4v", ".ts"}


class PlaylistManager:
    def __init__(self, db: Database, project_root: Path) -> None:
        self._db = db
        self._root = project_root

    # ---------- CRUD ----------
    def list(self) -> list[Playlist]:
        return self._db.list_playlists()

    def get(self, playlist_id: str) -> Playlist | None:
        return self._db.get_playlist(playlist_id)

    def create(self, name: str, shuffle: bool = False, loop: bool = True) -> Playlist:
        p = Playlist(name=name, shuffle=shuffle, loop=loop)
        self._db.upsert_playlist(p)
        return p

    def update(self, playlist: Playlist) -> None:
        self._db.upsert_playlist(playlist)

    def delete(self, playlist_id: str) -> None:
        self._db.delete_playlist(playlist_id)

    # ---------- items ----------
    def items(self, playlist_id: str) -> list[PlaylistItem]:
        return self._db.list_playlist_items(playlist_id)

    def set_items(self, playlist_id: str, file_paths: Iterable[str]) -> None:
        items: list[PlaylistItem] = []
        for i, p in enumerate(file_paths):
            items.append(PlaylistItem(playlist_id=playlist_id, file_path=p, position=i))
        self._db.replace_playlist_items(playlist_id, items)

    def add_items(self, playlist_id: str, file_paths: Iterable[str]) -> None:
        existing = self.items(playlist_id)
        merged = [it.file_path for it in existing] + list(file_paths)
        self.set_items(playlist_id, merged)

    def remove_item(self, playlist_id: str, file_path: str) -> None:
        kept = [it.file_path for it in self.items(playlist_id) if it.file_path != file_path]
        self.set_items(playlist_id, kept)

    def reorder(self, playlist_id: str, file_paths: Iterable[str]) -> None:
        self.set_items(playlist_id, file_paths)

    # ---------- helpers used by streaming engine ----------
    def materialize_concat_file(self, playlist_id: str, shuffle: bool | None = None) -> Path:
        """Write a FFmpeg ``concat`` demuxer file for the playlist.

        FFmpeg's concat demuxer accepts a plain text file of ``file '...'``
        lines. We re-generate it each time a stream starts.
        """
        playlist = self.get(playlist_id)
        if playlist is None:
            raise ValueError(f"Playlist not found: {playlist_id}")
        files = [it.file_path for it in self.items(playlist_id)]
        if shuffle if shuffle is not None else playlist.shuffle:
            random.shuffle(files)
        if not files:
            raise ValueError(f"Playlist '{playlist.name}' is empty")

        target = self._root / "streams" / "playlists"
        target.mkdir(parents=True, exist_ok=True)
        concat_path = target / f"{playlist_id}.concat.txt"
        lines = []
        for f in files:
            safe = f.replace("'", r"'\''")
            lines.append(f"file '{safe}'")
        concat_path.write_text("\n".join(lines), encoding="utf-8")
        return concat_path

    def is_supported(self, path: str | Path) -> bool:
        return Path(path).suffix.lower() in _SUPPORTED_EXT

    def export(self, playlist_id: str, dest: Path) -> None:
        playlist = self.get(playlist_id)
        if playlist is None:
            raise ValueError(playlist_id)
        data = {
            "playlist": {
                "name": playlist.name,
                "shuffle": playlist.shuffle,
                "loop": playlist.loop,
            },
            "items": [it.file_path for it in self.items(playlist_id)],
        }
        dest.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def import_(self, src: Path) -> Playlist:
        data = json.loads(src.read_text(encoding="utf-8"))
        meta = data.get("playlist", {})
        playlist = self.create(
            name=meta.get("name", src.stem),
            shuffle=bool(meta.get("shuffle", False)),
            loop=bool(meta.get("loop", True)),
        )
        items = [str(x) for x in data.get("items", []) if isinstance(x, str)]
        if items:
            self.set_items(playlist.id, items)
        return playlist

    def duplicate(self, playlist_id: str) -> Playlist:
        playlist = self.get(playlist_id)
        if playlist is None:
            raise ValueError(playlist_id)
        copy = self.create(name=f"{playlist.name} (copy)", shuffle=playlist.shuffle, loop=playlist.loop)
        self.set_items(copy.id, [it.file_path for it in self.items(playlist_id)])
        return copy
