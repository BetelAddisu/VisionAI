"""Connected accounts (sign-in tokens), stored only on this computer.

``<data_dir>/connections.json`` holds, per platform, the tokens the platform
gave after the user clicked "Connect", plus the accounts/pages found. Like
secrets.json it lives in the data folder, which is never committed or uploaded.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from backend.config.settings import Settings, get_settings

PLATFORMS = ("youtube", "meta", "tiktok")
_lock = threading.Lock()


def _path(settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.resolve(settings.app.data_dir) / "connections.json"


def load_all(settings: Settings | None = None) -> dict:
    p = _path(settings)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get(platform: str, settings: Settings | None = None) -> dict:
    return load_all(settings).get(platform) or {}


def save(platform: str, data: dict | None, settings: Settings | None = None) -> None:
    with _lock:
        p = _path(settings)
        p.parent.mkdir(parents=True, exist_ok=True)
        allc = load_all(settings)
        if data:
            allc[platform] = {**data, "updated_at": time.time()}
        else:
            allc.pop(platform, None)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(allc, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(p)


def update(platform: str, settings: Settings | None = None, **fields) -> dict:
    data = {**get(platform, settings), **fields}
    save(platform, data, settings)
    return data


def public_status(settings: Settings | None = None) -> dict:
    """What the UI may see: connected or not, account names — never tokens."""
    out = {}
    for platform in PLATFORMS:
        c = get(platform, settings)
        out[platform] = {"connected": bool(c.get("access_token") or c.get("pages")),
                         "accounts": c.get("accounts", []), "name": c.get("name", ""),
                         "updated_at": c.get("updated_at")}
    return out
