"""FFmpeg installer, GPU detection, encoder presets, and stream subprocess."""
from modules.ffmpeg_manager.encoder import (
    ENCODER_PRESETS,
    EncoderPreset,
    build_stream_command,
)
from modules.ffmpeg_manager.ffmpeg_locator import (
    FFmpegLocator,
    FFmpegNotFoundError,
)
from modules.ffmpeg_manager.gpu_detector import GpuDetector, GpuInfo
from modules.ffmpeg_manager.installer import FFmpegInstaller, InstallProgress
from modules.ffmpeg_manager.stream_process import (
    StreamMetrics,
    StreamProcess,
    StreamProcessState,
)

__all__ = [
    "ENCODER_PRESETS",
    "EncoderPreset",
    "FFmpegInstaller",
    "FFmpegLocator",
    "FFmpegNotFoundError",
    "GpuDetector",
    "GpuInfo",
    "InstallProgress",
    "StreamMetrics",
    "StreamProcess",
    "StreamProcessState",
    "build_stream_command",
]
