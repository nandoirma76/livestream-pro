"""Modal dialog for creating / editing a Stream."""
from __future__ import annotations


from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from modules.core.app_context import AppContext
from modules.database.models import Stream
from modules.ffmpeg_manager.encoder import ENCODER_PRESETS
from modules.ui.platforms import PLATFORMS, find_platform, names


_RESOLUTION_PRESETS = (
    "854x480", "1280x720", "1920x1080", "2560x1440", "3840x2160",
)


class StreamEditorDialog(QDialog):
    """Create / edit a Stream + (optionally) its credential key."""

    def __init__(self, ctx: AppContext, stream: Stream | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._existing = stream is not None
        self._stream: Stream = Stream() if stream is None else _clone(stream)
        self._original_key = ctx.stream_manager.stream_key(self._stream.id) if self._existing else ""

        self.setWindowTitle("Edit Stream" if self._existing else "New Stream")
        self.setMinimumSize(720, 620)

        layout = QVBoxLayout(self)
        title = QLabel(self.windowTitle())
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        tabs = QTabWidget()
        tabs.addTab(self._build_general_tab(), "General")
        tabs.addTab(self._build_video_tab(), "Video")
        tabs.addTab(self._build_audio_tab(), "Audio")
        tabs.addTab(self._build_advanced_tab(), "Advanced")
        layout.addWidget(tabs, 1)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        self._refresh_from_stream()

    # ---------- tab builders ----------
    def _build_general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)

        self._name = QLineEdit()
        self._name.setPlaceholderText("My Channel")
        form.addRow("Name", self._name)

        self._platform = QComboBox()
        self._platform.addItems(names())
        self._platform.currentTextChanged.connect(self._on_platform_changed)
        form.addRow("Platform", self._platform)

        self._rtmp_url = QLineEdit()
        self._rtmp_url.setPlaceholderText("rtmp://...")
        form.addRow("RTMP URL", self._rtmp_url)

        key_row = QHBoxLayout()
        self._stream_key = QLineEdit()
        self._stream_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._stream_key.setPlaceholderText("(encrypted on disk)")
        key_row.addWidget(self._stream_key, 1)
        show_btn = QPushButton("Show")
        show_btn.setObjectName("ghost")
        show_btn.setCheckable(True)
        show_btn.toggled.connect(
            lambda c: self._stream_key.setEchoMode(
                QLineEdit.EchoMode.Normal if c else QLineEdit.EchoMode.Password
            )
        )
        key_row.addWidget(show_btn)
        wrap = QWidget()
        wrap.setLayout(key_row)
        form.addRow("Stream key", wrap)

        self._enabled = QCheckBox("Channel is enabled (eligible for auto-start)")
        form.addRow("", self._enabled)

        self._auto_restart = QCheckBox("Auto-restart on crash (watchdog)")
        form.addRow("", self._auto_restart)

        return w

    def _build_video_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)

        source_row = QHBoxLayout()
        self._video_source = QLineEdit()
        self._video_source.setPlaceholderText("/path/to/video.mp4  or  a playlist id")
        source_row.addWidget(self._video_source, 1)
        browse = QPushButton("Browse...")
        browse.setObjectName("ghost")
        browse.clicked.connect(self._browse_video)
        source_row.addWidget(browse)
        wrap = QWidget()
        wrap.setLayout(source_row)
        form.addRow("Video source", wrap)

        self._source_type = QComboBox()
        self._source_type.addItems(["file", "playlist"])
        self._source_type.currentTextChanged.connect(self._on_source_type_changed)
        form.addRow("Source type", self._source_type)

        self._encoder_preset = QComboBox()
        for name, p in ENCODER_PRESETS.items():
            self._encoder_preset.addItem(f"{name} — {p.description}", userData=name)
        self._encoder_preset.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("Quality preset", self._encoder_preset)

        self._resolution = QComboBox()
        self._resolution.addItems(_RESOLUTION_PRESETS)
        self._resolution.setEditable(True)
        form.addRow("Resolution", self._resolution)

        self._fps = QSpinBox()
        self._fps.setRange(15, 120)
        self._fps.setValue(30)
        form.addRow("FPS", self._fps)

        self._bitrate = QSpinBox()
        self._bitrate.setRange(500, 25000)
        self._bitrate.setSuffix(" kbps")
        self._bitrate.setSingleStep(250)
        form.addRow("Video bitrate", self._bitrate)

        self._encoder = QComboBox()
        self._encoder.addItem("auto (detect best)", userData="auto")
        for enc in ("libx264", "h264_nvenc", "h264_amf", "h264_qsv", "h264_videotoolbox"):
            self._encoder.addItem(enc, userData=enc)
        form.addRow("Encoder", self._encoder)

        self._loop = QCheckBox("Loop seamlessly (recommended for 24/7)")
        self._shuffle = QCheckBox("Shuffle playlist (if source is a playlist)")
        form.addRow("", self._loop)
        form.addRow("", self._shuffle)

        return w

    def _build_audio_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)

        self._audio_bitrate = QSpinBox()
        self._audio_bitrate.setRange(64, 320)
        self._audio_bitrate.setSuffix(" kbps")
        self._audio_bitrate.setSingleStep(16)
        form.addRow("Audio bitrate", self._audio_bitrate)

        self._mute_original = QCheckBox("Mute original audio track")
        form.addRow("", self._mute_original)

        bg_row = QHBoxLayout()
        self._bg_music = QLineEdit()
        self._bg_music.setPlaceholderText("Background music file (mp3 / wav / aac / flac)")
        bg_row.addWidget(self._bg_music, 1)
        browse = QPushButton("Browse...")
        browse.setObjectName("ghost")
        browse.clicked.connect(self._browse_audio)
        bg_row.addWidget(browse)
        wrap = QWidget()
        wrap.setLayout(bg_row)
        form.addRow("Background music", wrap)

        self._bg_volume = QDoubleSpinBox()
        self._bg_volume.setRange(0.0, 1.0)
        self._bg_volume.setSingleStep(0.05)
        self._bg_volume.setDecimals(2)
        form.addRow("BG volume", self._bg_volume)

        return w

    def _build_advanced_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)

        wm_row = QHBoxLayout()
        self._watermark = QLineEdit()
        self._watermark.setPlaceholderText("/path/to/watermark.png (transparent)")
        wm_row.addWidget(self._watermark, 1)
        browse = QPushButton("Browse...")
        browse.setObjectName("ghost")
        browse.clicked.connect(self._browse_watermark)
        wm_row.addWidget(browse)
        wrap = QWidget()
        wrap.setLayout(wm_row)
        form.addRow("Watermark", wrap)

        self._overlay_text = QLineEdit()
        self._overlay_text.setPlaceholderText("Burned-in caption (e.g. @your_handle)")
        form.addRow("Overlay text", self._overlay_text)

        self._extra_args = QTextEdit()
        self._extra_args.setPlaceholderText(
            "Extra ffmpeg arguments (advanced — passed verbatim before the output URL)"
        )
        self._extra_args.setFixedHeight(80)
        form.addRow("Extra FFmpeg args", self._extra_args)

        info = QGroupBox("Notes")
        info_layout = QVBoxLayout(info)
        info_layout.addWidget(QLabel(
            "Watermark is overlaid in the top-right at 18% width. Overlay text "
            "is rendered along the bottom-left with a translucent box."
        ))
        form.addRow(info)

        return w

    # ---------- behaviour ----------
    def _refresh_from_stream(self) -> None:
        s = self._stream
        self._name.setText(s.name)

        idx = self._platform.findText(s.platform, Qt.MatchFlag.MatchFixedString)
        self._platform.setCurrentIndex(idx if idx >= 0 else self._platform.count() - 1)
        self._rtmp_url.setText(s.rtmp_url or find_platform(s.platform).rtmp_url)
        self._stream_key.setText(self._original_key)
        self._enabled.setChecked(s.enabled)
        self._auto_restart.setChecked(s.auto_restart)

        self._video_source.setText(s.video_source)
        self._source_type.setCurrentText(s.source_type)
        for i in range(self._encoder_preset.count()):
            if self._encoder_preset.itemData(i) == s.encoder_preset:
                self._encoder_preset.setCurrentIndex(i)
                break
        if self._resolution.findText(s.resolution) < 0:
            self._resolution.addItem(s.resolution)
        self._resolution.setCurrentText(s.resolution)
        self._fps.setValue(s.fps or 30)
        self._bitrate.setValue(s.bitrate_kbps or 3500)
        for i in range(self._encoder.count()):
            if self._encoder.itemData(i) == s.encoder:
                self._encoder.setCurrentIndex(i)
                break
        self._loop.setChecked(s.loop)
        self._shuffle.setChecked(s.shuffle)

        self._audio_bitrate.setValue(s.audio_bitrate_kbps or 128)
        self._mute_original.setChecked(s.mute_original_audio)
        self._bg_music.setText(s.background_music)
        self._bg_volume.setValue(s.background_music_volume)

        self._watermark.setText(s.watermark_path)
        self._overlay_text.setText(s.overlay_text)
        self._extra_args.setPlainText(s.extra_ffmpeg_args)

    def _on_platform_changed(self, name: str) -> None:
        p = find_platform(name)
        # Only auto-fill if user hasn't typed something custom yet
        if not self._rtmp_url.text() or self._rtmp_url.text() in (q.rtmp_url for q in PLATFORMS):
            self._rtmp_url.setText(p.rtmp_url)
        self._stream_key.setPlaceholderText(p.placeholder)

    def _on_preset_changed(self) -> None:
        key = self._encoder_preset.currentData()
        preset = ENCODER_PRESETS.get(key)
        if preset is None:
            return
        self._resolution.setCurrentText(preset.resolution)
        self._fps.setValue(preset.fps)
        self._bitrate.setValue(preset.bitrate_kbps)
        self._audio_bitrate.setValue(preset.audio_bitrate_kbps)

    def _on_source_type_changed(self, value: str) -> None:
        if value == "playlist":
            self._video_source.setPlaceholderText("(use the dropdown below or paste a playlist id)")
        else:
            self._video_source.setPlaceholderText("/path/to/video.mp4")

    def _browse_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select video file", "",
            "Video files (*.mp4 *.mkv *.mov *.avi *.flv *.webm *.m4v *.ts);;All files (*)",
        )
        if path:
            self._video_source.setText(path)
            self._source_type.setCurrentText("file")

    def _browse_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select audio file", "",
            "Audio files (*.mp3 *.wav *.aac *.flac *.m4a);;All files (*)",
        )
        if path:
            self._bg_music.setText(path)

    def _browse_watermark(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select watermark image", "",
            "Image files (*.png *.jpg *.jpeg *.bmp);;All files (*)",
        )
        if path:
            self._watermark.setText(path)

    def _on_accept(self) -> None:
        s = self._stream
        s.name = self._name.text().strip() or "Untitled"
        s.platform = self._platform.currentText()
        s.rtmp_url = self._rtmp_url.text().strip()
        s.video_source = self._video_source.text().strip()
        s.source_type = self._source_type.currentText()
        s.encoder_preset = self._encoder_preset.currentData() or "medium"
        s.resolution = self._resolution.currentText().strip() or "1280x720"
        s.fps = self._fps.value()
        s.bitrate_kbps = self._bitrate.value()
        s.encoder = self._encoder.currentData() or "auto"
        s.loop = self._loop.isChecked()
        s.shuffle = self._shuffle.isChecked()
        s.audio_bitrate_kbps = self._audio_bitrate.value()
        s.mute_original_audio = self._mute_original.isChecked()
        s.background_music = self._bg_music.text().strip()
        s.background_music_volume = self._bg_volume.value()
        s.watermark_path = self._watermark.text().strip()
        s.overlay_text = self._overlay_text.text().strip()
        s.extra_ffmpeg_args = self._extra_args.toPlainText().strip()
        s.enabled = self._enabled.isChecked()
        s.auto_restart = self._auto_restart.isChecked()

        key = self._stream_key.text().strip()
        self._ctx.stream_manager.save(s, stream_key=key)
        self.accept()


def _clone(s: Stream) -> Stream:
    return Stream(**s.to_row())
