"""API keys for free cloud AI services, stored only on this computer.

Keys are read from environment variables first (``GEMINI_API_KEY``,
``GROQ_API_KEY``), then from ``<data_dir>/secrets.json``, which the Settings
page writes. The file lives in the data folder, which is never committed.
The API never returns a key, only whether one is set.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from backend.config.settings import Settings, get_settings

KNOWN_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    # Developer-app credentials for posting (each user creates their own free app).
    "youtube_client_id": "YOUTUBE_CLIENT_ID",
    "youtube_client_secret": "YOUTUBE_CLIENT_SECRET",
    "meta_app_id": "META_APP_ID",
    "meta_app_secret": "META_APP_SECRET",
    "meta_config_id": "META_CONFIG_ID",   # optional: Facebook Login for Business configuration
    "tiktok_client_key": "TIKTOK_CLIENT_KEY",
    "tiktok_client_secret": "TIKTOK_CLIENT_SECRET",
}
_lock = threading.Lock()


def _secrets_path(settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.resolve(settings.app.data_dir) / "secrets.json"


def _read_file(settings: Settings | None = None) -> dict[str, str]:
    path = _secrets_path(settings)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, str)}
    except (OSError, ValueError):
        return {}


def get_secret(name: str, settings: Settings | None = None) -> str:
    env_name = KNOWN_KEYS.get(name, name.upper())
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    return _read_file(settings).get(name, "").strip()


def set_secret(name: str, value: str, settings: Settings | None = None) -> None:
    if name not in KNOWN_KEYS:
        raise KeyError(f"Unknown key: {name}")
    with _lock:
        path = _secrets_path(settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _read_file(settings)
        if value.strip():
            data[name] = value.strip()
        else:
            data.pop(name, None)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(path)


def secret_status(settings: Settings | None = None) -> dict[str, dict[str, object]]:
    file_data = _read_file(settings)
    status = {}
    for name, env_name in KNOWN_KEYS.items():
        from_env = bool(os.environ.get(env_name, "").strip())
        status[name] = {
            "set": from_env or bool(file_data.get(name)),
            "source": "environment" if from_env else ("settings" if file_data.get(name) else None),
        }
    return status
