"""Locate the FFmpeg binary on this machine.

Search order:
1. Explicit override path (from app config).
2. ``./ffmpeg/bin/ffmpeg(.exe)`` (portable bundled install).
3. System PATH (``shutil.which("ffmpeg")``).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from modules.applog.logger import get_logger

log = get_logger("ffmpeg.locator")


class FFmpegNotFoundError(RuntimeError):
    """Raised when no FFmpeg binary can be located."""


@dataclass(frozen=True)
class FFmpegBinary:
    path: Path
    version: str

    def __str__(self) -> str:
        return f"{self.path} ({self.version})"


class FFmpegLocator:
    def __init__(self, project_root: Path, override_path: str | Path = "") -> None:
        self._root = project_root
        self._override = Path(override_path) if override_path else None
        self._cached: FFmpegBinary | None = None

    @property
    def bundled_dir(self) -> Path:
        return self._root / "ffmpeg" / "bin"

    @property
    def bundled_binary(self) -> Path:
        ext = ".exe" if sys.platform == "win32" else ""
        return self.bundled_dir / f"ffmpeg{ext}"

    def set_override(self, path: str | Path) -> None:
        self._override = Path(path) if path else None
        self._cached = None

    def is_available(self) -> bool:
        try:
            self.find()
            return True
        except FFmpegNotFoundError:
            return False

    def find(self) -> FFmpegBinary:
        if self._cached is not None:
            return self._cached
        for candidate in self._candidates():
            if candidate is None:
                continue
            if candidate.exists():
                version = _query_version(candidate)
                if version is not None:
                    self._cached = FFmpegBinary(path=candidate, version=version)
                    log.info("Using FFmpeg: %s", self._cached)
                    return self._cached
        raise FFmpegNotFoundError(
            "FFmpeg not found. Install via the in-app installer "
            "(Settings → FFmpeg) or install system-wide."
        )

    def _candidates(self) -> list[Path | None]:
        out: list[Path | None] = []
        if self._override:
            out.append(self._override)
        out.append(self.bundled_binary)
        from_path = shutil.which("ffmpeg")
        if from_path:
            out.append(Path(from_path))
        return out


def _query_version(binary: Path) -> str | None:
    try:
        creationflags = 0
        if sys.platform == "win32":
            creationflags = 0x08000000  # CREATE_NO_WINDOW
        result = subprocess.run(
            [str(binary), "-version"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=creationflags,
        )
        if result.returncode != 0:
            return None
        first_line = result.stdout.splitlines()[0] if result.stdout else ""
        return first_line.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("FFmpeg probe failed for %s: %s", binary, exc)
        return None
