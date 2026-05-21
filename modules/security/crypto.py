"""Fernet-based credential store for stream keys.

The secret key lives in ``config/secret.key`` (auto-generated, file mode 0600
on POSIX). All credentials are stored encrypted as a JSON blob in
``config/credentials.enc``.

This is not bank-grade security — it stops casual filesystem snooping and
keeps secrets out of plaintext config/exports. For production deployments,
move the key into a real secret manager and replace this module.
"""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from threading import RLock
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from modules.applog.logger import get_logger

log = get_logger("security.crypto")


def generate_or_load_key(key_path: Path) -> bytes:
    """Read the Fernet key from ``key_path`` or generate + persist a new one."""
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        return key_path.read_bytes().strip()

    key = Fernet.generate_key()
    key_path.write_bytes(key)
    try:
        # POSIX: tighten permissions
        os.chmod(key_path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        # Windows or restricted FS — best effort
        pass
    log.info("Generated new credential key at %s", key_path)
    return key


class CredentialStore:
    """Encrypted key/value store keyed by stream id."""

    def __init__(self, encrypted_path: Path, key_path: Path) -> None:
        self._path = encrypted_path
        self._fernet = Fernet(generate_or_load_key(key_path))
        self._lock = RLock()
        self._cache: dict[str, dict[str, Any]] = self._load()

    # ---------- public API ----------
    def set(self, stream_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._cache[stream_id] = dict(payload)
            self._persist()

    def get(self, stream_id: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._cache.get(stream_id, {}))

    def delete(self, stream_id: str) -> None:
        with self._lock:
            self._cache.pop(stream_id, None)
            self._persist()

    def all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._cache.items()}

    def encrypt_string(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt_string(self, token: str) -> str:
        return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")

    @staticmethod
    def mask(value: str, visible: int = 4) -> str:
        """Mask a secret, keeping the last ``visible`` chars."""
        if not value:
            return ""
        if len(value) <= visible:
            return "*" * len(value)
        return ("*" * (len(value) - visible)) + value[-visible:]

    # ---------- internals ----------
    def _load(self) -> dict[str, dict[str, Any]]:
        if not self._path.exists():
            return {}
        try:
            raw = self._path.read_bytes()
            if not raw:
                return {}
            plain = self._fernet.decrypt(raw)
            data = json.loads(plain.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("credentials.enc: expected dict")
            return data
        except (InvalidToken, ValueError, json.JSONDecodeError) as exc:
            log.error("Failed to decrypt credentials store: %s", exc)
            # Don't lose user data: rename corrupted file
            backup = self._path.with_suffix(".enc.corrupt")
            try:
                self._path.rename(backup)
                log.warning("Moved corrupt credentials to %s", backup)
            except OSError:
                pass
            return {}

    def _persist(self) -> None:
        plain = json.dumps(self._cache, separators=(",", ":")).encode("utf-8")
        token = self._fernet.encrypt(plain)
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.write_bytes(token)
        tmp.replace(self._path)
        try:
            os.chmod(self._path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
