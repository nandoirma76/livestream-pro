"""Settings view — app preferences + FFmpeg installer + import/export."""
from __future__ import annotations

import json
import zipfile

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from modules.core.app_context import AppContext
from modules.ffmpeg_manager.installer import InstallProgress


class _InstallerThread(QThread):
    progress = Signal(object)  # InstallProgress
    finished_ok = Signal(str)
    finished_err = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

    def run(self) -> None:
        try:
            path = self._ctx.installer.install(progress=self.progress.emit)
            self.finished_ok.emit(str(path))
        except Exception as exc:  # noqa: BLE001
            self.finished_err.emit(str(exc))


class SettingsView(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._installer_thread: _InstallerThread | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        subtitle = QLabel("App preferences, FFmpeg, import/export.")
        subtitle.setObjectName("pageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        tabs = QTabWidget()
        tabs.addTab(self._build_general(), "General")
        tabs.addTab(self._build_ffmpeg(), "FFmpeg")
        tabs.addTab(self._build_backup(), "Backup")
        tabs.addTab(self._build_about(), "About")
        root.addWidget(tabs, 1)

    # ---------- General ----------
    def _build_general(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(12)

        cfg = self._ctx.config_manager.config

        self._tray = QCheckBox("Minimize to system tray on close")
        self._tray.setChecked(cfg.minimize_to_tray)
        form.addRow("", self._tray)

        self._start_minimized = QCheckBox("Start application minimized")
        self._start_minimized.setChecked(cfg.start_minimized)
        form.addRow("", self._start_minimized)

        self._notifs = QCheckBox("Enable in-app notifications")
        self._notifs.setChecked(cfg.notifications_enabled)
        form.addRow("", self._notifs)

        self._auto_updates = QCheckBox("Check for updates on startup")
        self._auto_updates.setChecked(cfg.auto_check_updates)
        form.addRow("", self._auto_updates)

        self._max_streams = QSpinBox()
        self._max_streams.setRange(1, 64)
        self._max_streams.setValue(cfg.max_concurrent_streams)
        form.addRow("Max concurrent streams", self._max_streams)

        self._watchdog_interval = QSpinBox()
        self._watchdog_interval.setRange(1, 120)
        self._watchdog_interval.setSuffix(" s")
        self._watchdog_interval.setValue(int(cfg.watchdog_interval_s))
        form.addRow("Watchdog interval", self._watchdog_interval)

        self._memory_minutes = QSpinBox()
        self._memory_minutes.setRange(1, 1440)
        self._memory_minutes.setSuffix(" min")
        self._memory_minutes.setValue(cfg.memory_cleanup_interval_minutes)
        form.addRow("Memory cleanup", self._memory_minutes)

        self._network_url = QLineEdit(cfg.network_check_url)
        form.addRow("Network check URL", self._network_url)

        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self._save_general)
        form.addRow("", save)
        return w

    def _save_general(self) -> None:
        self._ctx.config_manager.update(
            minimize_to_tray=self._tray.isChecked(),
            start_minimized=self._start_minimized.isChecked(),
            notifications_enabled=self._notifs.isChecked(),
            auto_check_updates=self._auto_updates.isChecked(),
            max_concurrent_streams=self._max_streams.value(),
            watchdog_interval_s=float(self._watchdog_interval.value()),
            memory_cleanup_interval_minutes=self._memory_minutes.value(),
            network_check_url=self._network_url.text().strip(),
        )
        self._ctx.notifications.enable(self._notifs.isChecked())
        QMessageBox.information(self, "Settings", "Saved. Some changes apply on restart.")

    # ---------- FFmpeg ----------
    def _build_ffmpeg(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        status_row = QHBoxLayout()
        self._ffmpeg_status = QLabel("Checking ...")
        status_row.addWidget(self._ffmpeg_status)
        status_row.addStretch(1)

        check_btn = QPushButton("Re-check")
        check_btn.setObjectName("ghost")
        check_btn.clicked.connect(self._refresh_ffmpeg_status)
        status_row.addWidget(check_btn)

        self._install_btn = QPushButton("Install FFmpeg (portable)")
        self._install_btn.setObjectName("primary")
        self._install_btn.clicked.connect(self._on_install_ffmpeg)
        status_row.addWidget(self._install_btn)

        layout.addLayout(status_row)

        # Override path
        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("Override path:"))
        self._override = QLineEdit(self._ctx.config_manager.config.ffmpeg_path)
        path_row.addWidget(self._override, 1)
        browse = QPushButton("Browse...")
        browse.setObjectName("ghost")
        browse.clicked.connect(self._browse_ffmpeg)
        path_row.addWidget(browse)
        save_path = QPushButton("Save path")
        save_path.setObjectName("ghost")
        save_path.clicked.connect(self._on_save_override)
        path_row.addWidget(save_path)
        layout.addLayout(path_row)

        self._install_progress = QProgressBar()
        self._install_progress.setRange(0, 100)
        self._install_progress.setValue(0)
        self._install_progress.setVisible(False)
        layout.addWidget(self._install_progress)

        self._install_stage = QLabel("")
        self._install_stage.setVisible(False)
        layout.addWidget(self._install_stage)

        layout.addWidget(QLabel("Detected hardware encoders:"))
        self._encoders_label = QLabel("—")
        self._encoders_label.setWordWrap(True)
        layout.addWidget(self._encoders_label)

        layout.addStretch(1)
        self._refresh_ffmpeg_status()
        return w

    def _refresh_ffmpeg_status(self) -> None:
        if self._ctx.locator.is_available():
            try:
                bin = self._ctx.locator.find()
                self._ffmpeg_status.setText(f"✔ {bin.version}\nPath: {bin.path}")
                # Refresh GPU detection
                self._ctx.gpu._ffmpeg = bin.path  # noqa: SLF001
                info = self._ctx.gpu.detect(refresh=True)
                if info.friendly:
                    self._encoders_label.setText(
                        " · ".join(info.friendly)
                        + f"\nBest H.264 encoder: {info.best_h264}"
                    )
                else:
                    self._encoders_label.setText("Software only (libx264). Best H.264 encoder: libx264")
            except Exception as exc:  # noqa: BLE001
                self._ffmpeg_status.setText(f"⚠ {exc}")
        else:
            self._ffmpeg_status.setText(
                "✘ FFmpeg not found. Click 'Install FFmpeg (portable)' or set an override path."
            )
            self._encoders_label.setText("—")

    def _browse_ffmpeg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Locate ffmpeg binary", "",
            "FFmpeg binary (ffmpeg ffmpeg.exe);;All files (*)",
        )
        if path:
            self._override.setText(path)

    def _on_save_override(self) -> None:
        self._ctx.config_manager.update(ffmpeg_path=self._override.text().strip())
        self._ctx.locator.set_override(self._override.text().strip())
        self._refresh_ffmpeg_status()

    def _on_install_ffmpeg(self) -> None:
        if not self._ctx.installer.is_supported_platform():
            QMessageBox.information(
                self, "Not supported",
                "Portable FFmpeg installer is Windows/Linux x86_64 only.\n"
                "On macOS run `brew install ffmpeg`.",
            )
            return
        if self._installer_thread is not None and self._installer_thread.isRunning():
            return
        self._install_btn.setEnabled(False)
        self._install_progress.setVisible(True)
        self._install_progress.setRange(0, 0)
        self._install_stage.setText("Starting download ...")
        self._install_stage.setVisible(True)

        thread = _InstallerThread(self._ctx, parent=self)
        thread.progress.connect(self._on_install_progress)
        thread.finished_ok.connect(self._on_install_ok)
        thread.finished_err.connect(self._on_install_err)
        thread.start()
        self._installer_thread = thread

    def _on_install_progress(self, progress: InstallProgress) -> None:
        if progress.total > 0:
            self._install_progress.setRange(0, 100)
            self._install_progress.setValue(int(progress.percent))
        self._install_stage.setText(f"{progress.stage}: {progress.message}")

    def _on_install_ok(self, path: str) -> None:
        self._install_btn.setEnabled(True)
        self._install_progress.setVisible(False)
        self._install_stage.setText(f"Done — {path}")
        self._ctx.config_manager.update(ffmpeg_path=path)
        self._ctx.locator.set_override(path)
        self._refresh_ffmpeg_status()
        QMessageBox.information(self, "Installed", f"FFmpeg installed at:\n{path}")

    def _on_install_err(self, message: str) -> None:
        self._install_btn.setEnabled(True)
        self._install_progress.setVisible(False)
        self._install_stage.setText(f"Failed: {message}")
        QMessageBox.warning(self, "Install failed", message)

    # ---------- Backup ----------
    def _build_backup(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel(
            "Backup packages the SQLite database + app.json into a single .lspbundle\n"
            "zip file (encrypted credentials are NOT included — back up your "
            "config/secret.key separately if you want full restore)."
        ))

        export_btn = QPushButton("Export bundle (.lspbundle)")
        export_btn.setObjectName("primary")
        export_btn.clicked.connect(self._on_export_bundle)
        layout.addWidget(export_btn)

        import_btn = QPushButton("Restore bundle ...")
        import_btn.setObjectName("ghost")
        import_btn.clicked.connect(self._on_import_bundle)
        layout.addWidget(import_btn)

        layout.addStretch(1)
        return w

    def _on_export_bundle(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export configuration bundle", "livestream-pro.lspbundle",
            "LiveStream Pro bundle (*.lspbundle)",
        )
        if not path:
            return
        root = self._ctx.root
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for sub in ("database", "config"):
                base = root / sub
                if not base.exists():
                    continue
                for f in base.iterdir():
                    if not f.is_file():
                        continue
                    if f.name in {"secret.key", "credentials.enc"}:
                        # never include in bundle
                        continue
                    zf.write(f, arcname=f"{sub}/{f.name}")
            manifest = {
                "version": self._ctx.app_version,
                "exported_by": "livestream-pro",
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        QMessageBox.information(self, "Export", f"Bundle written to:\n{path}")

    def _on_import_bundle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Restore bundle", "", "LiveStream Pro bundle (*.lspbundle *.zip)"
        )
        if not path:
            return
        try:
            with zipfile.ZipFile(path) as zf:
                zf.extractall(self._ctx.root)
            QMessageBox.information(
                self, "Restore",
                "Bundle restored. Restart the application for changes to take effect.",
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Restore failed", str(exc))

    # ---------- About ----------
    def _build_about(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        title = QLabel(f"{self._ctx.app_name}  v{self._ctx.app_version}")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        layout.addWidget(title)

        about = QTextEdit()
        about.setReadOnly(True)
        about.setPlainText(
            "LiveStream Pro is a multi-stream, automated, 24/7-ready broadcasting suite\n"
            "for Windows, Linux, and macOS. Built with Python 3.12 + PySide6 + FFmpeg.\n\n"
            "Features:\n"
            "  • Unlimited simultaneous RTMP streams\n"
            "  • YouTube, TikTok, Facebook, Twitch, Kick, custom RTMP\n"
            "  • NVENC / AMF / QuickSync / VideoToolbox / libx264 fallback\n"
            "  • Seamless looping, playlists, schedules\n"
            "  • Watchdog auto-recovery, network monitoring\n"
            "  • Encrypted credentials, import/export\n"
            "  • Modern dark + glassmorphism UI\n\n"
            f"Project root: {self._ctx.root}\n"
        )
        layout.addWidget(about, 1)

        check_btn = QPushButton("Check for updates")
        check_btn.setObjectName("ghost")
        check_btn.clicked.connect(self._on_check_updates)
        layout.addWidget(check_btn)

        self._update_label = QLabel("")
        layout.addWidget(self._update_label)
        return w

    def _on_check_updates(self) -> None:
        info = self._ctx.updater.check(current_version=self._ctx.app_version)
        if info.available:
            self._update_label.setText(
                f"Update available: v{info.latest} (current v{info.current}). "
                f"See: {info.url}"
            )
        else:
            self._update_label.setText(f"Up to date (v{info.current}).")
