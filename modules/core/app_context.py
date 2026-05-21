"""Wire all services together (DB, config, FFmpeg, stream manager, scheduler...)

The UI receives a single :class:`AppContext` instance and pulls everything it
needs from there.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from modules.ai.ai_assistant import AIAssistant
from modules.analytics.analytics import Analytics
from modules.applog.logger import get_dispatcher, get_logger
from modules.core.config import AppConfig, ConfigManager
from modules.core.stream_manager import StreamManager
from modules.database.db import Database
from modules.ffmpeg_manager.ffmpeg_locator import FFmpegLocator
from modules.ffmpeg_manager.gpu_detector import GpuDetector
from modules.ffmpeg_manager.installer import FFmpegInstaller
from modules.notifications.notify import NotificationCenter
from modules.playlist.playlist_manager import PlaylistManager
from modules.recovery.watchdog import Watchdog
from modules.scheduler.scheduler import StreamScheduler
from modules.security.crypto import CredentialStore
from modules.updater.updater import UpdateChecker

log = get_logger("core.context")


@dataclass
class AppContext:
    root: Path
    app_name: str
    app_version: str
    config_manager: ConfigManager
    db: Database
    credentials: CredentialStore
    locator: FFmpegLocator
    gpu: GpuDetector
    installer: FFmpegInstaller
    playlists: PlaylistManager
    stream_manager: StreamManager
    scheduler: StreamScheduler
    watchdog: Watchdog
    analytics: Analytics
    notifications: NotificationCenter
    updater: UpdateChecker
    ai: AIAssistant

    # ---------- factory ----------
    @classmethod
    def create(cls, *, root: Path, app_name: str, app_version: str) -> "AppContext":
        config_manager = ConfigManager(root / "config" / "app.json")
        cfg: AppConfig = config_manager.config

        db = Database(root / "database" / "livestream.db")
        credentials = CredentialStore(
            encrypted_path=root / "config" / "credentials.enc",
            key_path=root / "config" / "secret.key",
        )
        locator = FFmpegLocator(root, override_path=cfg.ffmpeg_path)
        # GPU detect happens lazily once we know we have a binary
        try:
            ffmpeg_path = locator.find().path
        except Exception:  # noqa: BLE001
            ffmpeg_path = root / "ffmpeg" / "bin" / "ffmpeg"
        gpu = GpuDetector(ffmpeg_path=ffmpeg_path)
        installer = FFmpegInstaller(root)
        playlists = PlaylistManager(db, root)
        notifications = NotificationCenter()
        notifications.enable(cfg.notifications_enabled)
        stream_manager = StreamManager(
            db=db, credentials=credentials, playlists=playlists,
            locator=locator, gpu=gpu, notifications=notifications, project_root=root,
        )
        scheduler = StreamScheduler(
            db,
            start_fn=stream_manager.start,
            stop_fn=stream_manager.stop,
        )
        watchdog = Watchdog(
            state_fn=stream_manager.process_state,
            frames_fn=stream_manager.frames,
            restart_fn=stream_manager.restart,
            enabled_ids_fn=stream_manager.enabled_live_targets,
            interval_s=cfg.watchdog_interval_s,
            memory_cleanup_minutes=cfg.memory_cleanup_interval_minutes,
            network_check_url=cfg.network_check_url,
        )
        analytics = Analytics(db)
        updater = UpdateChecker()
        ai = AIAssistant()

        ctx = cls(
            root=root,
            app_name=app_name,
            app_version=app_version,
            config_manager=config_manager,
            db=db,
            credentials=credentials,
            locator=locator,
            gpu=gpu,
            installer=installer,
            playlists=playlists,
            stream_manager=stream_manager,
            scheduler=scheduler,
            watchdog=watchdog,
            analytics=analytics,
            notifications=notifications,
            updater=updater,
            ai=ai,
        )
        scheduler.start()
        watchdog.start()
        get_dispatcher()  # make sure dispatcher exists
        return ctx

    # ---------- lifecycle ----------
    def shutdown(self) -> None:
        log.info("Shutting down context ...")
        try:
            self.stream_manager.stop_all()
        finally:
            self.scheduler.stop()
            self.watchdog.stop()
            self.config_manager.save()
            self.db.close()
