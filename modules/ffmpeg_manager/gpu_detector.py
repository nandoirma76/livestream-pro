"""Detect available hardware encoders from FFmpeg."""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from modules.applog.logger import get_logger

log = get_logger("ffmpeg.gpu")


# Mapping of FFmpeg encoder names to friendly labels.
_HW_ENCODERS: tuple[tuple[str, str, str], ...] = (
    # (ffmpeg_encoder, friendly_name, vendor)
    ("h264_nvenc", "NVIDIA NVENC (H.264)", "nvidia"),
    ("hevc_nvenc", "NVIDIA NVENC (HEVC)", "nvidia"),
    ("h264_amf", "AMD AMF (H.264)", "amd"),
    ("hevc_amf", "AMD AMF (HEVC)", "amd"),
    ("h264_qsv", "Intel QuickSync (H.264)", "intel"),
    ("hevc_qsv", "Intel QuickSync (HEVC)", "intel"),
    ("h264_videotoolbox", "Apple VideoToolbox (H.264)", "apple"),
    ("hevc_videotoolbox", "Apple VideoToolbox (HEVC)", "apple"),
    ("h264_vaapi", "Linux VAAPI (H.264)", "vaapi"),
)


@dataclass(frozen=True)
class GpuInfo:
    """Encoders ffmpeg reports as compiled in."""

    encoders: tuple[str, ...] = field(default_factory=tuple)
    friendly: tuple[str, ...] = field(default_factory=tuple)
    has_nvidia: bool = False
    has_amd: bool = False
    has_intel: bool = False
    has_apple: bool = False
    has_vaapi: bool = False

    @property
    def best_h264(self) -> str:
        """Pick the best H.264 encoder available, falling back to libx264."""
        for name in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_videotoolbox", "h264_vaapi"):
            if name in self.encoders:
                return name
        return "libx264"


class GpuDetector:
    def __init__(self, ffmpeg_path: Path) -> None:
        self._ffmpeg = ffmpeg_path
        self._cached: GpuInfo | None = None

    def detect(self, refresh: bool = False) -> GpuInfo:
        if self._cached is not None and not refresh:
            return self._cached
        encoders = _list_encoders(self._ffmpeg)
        available = tuple(e for e, _, _ in _HW_ENCODERS if e in encoders)
        friendly = tuple(label for e, label, _ in _HW_ENCODERS if e in available)
        info = GpuInfo(
            encoders=available,
            friendly=friendly,
            has_nvidia=any(e in available for e in ("h264_nvenc", "hevc_nvenc")),
            has_amd=any(e in available for e in ("h264_amf", "hevc_amf")),
            has_intel=any(e in available for e in ("h264_qsv", "hevc_qsv")),
            has_apple=any(e in available for e in ("h264_videotoolbox", "hevc_videotoolbox")),
            has_vaapi="h264_vaapi" in available,
        )
        log.info(
            "GPU encoders: %s (best H.264: %s)",
            ", ".join(info.friendly) or "software only",
            info.best_h264,
        )
        self._cached = info
        return info


def _list_encoders(ffmpeg: Path) -> set[str]:
    try:
        creationflags = 0
        if sys.platform == "win32":
            creationflags = 0x08000000
        result = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=creationflags,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("Encoder probe failed: %s", exc)
        return set()
    if result.returncode != 0:
        log.warning("ffmpeg -encoders exit %s", result.returncode)
        return set()
    return set(_parse_encoders(result.stdout.splitlines()))


def _parse_encoders(lines: Iterable[str]) -> Iterable[str]:
    in_table = False
    for raw in lines:
        line = raw.rstrip()
        if not in_table:
            if line.startswith(" ------"):
                in_table = True
            continue
        # rows look like: " V..... libx264              libx264 H.264 ..."
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            yield parts[1]
