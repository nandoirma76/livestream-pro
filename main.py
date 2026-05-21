"""LiveStream Pro - entrypoint.

Bootstraps the QApplication, wires together the core services (database,
config, logging, stream manager, scheduler, watchdog) and shows the main
window.
"""
from __future__ import annotations

import signal
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from modules.applog.logger import get_logger, install_excepthook, setup_logging
from modules.core.app_context import AppContext
from modules.ui.main_window import MainWindow

APP_NAME = "LiveStream Pro"
APP_VERSION = "1.0.0"
ORG_NAME = "LiveStreamPro"


def _project_root() -> Path:
    return Path(__file__).resolve().parent


def _ensure_dirs(root: Path) -> None:
    for sub in ("logs", "database", "config", "streams", "temp", "ffmpeg", "assets"):
        (root / sub).mkdir(parents=True, exist_ok=True)


def main() -> int:
    root = _project_root()
    _ensure_dirs(root)

    setup_logging(root / "logs")
    log = get_logger("main")
    install_excepthook(log)

    log.info("Starting %s v%s", APP_NAME, APP_VERSION)

    # High-DPI support
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORG_NAME)
    app.setQuitOnLastWindowClosed(False)  # tray keeps app alive

    icon_path = root / "assets" / "icons" / "app.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Modern font
    app.setFont(QFont("Segoe UI", 10))

    # Load global stylesheet
    qss_path = root / "modules" / "ui" / "styles.qss"
    if qss_path.exists():
        try:
            app.setStyleSheet(qss_path.read_text(encoding="utf-8"))
        except OSError as exc:
            log.warning("Failed to load stylesheet: %s", exc)

    try:
        ctx = AppContext.create(root=root, app_name=APP_NAME, app_version=APP_VERSION)
    except Exception as exc:  # noqa: BLE001
        log.critical("Failed to initialize application context: %s", exc)
        log.critical(traceback.format_exc())
        QMessageBox.critical(
            None,
            f"{APP_NAME} - Startup error",
            f"Failed to start the application:\n\n{exc}\n\nSee logs/ for details.",
        )
        return 2

    window = MainWindow(ctx=ctx)
    window.show()

    # Graceful Ctrl-C in terminal mode
    signal.signal(signal.SIGINT, lambda *_: app.quit())

    log.info("UI ready.")
    rc = app.exec()

    log.info("Shutting down ...")
    try:
        ctx.shutdown()
    except Exception:  # noqa: BLE001
        log.exception("Error during shutdown")
    log.info("Bye.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
