"""Poll GitHub releases to detect a newer LiveStream Pro version."""
from __future__ import annotations

import re
from dataclasses import dataclass

import requests

from modules.applog.logger import get_logger

log = get_logger("updater")


GITHUB_API = "https://api.github.com/repos/{owner}/{repo}/releases/latest"


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: str
    available: bool
    url: str
    notes: str


class UpdateChecker:
    def __init__(self, *, owner: str = "nandoirma76", repo: str = "livestream-pro") -> None:
        self._owner = owner
        self._repo = repo

    def check(self, current_version: str, timeout: float = 5.0) -> UpdateInfo:
        url = GITHUB_API.format(owner=self._owner, repo=self._repo)
        try:
            resp = requests.get(url, timeout=timeout, headers={"Accept": "application/vnd.github+json"})
            if resp.status_code != 200:
                log.warning("Update check HTTP %s", resp.status_code)
                return UpdateInfo(current_version, current_version, False, "", "")
            data = resp.json()
        except requests.RequestException as exc:
            log.info("Update check skipped: %s", exc)
            return UpdateInfo(current_version, current_version, False, "", "")

        latest_tag = (data.get("tag_name") or "").lstrip("v")
        notes = data.get("body") or ""
        html_url = data.get("html_url") or ""
        if not latest_tag:
            return UpdateInfo(current_version, current_version, False, "", "")

        available = _is_newer(current_version, latest_tag)
        log.info("Update check: current=%s latest=%s available=%s", current_version, latest_tag, available)
        return UpdateInfo(current_version, latest_tag, available, html_url, notes)


_VERSION_RE = re.compile(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def _is_newer(current: str, latest: str) -> bool:
    cur = _parse(current)
    lat = _parse(latest)
    return lat > cur


def _parse(text: str) -> tuple[int, int, int]:
    m = _VERSION_RE.match(text.strip())
    if not m:
        return (0, 0, 0)
    return (int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0))
