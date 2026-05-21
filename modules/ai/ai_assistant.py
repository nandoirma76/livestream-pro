"""Deterministic title/hashtag/description generators for streams.

These are template-based and run fully offline. They give the user *something
useful* by default; an LLM-backed version can subclass and override.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from datetime import datetime


_TITLE_TEMPLATES = (
    "🔴 LIVE: {topic} | Streaming Now",
    "{topic} 24/7 LIVE ✨ Join the chat",
    "{topic} - Marathon Stream | Day {day}",
    "{topic} | Non-stop Live ({platform})",
    "Live Now ▶ {topic} ({weekday})",
    "{topic} - HD Live Stream",
)


_HASHTAGS = {
    "youtube": ["#youtube", "#youtubelive", "#live", "#streaming", "#livestream"],
    "tiktok": ["#tiktok", "#tiktoklive", "#fyp", "#live", "#viral"],
    "facebook": ["#facebook", "#fblive", "#live", "#streaming"],
    "twitch": ["#twitch", "#twitchstreamer", "#live"],
    "kick": ["#kick", "#kicklive", "#live"],
    "general": ["#live", "#stream", "#247live", "#chill", "#nonstop"],
}


@dataclass
class GeneratedContent:
    title: str
    description: str
    hashtags: list[str]


class AIAssistant:
    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)

    def generate(
        self,
        *,
        topic: str = "Live Stream",
        platform: str = "YouTube",
        extra_tags: list[str] | None = None,
        days_running: int = 1,
    ) -> GeneratedContent:
        topic = topic.strip() or "Live Stream"
        platform_key = _slug(platform)
        template = self._rng.choice(_TITLE_TEMPLATES)
        title = template.format(
            topic=topic,
            platform=platform.title(),
            day=max(1, days_running),
            weekday=datetime.now().strftime("%A"),
        )

        tags = list(_HASHTAGS.get(platform_key, _HASHTAGS["general"]))
        tags.extend(_HASHTAGS["general"])
        for t in (extra_tags or []):
            tag = t if t.startswith("#") else "#" + t
            if tag not in tags:
                tags.append(tag)
        # de-dup while preserving order
        seen: set[str] = set()
        unique: list[str] = []
        for t in tags:
            key = t.lower()
            if key not in seen:
                seen.add(key)
                unique.append(t)

        description = self._description(topic, platform, unique)
        return GeneratedContent(title=title, description=description, hashtags=unique)

    def _description(self, topic: str, platform: str, hashtags: list[str]) -> str:
        lines = [
            f"🎬 {topic}",
            "",
            f"Streaming live on {platform.title()} via LiveStream Pro.",
            "Tune in, drop a comment, and enjoy the show.",
            "",
            "▶ Multi-platform automated live streaming",
            "▶ 24/7 nonstop",
            "▶ Powered by LiveStream Pro",
            "",
            " ".join(hashtags[:15]),
        ]
        return "\n".join(lines)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())
