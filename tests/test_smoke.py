"""Smoke tests — make sure all modules import and the main objects construct."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest


@pytest.fixture()
def tmp_root(tmp_path: Path) -> Path:
    root = tmp_path / "lsp"
    root.mkdir()
    for sub in ("logs", "database", "config", "streams", "temp", "ffmpeg", "assets"):
        (root / sub).mkdir()
    return root


def _add_project_root() -> Path:
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    return project_root


def test_modules_import() -> None:
    _add_project_root()
    import modules.analytics.analytics  # noqa: F401
    import modules.applog.logger  # noqa: F401
    import modules.core.config  # noqa: F401
    import modules.core.stream_manager  # noqa: F401
    import modules.database.db  # noqa: F401
    import modules.ffmpeg_manager.encoder  # noqa: F401
    import modules.ffmpeg_manager.gpu_detector  # noqa: F401
    import modules.ffmpeg_manager.installer  # noqa: F401
    import modules.ffmpeg_manager.stream_process  # noqa: F401
    import modules.notifications.notify  # noqa: F401
    import modules.playlist.playlist_manager  # noqa: F401
    import modules.recovery.watchdog  # noqa: F401
    import modules.scheduler.scheduler  # noqa: F401
    import modules.security.crypto  # noqa: F401
    import modules.ai.ai_assistant  # noqa: F401
    import modules.updater.updater  # noqa: F401


def test_database_roundtrip(tmp_root: Path) -> None:
    _add_project_root()
    from modules.database.db import Database
    from modules.database.models import Stream

    db = Database(tmp_root / "database" / "test.db")
    s = Stream(name="Test", rtmp_url="rtmp://x", video_source="/tmp/v.mp4")
    db.upsert_stream(s)
    assert any(x.id == s.id for x in db.list_streams())
    fetched = db.get_stream(s.id)
    assert fetched is not None
    assert fetched.name == "Test"
    db.close()


def test_credential_store(tmp_root: Path) -> None:
    _add_project_root()
    from modules.security.crypto import CredentialStore

    cs = CredentialStore(
        encrypted_path=tmp_root / "config" / "credentials.enc",
        key_path=tmp_root / "config" / "secret.key",
    )
    cs.set("s1", {"stream_key": "abcd1234"})
    assert cs.get("s1") == {"stream_key": "abcd1234"}
    # Round-trip via a fresh instance using the same key file
    cs2 = CredentialStore(
        encrypted_path=tmp_root / "config" / "credentials.enc",
        key_path=tmp_root / "config" / "secret.key",
    )
    assert cs2.get("s1") == {"stream_key": "abcd1234"}


def test_encoder_command_build() -> None:
    _add_project_root()
    from modules.ffmpeg_manager.encoder import build_stream_command, ENCODER_PRESETS

    assert "medium" in ENCODER_PRESETS
    argv = build_stream_command(
        ffmpeg_path=Path("/usr/bin/ffmpeg"),
        input_path="/tmp/x.mp4",
        rtmp_url="rtmp://test.local/live",
        stream_key="abc",
        encoder="libx264",
        width=1280, height=720, fps=30,
        bitrate_kbps=3500, audio_bitrate_kbps=128,
    )
    assert argv[0] == "/usr/bin/ffmpeg"
    assert "-c:v" in argv
    assert "libx264" in argv
    assert "rtmp://test.local/live/abc" in argv


def test_app_context_lifecycle(tmp_root: Path) -> None:
    _add_project_root()
    from modules.applog.logger import setup_logging
    from modules.core.app_context import AppContext

    setup_logging(tmp_root / "logs")
    ctx = AppContext.create(root=tmp_root, app_name="LSP", app_version="1.0.0")
    try:
        assert ctx.stream_manager is not None
        assert ctx.scheduler is not None
        assert ctx.watchdog is not None
        # Create + save a stream
        from modules.database.models import Stream
        s = Stream(name="Demo", rtmp_url="rtmp://x", video_source="/tmp/x.mp4")
        ctx.stream_manager.save(s, stream_key="key-1")
        assert ctx.stream_manager.stream_key(s.id) == "key-1"
    finally:
        ctx.shutdown()
        # Clean up any lingering test artifacts
        shutil.rmtree(tmp_root, ignore_errors=True)


def test_playlist_manager(tmp_root: Path) -> None:
    _add_project_root()
    from modules.database.db import Database
    from modules.playlist.playlist_manager import PlaylistManager

    db = Database(tmp_root / "database" / "test.db")
    pm = PlaylistManager(db, tmp_root)
    pl = pm.create("Test playlist")
    pm.set_items(pl.id, ["/tmp/a.mp4", "/tmp/b.mp4", "/tmp/c.mp4"])
    items = pm.items(pl.id)
    assert [it.file_path for it in items] == ["/tmp/a.mp4", "/tmp/b.mp4", "/tmp/c.mp4"]
    concat = pm.materialize_concat_file(pl.id)
    assert concat.exists()
    body = concat.read_text(encoding="utf-8")
    assert "a.mp4" in body and "b.mp4" in body
    db.close()


def test_ai_assistant_offline() -> None:
    _add_project_root()
    from modules.ai.ai_assistant import AIAssistant

    ai = AIAssistant(seed=42)
    out = ai.generate(topic="Music 24/7", platform="YouTube")
    assert out.title
    assert "#" in out.hashtags[0]
    assert "Music 24/7" in out.description


def test_scheduler_next_run() -> None:
    _add_project_root()
    from datetime import datetime
    from modules.database.models import Schedule
    from modules.scheduler.scheduler import _compute_next_run  # noqa: PLC2701

    s = Schedule(stream_id="x", repeat="daily", start_at="08:00", enabled=True)
    ts = _compute_next_run(s, now=datetime(2024, 1, 1, 12, 0, 0))
    expected = datetime(2024, 1, 2, 8, 0, 0).timestamp()
    assert abs(ts - expected) < 2
