"""Encoder presets + FFmpeg command builder for RTMP streaming.

This is where the actual FFmpeg pipeline is constructed:

* ``-stream_loop -1`` for seamless looping of a single file.
* ``-re`` for realtime read so we don't run the file faster than playback.
* H.264 video encoder selected by name (NVENC / AMF / QSV / libx264).
* AAC audio at the chosen bitrate.
* Optional watermark overlay and burned-in text overlay.
* Optional background music mixed with the original audio.
* FLV output to the RTMP endpoint.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class EncoderPreset:
    name: str
    width: int
    height: int
    fps: int
    bitrate_kbps: int
    audio_bitrate_kbps: int
    description: str

    @property
    def resolution(self) -> str:
        return f"{self.width}x{self.height}"


ENCODER_PRESETS: dict[str, EncoderPreset] = {
    "low": EncoderPreset(
        name="low",
        width=854, height=480, fps=30,
        bitrate_kbps=1500, audio_bitrate_kbps=96,
        description="480p30 - 1.5 Mbps (low bandwidth)",
    ),
    "medium": EncoderPreset(
        name="medium",
        width=1280, height=720, fps=30,
        bitrate_kbps=3500, audio_bitrate_kbps=128,
        description="720p30 - 3.5 Mbps (recommended)",
    ),
    "high": EncoderPreset(
        name="high",
        width=1920, height=1080, fps=30,
        bitrate_kbps=6000, audio_bitrate_kbps=160,
        description="1080p30 - 6 Mbps",
    ),
    "ultra": EncoderPreset(
        name="ultra",
        width=1920, height=1080, fps=60,
        bitrate_kbps=9000, audio_bitrate_kbps=192,
        description="1080p60 - 9 Mbps (premium)",
    ),
}


def _safe_drawtext_text(text: str) -> str:
    """Escape characters for FFmpeg drawtext filter."""
    return (
        text.replace("\\", r"\\\\")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace("%", r"\%")
    )


def build_stream_command(
    *,
    ffmpeg_path: Path,
    input_path: str,
    rtmp_url: str,
    stream_key: str,
    encoder: str = "libx264",
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    bitrate_kbps: int = 3500,
    audio_bitrate_kbps: int = 128,
    loop: bool = True,
    mute_original_audio: bool = False,
    background_music: str | None = None,
    background_music_volume: float = 0.6,
    watermark_path: str | None = None,
    overlay_text: str | None = None,
    extra_args: Iterable[str] = (),
) -> list[str]:
    """Build a complete FFmpeg argv for one streaming session.

    The command writes to ``{rtmp_url}/{stream_key}`` (joined with a slash if
    the URL doesn't already end with one).
    """
    cmd: list[str] = [
        str(ffmpeg_path),
        "-hide_banner",
        "-loglevel", "info",
        "-nostats",  # we parse -progress instead
        "-progress", "pipe:1",
    ]
    if loop:
        cmd += ["-stream_loop", "-1"]
    cmd += ["-re", "-i", input_path]

    # Optional background music input
    bg_input_idx: int | None = None
    if background_music:
        bg_input_idx = 1
        cmd += ["-stream_loop", "-1", "-i", background_music]

    # Optional watermark input
    wm_input_idx: int | None = None
    if watermark_path:
        wm_input_idx = (bg_input_idx + 1) if bg_input_idx is not None else 1
        cmd += ["-i", watermark_path]

    # Build filtergraph
    filters: list[str] = []
    last_v = "[0:v]"

    scale_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}"
    )
    filters.append(f"{last_v}{scale_filter}[v0]")
    last_v = "[v0]"

    if wm_input_idx is not None:
        filters.append(
            f"[{wm_input_idx}:v]format=rgba,scale=iw*0.18:-1[wm];"
            f"{last_v}[wm]overlay=W-w-20:20[v1]"
        )
        last_v = "[v1]"

    if overlay_text:
        safe = _safe_drawtext_text(overlay_text)
        filters.append(
            f"{last_v}drawtext=text='{safe}':"
            f"fontcolor=white:fontsize=24:x=20:y=H-th-20:"
            f"box=1:boxcolor=black@0.45:boxborderw=8[v2]"
        )
        last_v = "[v2]"

    audio_label: str | None = None
    if mute_original_audio and background_music is None:
        # No audio at all — let ffmpeg emit silence so platforms still accept the stream
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        audio_label = f"[{(wm_input_idx + 1) if wm_input_idx is not None else (bg_input_idx + 1 if bg_input_idx is not None else 1)}:a]"
    elif background_music and not mute_original_audio:
        # Mix original audio with looped bg music
        filters.append(
            f"[0:a]volume=1.0[a0];"
            f"[{bg_input_idx}:a]volume={background_music_volume:.3f}[a1];"
            f"[a0][a1]amix=inputs=2:duration=longest:dropout_transition=2,"
            f"loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
        )
        audio_label = "[aout]"
    elif background_music and mute_original_audio:
        filters.append(
            f"[{bg_input_idx}:a]volume={background_music_volume:.3f},"
            f"loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
        )
        audio_label = "[aout]"
    else:
        filters.append("[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
        audio_label = "[aout]"

    filter_complex = ";".join(filters)
    cmd += ["-filter_complex", filter_complex]
    cmd += ["-map", last_v, "-map", audio_label]

    # Video encoder
    cmd += _encoder_args(encoder, bitrate_kbps, fps)

    # Audio
    cmd += [
        "-c:a", "aac",
        "-b:a", f"{audio_bitrate_kbps}k",
        "-ar", "44100",
        "-ac", "2",
    ]

    cmd += list(extra_args)

    # Output
    cmd += [
        "-f", "flv",
        "-flvflags", "no_duration_filesize",
        _join_rtmp(rtmp_url, stream_key),
    ]
    return cmd


def _join_rtmp(rtmp_url: str, key: str) -> str:
    if not key:
        return rtmp_url
    if rtmp_url.endswith("/"):
        return rtmp_url + key
    return rtmp_url + "/" + key


def _encoder_args(encoder: str, bitrate_kbps: int, fps: int) -> list[str]:
    """Return encoder-specific FFmpeg flags."""
    br = f"{bitrate_kbps}k"
    max_br = f"{int(bitrate_kbps * 1.07)}k"
    buf = f"{bitrate_kbps * 2}k"
    keyint = max(fps * 2, 30)

    if encoder == "libx264":
        return [
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-tune", "zerolatency",
            "-profile:v", "high",
            "-pix_fmt", "yuv420p",
            "-b:v", br, "-maxrate", max_br, "-bufsize", buf,
            "-g", str(keyint), "-keyint_min", str(keyint),
            "-sc_threshold", "0",
        ]
    if encoder == "h264_nvenc":
        return [
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-tune", "ll",
            "-profile:v", "high",
            "-rc", "cbr",
            "-pix_fmt", "yuv420p",
            "-b:v", br, "-maxrate", max_br, "-bufsize", buf,
            "-g", str(keyint),
        ]
    if encoder == "h264_amf":
        return [
            "-c:v", "h264_amf",
            "-quality", "speed",
            "-rc", "cbr",
            "-profile:v", "high",
            "-pix_fmt", "yuv420p",
            "-b:v", br, "-maxrate", max_br, "-bufsize", buf,
            "-g", str(keyint),
        ]
    if encoder == "h264_qsv":
        return [
            "-c:v", "h264_qsv",
            "-preset", "veryfast",
            "-profile:v", "high",
            "-pix_fmt", "nv12",
            "-b:v", br, "-maxrate", max_br, "-bufsize", buf,
            "-g", str(keyint),
        ]
    if encoder == "h264_videotoolbox":
        return [
            "-c:v", "h264_videotoolbox",
            "-profile:v", "high",
            "-pix_fmt", "yuv420p",
            "-b:v", br, "-maxrate", max_br,
            "-g", str(keyint),
        ]
    # Fallback: software
    return [
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-tune", "zerolatency",
        "-pix_fmt", "yuv420p",
        "-b:v", br, "-maxrate", max_br, "-bufsize", buf,
        "-g", str(keyint),
    ]
