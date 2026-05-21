"""Main application window — sidebar navigation, stacked views, system tray."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QIcon,
    QKeySequence,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from modules.applog.logger import get_logger
from modules.core.app_context import AppContext
from modules.notifications.notify import Notification
from modules.ui.analytics_view import AnalyticsView
from modules.ui.dashboard import DashboardView
from modules.ui.live_manager_view import LiveManagerView
from modules.ui.logs_view import LogsView
from modules.ui.playlist_view import PlaylistView
from modules.ui.scheduler_view import SchedulerView
from modules.ui.settings_view import SettingsView

log = get_logger("ui.main_window")


_NAV_ITEMS: tuple[tuple[str, str], ...] = (
    ("dashboard", "  📊  Dashboard"),
    ("live", "  🎬  Live Manager"),
    ("playlist", "  📂  Playlists"),
    ("scheduler", "  ⏰  Scheduler"),
    ("analytics", "  📈  Analytics"),
    ("logs", "  📝  Logs"),
    ("settings", "  ⚙️  Settings"),
)


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self._ctx = ctx
        self.setObjectName("mainWindow")
        self.setWindowTitle(f"{ctx.app_name}  v{ctx.app_version}")

        cfg = ctx.config_manager.config
        self.resize(cfg.last_window_size[0], cfg.last_window_size[1])
        if cfg.last_window_pos:
            self.move(cfg.last_window_pos[0], cfg.last_window_pos[1])

        central = QWidget()
        central.setObjectName("centralRoot")
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------- Sidebar ----------
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(0, 0, 0, 12)
        sb_layout.setSpacing(2)

        header = QFrame()
        header.setObjectName("sidebarHeader")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("LiveStream Pro")
        brand.setObjectName("brandTitle")
        sub = QLabel("MULTI-PLATFORM BROADCAST")
        sub.setObjectName("brandSubtitle")
        hl.addWidget(brand)
        hl.addWidget(sub)
        sb_layout.addWidget(header)

        # Nav buttons
        self._nav_buttons: dict[str, QPushButton] = {}
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        for key, label in _NAV_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._activate(k))
            sb_layout.addWidget(btn)
            self._nav_buttons[key] = btn
            self._button_group.addButton(btn)
        sb_layout.addStretch(1)

        version = QLabel(f"v{ctx.app_version}")
        version.setStyleSheet("color: #6e7090; padding: 6px 18px; font-size: 10.5px;")
        sb_layout.addWidget(version)

        root.addWidget(sidebar)

        # ---------- Content ----------
        content = QFrame()
        content.setObjectName("contentArea")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)

        self._stack = QStackedWidget()
        content_layout.addWidget(self._stack)

        self._dashboard = DashboardView(ctx)
        self._live = LiveManagerView(ctx)
        self._playlist = PlaylistView(ctx)
        self._scheduler = SchedulerView(ctx)
        self._analytics = AnalyticsView(ctx)
        self._logs = LogsView()
        self._settings = SettingsView(ctx)

        self._views = {
            "dashboard": self._dashboard,
            "live": self._live,
            "playlist": self._playlist,
            "scheduler": self._scheduler,
            "analytics": self._analytics,
            "logs": self._logs,
            "settings": self._settings,
        }
        for key, _ in _NAV_ITEMS:
            self._stack.addWidget(self._views[key])

        root.addWidget(content, 1)

        # ---------- Status bar ----------
        self.statusBar().showMessage("Ready.")

        # ---------- Tray ----------
        self._tray = self._build_tray()
        if self._tray is not None:
            self._tray.show()
        self._tray_subscription = ctx.notifications.subscribe(self._on_notification)

        # ---------- Shortcuts ----------
        self._install_hotkeys()

        self._activate("dashboard")
        QTimer.singleShot(2500, self._maybe_check_updates)

    # ---------- nav ----------
    def _activate(self, key: str) -> None:
        if key not in self._views:
            return
        widget = self._views[key]
        self._stack.setCurrentWidget(widget)
        for k, btn in self._nav_buttons.items():
            btn.setChecked(k == key)

    # ---------- tray ----------
    def _build_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        icon = QIcon()
        pix = QPixmap(32, 32)
        pix.fill(Qt.GlobalColor.transparent)
        icon.addPixmap(pix)
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip(f"{self._ctx.app_name} v{self._ctx.app_version}")

        menu = QMenu(self)
        show = QAction("Show window", self)
        show.triggered.connect(self._restore)
        menu.addAction(show)
        start_all = QAction("Start enabled streams", self)
        start_all.triggered.connect(self._start_enabled)
        menu.addAction(start_all)
        stop_all = QAction("Stop all streams", self)
        stop_all.triggered.connect(self._ctx.stream_manager.stop_all)
        menu.addAction(stop_all)
        menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._real_quit)
        menu.addAction(quit_action)
        tray.setContextMenu(menu)

        tray.activated.connect(self._on_tray_activated)
        return tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self._restore()

    def _restore(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _real_quit(self) -> None:
        # bypass minimize-to-tray
        self._force_quit = True
        self.close()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().quit()

    def _on_notification(self, n: Notification) -> None:
        message = (f"{n.title} — {n.message}" if n.message else n.title)
        self.statusBar().showMessage(message, 8000)
        if self._tray is not None and self._tray.isVisible():
            icon = {
                "info": QSystemTrayIcon.MessageIcon.Information,
                "success": QSystemTrayIcon.MessageIcon.Information,
                "warning": QSystemTrayIcon.MessageIcon.Warning,
                "error": QSystemTrayIcon.MessageIcon.Critical,
            }.get(n.level, QSystemTrayIcon.MessageIcon.Information)
            try:
                self._tray.showMessage(n.title, n.message, icon, 4000)
            except Exception:  # noqa: BLE001
                pass

    # ---------- hotkeys ----------
    def _install_hotkeys(self) -> None:
        if not self._ctx.config_manager.config.enable_hotkeys:
            return
        hk = self._ctx.config_manager.config.hotkeys

        def shortcut(seq: str, handler) -> None:
            if not seq:
                return
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(handler)

        shortcut(hk.get("new_stream", ""), lambda: (self._activate("live"), self._live._on_new()))
        shortcut(hk.get("stop_all", ""), self._ctx.stream_manager.stop_all)
        shortcut(hk.get("start_all", ""), self._start_enabled)
        shortcut(hk.get("open_logs", ""), lambda: self._activate("logs"))
        shortcut(hk.get("refresh", ""), self._dashboard._tick)  # noqa: SLF001

    # ---------- helpers ----------
    def _start_enabled(self) -> None:
        sm = self._ctx.stream_manager
        for s in sm.list_streams():
            if s.enabled:
                sm.start(s.id)

    def _maybe_check_updates(self) -> None:
        cfg = self._ctx.config_manager.config
        if not cfg.auto_check_updates:
            return
        info = self._ctx.updater.check(self._ctx.app_version)
        if info.available:
            self._ctx.notifications.info(
                f"Update available: v{info.latest}",
                f"You're on v{info.current}. See: {info.url}",
            )

    # ---------- lifecycle ----------
    def closeEvent(self, event: QCloseEvent) -> None:
        cfg = self._ctx.config_manager.config
        self._ctx.config_manager.update(
            last_window_size=[self.width(), self.height()],
            last_window_pos=[self.x(), self.y()],
        )
        if getattr(self, "_force_quit", False) or not cfg.minimize_to_tray or self._tray is None:
            event.accept()
            return
        # Hide to tray instead
        event.ignore()
        self.hide()
        self._tray.showMessage(
            self._ctx.app_name, "Still running in the tray — right-click to quit.",
            QSystemTrayIcon.MessageIcon.Information, 2500,
        )
