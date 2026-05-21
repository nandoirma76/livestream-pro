"""Application-level configuration (`config/app.json`)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any

from modules.applog.logger import get_logger

log = get_logger("core.config")


@dataclass
class AppConfig:
    theme: str = "dark"  # dark | dark-glass
    accent_color: str = "#7c5cff"
    minimize_to_tray: bool = True
    start_minimized: bool = False
    auto_check_updates: bool = True
    update_check_interval_hours: int = 24
    enable_hotkeys: bool = True
    ffmpeg_path: str = ""  # custom override
    default_encoder_preset: str = "medium"
    default_platform: str = "YouTube"
    auto_restart_default: bool = True
    network_check_url: str = "https://www.google.com/generate_204"
    watchdog_interval_s: float = 5.0
    memory_cleanup_interval_minutes: int = 30
    max_concurrent_streams: int = 16
    notifications_enabled: bool = True
    hotkeys: dict[str, str] = field(
        default_factory=lambda: {
            "new_stream": "Ctrl+N",
            "restart_selected": "Ctrl+R",
            "stop_selected": "Ctrl+S",
            "stop_all": "Ctrl+Shift+S",
            "start_all": "Ctrl+Shift+R",
            "open_logs": "Ctrl+L",
            "refresh": "F5",
        }
    )
    last_window_size: list[int] = field(default_factory=lambda: [1280, 800])
    last_window_pos: list[int] | None = None


class ConfigManager:
    """Loads / persists ``config/app.json``."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = RLock()
        self._cfg = self._load()

    @property
    def config(self) -> AppConfig:
        return self._cfg

    def update(self, **changes: Any) -> AppConfig:
        with self._lock:
            for k, v in changes.items():
                if hasattr(self._cfg, k):
                    setattr(self._cfg, k, v)
            self._persist()
            return self._cfg

    def save(self) -> None:
        with self._lock:
            self._persist()

    def export(self, dest: Path) -> None:
        dest.write_text(json.dumps(asdict(self._cfg), indent=2), encoding="utf-8")

    def import_from(self, src: Path) -> None:
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.error("Failed to import config from %s: %s", src, exc)
            return
        with self._lock:
            for k, v in data.items():
                if hasattr(self._cfg, k):
                    setattr(self._cfg, k, v)
            self._persist()

    # ---------- internals ----------
    def _load(self) -> AppConfig:
        if not self._path.exists():
            cfg = AppConfig()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
            return cfg
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            cfg = AppConfig()
            for k, v in data.items():
                if hasattr(cfg, k):
                    setattr(cfg, k, v)
            return cfg
        except (OSError, json.JSONDecodeError) as exc:
            log.error("Failed to load config %s: %s — using defaults", self._path, exc)
            return AppConfig()

    def _persist(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.write_text(json.dumps(asdict(self._cfg), indent=2), encoding="utf-8")
        tmp.replace(self._path)
