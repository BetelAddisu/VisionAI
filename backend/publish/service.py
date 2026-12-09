"""Run a post (called by the background "publish" job) and record the result."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from backend.logging import get_logger
from backend.publish.net import PlatformError
from backend.publish.types import PostRequest, PostResult

log = get_logger("publish")
MAX_BYTES = {"instagram": 300 * 1024 ** 2, "facebook": 4 * 1024 ** 3, "tiktok": 4 * 1024 ** 3,
             "youtube": 256 * 1024 ** 3, "youtube_shorts": 256 * 1024 ** 3}


def run_post(req: PostRequest) -> PostResult:
    if not os.path.isfile(req.file_path):
        raise PlatformError(f"File not found: {req.file_path}")
    size = os.path.getsize(req.file_path)
    if size > MAX_BYTES.get(req.destination, 4 * 1024 ** 3):
        raise PlatformError(f"This file is larger than {req.destination} accepts "
                            f"({MAX_BYTES.get(req.destination, 0) // 1024 ** 2} MB).")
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
        # Facebook Reels: vertical and short (Meta's docs give 3-90 s); others as Page videos.
        w, h, dur = _probe(req.file_path)
        reel = h >= w and 3 <= dur <= 90
        return meta.post_facebook(req, vertical=reel)
    raise PlatformError(f"Unknown destination {req.destination}")


def _probe(path: str) -> tuple[int, int, float]:
    """(width, height, duration) of a video; (1, 1, 30) if unknown."""
    import json
    import shutil
    import subprocess
    exe = shutil.which("ffprobe")
    if not exe:
        return 1, 1, 30.0
    out = subprocess.run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", path],
                         capture_output=True, text=True, timeout=60).stdout
    try:
        d = json.loads(out)
        s = d["streams"][0]
        return int(s["width"]), int(s["height"]), float(d["format"]["duration"])
    except (ValueError, KeyError, IndexError, TypeError):
        return 1, 1, 30.0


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
