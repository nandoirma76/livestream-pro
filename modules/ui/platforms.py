"""Common streaming platforms and their RTMP ingest endpoints."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Platform:
    name: str
    rtmp_url: str
    placeholder: str = "stream-key"
    notes: str = ""


PLATFORMS: tuple[Platform, ...] = (
    Platform(
        name="YouTube",
        rtmp_url="rtmp://a.rtmp.youtube.com/live2",
        placeholder="xxxx-xxxx-xxxx-xxxx-xxxx",
        notes="Studio → Create → Go Live → Stream → Stream key.",
    ),
    Platform(
        name="TikTok",
        rtmp_url="rtmps://push-rtmp-live.tiktokcdn.com/live",
        placeholder="stream-token",
        notes="Use TikTok Live Studio to retrieve URL + key.",
    ),
    Platform(
        name="Facebook",
        rtmp_url="rtmps://live-api-s.facebook.com:443/rtmp",
        placeholder="FB-xxxxxxxxxx-0-xxxxxxxxxxxxxxxx",
        notes="Creator Studio → Live → Connect → Use a stream key.",
    ),
    Platform(
        name="Twitch",
        rtmp_url="rtmp://live.twitch.tv/app",
        placeholder="live_123456789_xxxxxxxxxxxxxxxxxxxxxx",
        notes="Dashboard → Settings → Stream → Primary Stream Key.",
    ),
    Platform(
        name="Kick",
        rtmp_url="rtmps://global-live.mux.com:443/app",
        placeholder="sk_live_xxxxxxxxxxxx",
        notes="Settings → Stream Key.",
    ),
    Platform(
        name="Custom",
        rtmp_url="",
        placeholder="stream-key",
        notes="Any RTMP/RTMPS endpoint; use Custom for your own server.",
    ),
)


def find_platform(name: str) -> Platform:
    for p in PLATFORMS:
        if p.name.lower() == name.lower():
            return p
    return PLATFORMS[-1]


def names() -> list[str]:
    return [p.name for p in PLATFORMS]
