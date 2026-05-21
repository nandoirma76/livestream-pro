"""Download a portable FFmpeg build and extract it into ``ffmpeg/bin``.

Supports Windows (gyan.dev essentials build) and Linux (johnvansickle static).
On macOS we point users to ``brew install ffmpeg`` because Apple's notarization
on portable builds is finicky.

Designed to run in a background thread; emits progress via a callback.
"""
from __future__ import annotations

import io
import platform
import shutil
import stat
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from modules.applog.logger import get_logger

log = get_logger("ffmpeg.installer")


# Stable redirect URLs hosted by upstream vendors.
WINDOWS_URL = (
    "https://github.com/GyanD/codexffmpeg/releases/download/"
    "7.0/ffmpeg-7.0-essentials_build.zip"
)
LINUX_X86_64_URL = (
    "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
)


@dataclass
class InstallProgress:
    stage: str  # downloading | extracting | done | error
    received: int = 0
    total: int = 0
    message: str = ""

    @property
    def percent(self) -> float:
        if self.total <= 0:
            return 0.0
        return min(100.0, self.received * 100.0 / self.total)


ProgressFn = Callable[[InstallProgress], None]


class FFmpegInstaller:
    def __init__(self, project_root: Path) -> None:
        self._root = project_root
        self._dest_dir = project_root / "ffmpeg"
        self._bin_dir = self._dest_dir / "bin"

    # ---------- public API ----------
    def is_supported_platform(self) -> bool:
        return sys.platform in ("win32", "linux")

    def install(self, progress: ProgressFn | None = None) -> Path:
        if progress is None:
            def progress(_: InstallProgress) -> None:  # noqa: D401, ARG001
                pass
        url = self._pick_url()
        log.info("Downloading FFmpeg from %s", url)
        data = self._download(url, progress)
        log.info("Extracting %d bytes ...", len(data))
        progress(InstallProgress(stage="extracting", received=0, total=len(data),
                                 message="Extracting archive"))
        binary = self._extract(data, url)
        log.info("FFmpeg installed at %s", binary)
        progress(InstallProgress(stage="done", message=str(binary)))
        return binary

    # ---------- internals ----------
    def _pick_url(self) -> str:
        if sys.platform == "win32":
            return WINDOWS_URL
        if sys.platform == "linux":
            arch = platform.machine().lower()
            if arch not in ("x86_64", "amd64"):
                raise RuntimeError(
                    f"No portable FFmpeg available for Linux/{arch}. "
                    f"Install ffmpeg via your package manager."
                )
            return LINUX_X86_64_URL
        raise RuntimeError(
            "Portable FFmpeg installer is only supported on Windows and Linux x86_64. "
            "On macOS run `brew install ffmpeg`."
        )

    def _download(self, url: str, progress: ProgressFn) -> bytes:
        with requests.get(url, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length") or 0)
            chunks: list[bytes] = []
            received = 0
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                chunks.append(chunk)
                received += len(chunk)
                progress(InstallProgress(
                    stage="downloading", received=received, total=total,
                    message=f"Downloaded {received // 1024} KB",
                ))
            return b"".join(chunks)

    def _extract(self, data: bytes, source_url: str) -> Path:
        self._bin_dir.mkdir(parents=True, exist_ok=True)
        if source_url.endswith(".zip"):
            return self._extract_zip(data)
        if source_url.endswith(".tar.xz") or source_url.endswith(".txz"):
            return self._extract_tar_xz(data)
        raise RuntimeError(f"Unknown archive format: {source_url}")

    def _extract_zip(self, data: bytes) -> Path:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            # find ffmpeg.exe + ffprobe.exe (path may be nested in a top-level dir)
            for name in zf.namelist():
                tail = name.rsplit("/", 1)[-1]
                if tail in {"ffmpeg.exe", "ffprobe.exe"}:
                    out = self._bin_dir / tail
                    with zf.open(name) as src, open(out, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        ff = self._bin_dir / "ffmpeg.exe"
        if not ff.exists():
            raise RuntimeError("Archive did not contain ffmpeg.exe")
        return ff

    def _extract_tar_xz(self, data: bytes) -> Path:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tf:
            for member in tf.getmembers():
                tail = member.name.rsplit("/", 1)[-1]
                if tail in {"ffmpeg", "ffprobe"} and member.isfile():
                    f = tf.extractfile(member)
                    if f is None:
                        continue
                    out = self._bin_dir / tail
                    out.write_bytes(f.read())
                    out.chmod(out.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        ff = self._bin_dir / "ffmpeg"
        if not ff.exists():
            raise RuntimeError("Archive did not contain ffmpeg")
        return ff
