"""Run a post (called by the background "publish" job) and record the result."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from backend.logging import get_logger
from backend.publish.net import PlatformError
from backend.publish.types import PostRequest, PostResult

log = get_logger("publish")
MAX_BYTES = {"instagram": 1024 ** 3, "facebook": 4 * 1024 ** 3, "tiktok": 4 * 1024 ** 3,
             "youtube": 256 * 1024 ** 3, "youtube_shorts": 256 * 1024 ** 3}


def run_post(req: PostRequest) -> PostResult:
    if not os.path.isfile(req.file_path):
        raise PlatformError(f"File not found: {req.file_path}")
    size = os.path.getsize(req.file_path)
    if size > MAX_BYTES.get(req.destination, 4 * 1024 ** 3):
        raise PlatformError("This file is larger than the platform accepts.")
    if req.destination in ("youtube", "youtube_shorts"):
        from backend.publish import youtube
        return youtube.post(req)
    if req.destination == "tiktok":
        from backend.publish import tiktok
        return tiktok.post(req)
    if req.destination == "instagram":
        from backend.publish import meta
        return meta.post_instagram(req)
    if req.destination == "facebook":
        from backend.publish import meta
        vertical = _is_vertical(req.file_path)
        return meta.post_facebook(req, vertical=vertical)
    raise PlatformError(f"Unknown destination {req.destination}")


def _is_vertical(path: str) -> bool:
    import json
    import shutil
    import subprocess
    exe = shutil.which("ffprobe")
    if not exe:
        return True
    out = subprocess.run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "json", path],
                         capture_output=True, text=True, timeout=60).stdout
    try:
        s = json.loads(out)["streams"][0]
        return int(s["height"]) >= int(s["width"])
    except (ValueError, KeyError, IndexError):
        return True


def record(ctx, req: PostRequest, result: PostResult | None, *, error: str = "",
           job_id: str = "") -> str:
    hid = uuid.uuid4().hex
    ctx.repo.execute(
        """INSERT INTO publish_history (id, destination, file_path, account, visibility, status,
           url, remote_id, message, job_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?);""",
        (hid, req.destination, req.file_path, req.account_id, req.visibility,
         result.status if result else "failed", result.url if result else "",
         result.remote_id if result else "", result.message if result else error, job_id,
         datetime.now(timezone.utc).isoformat()))
    return hid


def history(ctx, limit: int = 50) -> list[dict]:
    rows = ctx.repo.query_all(
        "SELECT * FROM publish_history ORDER BY created_at DESC LIMIT ?;", (limit,))
    return [dict(r) for r in rows]
