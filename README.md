# LiveStream Pro

> Professional desktop application for automated multi-platform live streaming.
> Built with **Python 3.12 + PySide6 + FFmpeg**.

Run unlimited simultaneous live streams from a single machine — one video per
channel, 24/7 nonstop, with auto-recovery, hardware-accelerated encoding,
playlists, schedules, and a modern dark/glassmorphism UI.

![App](assets/screenshots/dashboard.png)

## Highlights

- **Multi-stream engine** — every channel runs its own FFmpeg process with its
  own playlist, encoder preset, and RTMP target.
- **Cross-platform streaming** — YouTube Live, TikTok Live, Facebook Live,
  Twitch, Kick, or any custom RTMP/RTMPS endpoint.
- **Hardware acceleration** — auto-detect NVIDIA NVENC, AMD AMF, Intel
  QuickSync, with a clean software (libx264) fallback.
- **Auto-recovery & 24/7 watchdog** — restart on FFmpeg crash, reconnect on
  network drop, memory/cache cleanup, anti-freeze monitor.
- **Playlist + scheduler** — seamless looping, shuffle, drag-drop reorder,
  daily/weekly recurrence, countdown timers.
- **Live monitoring** — FPS, bitrate, CPU/RAM, network, dropped frames,
  realtime FFmpeg log viewer, performance graphs.
- **Encrypted config** — stream keys stored encrypted on disk with a
  per-installation Fernet key.
- **Modern UI** — dark mode + glassmorphism, sidebar nav, smooth transitions,
  system tray, global hotkeys.

## Quick start (Windows)

```bat
setup.bat
run.bat
```

`setup.bat` checks for Python 3.12+, creates a `.venv`, installs requirements,
and creates the runtime folders. `run.bat` activates the venv and launches the
app. The in-app **FFmpeg Installer** (Settings → FFmpeg) downloads a portable
build into `ffmpeg/bin/` on first run if FFmpeg is missing.

## Quick start (Linux / macOS)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

System FFmpeg (4.0+) is fine on Linux/macOS — install via:

- **Ubuntu/Debian**: `sudo apt install ffmpeg`
- **Arch**: `sudo pacman -S ffmpeg`
- **macOS**: `brew install ffmpeg`

## How it works

1. **Create channels** in *Live Manager*. Each channel is a `(name, video
   source, RTMP url, stream key, encoder preset, audio settings)` tuple.
2. **Pick a video** (file, playlist, or scheduled queue). MP4/MKV/MOV/AVI/FLV/WEBM
   are supported.
3. **Hit Start** — the engine launches a dedicated FFmpeg process that loops
   the video seamlessly and pushes encoded video to the RTMP endpoint.
4. **Watchdog** monitors every process; if it crashes, the network drops, or
   memory leaks, the stream restarts automatically.
5. **Scheduler** can flip channels on/off on a daily/weekly cadence.

## Architecture

```
livestream-pro/
├── main.py                  # entrypoint, app + QApplication bootstrap
├── requirements.txt
├── setup.bat / run.bat      # Windows helpers
├── ffmpeg/                  # portable FFmpeg lives here after install
├── assets/                  # icons, fonts
├── logs/                    # rotating logs
├── database/                # SQLite (streams, playlists, schedules, history)
├── config/                  # app + encrypted credentials
├── streams/                 # per-stream working dirs
├── temp/                    # transient files
└── modules/
    ├── ui/                  # PySide6 views + widgets + QSS
    ├── core/                # stream orchestrator
    ├── ffmpeg_manager/      # installer, GPU detect, encoder, process
    ├── playlist/            # playlist manager
    ├── scheduler/           # cron-like scheduler
    ├── recovery/            # watchdog, auto-restart, memory cleanup
    ├── analytics/           # metrics aggregation
    ├── database/            # SQLite layer
    ├── security/            # Fernet crypto for keys
    ├── notifications/       # tray + toast notifications
    ├── updater/             # GitHub-releases update checker
    ├── ai/                  # title/hashtag/description helpers
    └── applog/              # rotating + realtime log dispatcher
```

## Encoder presets

| Preset  | Resolution | Bitrate    | Audio   | Use case                       |
|---------|------------|------------|---------|--------------------------------|
| Low     | 854x480    | 1500 kbps  | 96 kbps | Low bandwidth / mobile         |
| Medium  | 1280x720   | 3500 kbps  | 128 kbps| YouTube/Twitch 720p30          |
| High    | 1920x1080  | 6000 kbps  | 160 kbps| YouTube/Twitch 1080p30         |
| Ultra   | 1920x1080  | 9000 kbps  | 192 kbps| YouTube 1080p60                |

The encoder swaps automatically between `libx264`, `h264_nvenc`,
`h264_amf`, and `h264_qsv` based on detected hardware.

## Hotkeys (default)

| Key            | Action                |
|----------------|-----------------------|
| Ctrl+N         | New stream            |
| Ctrl+R         | Restart selected      |
| Ctrl+S         | Stop selected         |
| Ctrl+Shift+S   | Stop all              |
| Ctrl+Shift+R   | Start all enabled     |
| Ctrl+L         | Open log viewer       |
| F5             | Refresh dashboard     |

## Configuration

- **App config** — `config/app.json` (plain JSON, editable).
- **Stream keys** — `config/credentials.enc` (Fernet-encrypted using
  `config/secret.key` which is auto-generated on first run; back this up if you
  want to restore credentials to a new machine).
- **Database** — `database/livestream.db` (SQLite, WAL mode).

Export/import buttons in *Settings* package everything (minus the secret key)
into a portable `.lspbundle` zip.

## License

MIT
