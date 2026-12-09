"""YouTube upload (long videos and Shorts) with the Data API's resumable upload.

Uploads from a Google project that hasn't passed Google's free API audit are
locked to *private* by YouTube until the audit passes; VisionAI says so plainly.
"""
from __future__ import annotations

import os
import re

from backend.logging import get_logger
from backend.publish.net import PlatformError, request
from backend.publish.oauth import access_token
from backend.publish.types import PostRequest, PostResult

log = get_logger("publish.youtube")
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
CHUNK = 8 * 1024 * 1024  # multiple of 256 KiB as required
LOCK_NOTE = ("Note: while your Google project hasn't passed Google's free API audit, YouTube locks "
             "uploads from it to Private — you can watch and share it privately, and after the "
             "audit new uploads can be public.")


def clean_text(text: str, limit: int) -> str:
    """YouTube rejects < and > in titles/descriptions."""
    return re.sub(r"[<>]", "", text or "").strip()[:limit]


def clean_tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for t in tags:
        t = clean_text(t.lstrip("#"), 100).replace(",", " ")
        if not t:
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + cost > 480:               # YouTube's limit is ~500 characters in total
            break
        out.append(t)
        total += cost
    return out


def _put_chunk(session: str, path: str, offset: int, length: int, size: int):
    with open(path, "rb") as f:
        f.seek(offset)
        piece = f.read(length)
    return request("PUT", session, data=piece, timeout=900, retries=0, headers={
        "Authorization": f"Bearer {access_token('youtube')}", "Content-Type": "video/mp4",
        "Content-Length": str(len(piece)),
        "Content-Range": f"bytes {offset}-{offset + len(piece) - 1}/{size}"})


def _server_offset(session: str, size: int) -> int:
    """Ask YouTube how many bytes it has (to resume after an error)."""
    resp = request("PUT", session, data=b"", retries=2, headers={
        "Authorization": f"Bearer {access_token('youtube')}", "Content-Length": "0",
        "Content-Range": f"bytes */{size}"})
    rng = resp.header("Range")        # e.g. "bytes=0-8388607"
    return int(rng.split("-")[-1]) + 1 if rng else 0


def post(req: PostRequest) -> PostResult:
    title = clean_text(req.title or os.path.splitext(os.path.basename(req.file_path))[0], 100)
    description = clean_text(req.caption, 4900)
    if req.destination == "youtube_shorts" and "#shorts" not in (title + description).lower():
        description = (description + "\n\n#Shorts").strip()
    body = {"snippet": {"title": title or "Video", "description": description,
                        "tags": clean_tags(req.tags), "categoryId": "22"},
            "status": {"privacyStatus": req.visibility, "selfDeclaredMadeForKids": False}}
    if req.publish_at:
        # YouTube's own schedule: uploaded private now, public at that time (PC can be off).
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = req.publish_at
    size = os.path.getsize(req.file_path)
    init = request("POST", UPLOAD, retries=0, headers={
        "Authorization": f"Bearer {access_token('youtube')}", "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(size)}, json_body=body)
    session = init.header("Location")
    if not session:
        raise PlatformError("YouTube did not start the upload")
    video, offset, failures = None, 0, 0
    while offset < size:
        try:
            resp = _put_chunk(session, req.file_path, offset, min(CHUNK, size - offset), size)
        except PlatformError as exc:
            failures += 1
            if failures > 5:
                raise
            log.warning("YouTube chunk failed, resuming", extra={"error": str(exc)})
            offset = _server_offset(session, size)
            continue
        if resp.status in (200, 201):
            video = resp.json() or {}
            break
        rng = resp.header("Range")
        offset = int(rng.split("-")[-1]) + 1 if rng else offset + min(CHUNK, size - offset)
    if not video or not video.get("id"):
        raise PlatformError("YouTube upload did not finish")
    vid = video["id"]
    reported = ((video.get("status") or {}).get("privacyStatus")) or req.visibility
    msg = f"Uploaded to YouTube (requested: {req.visibility}; YouTube reports: {reported})."
    if req.publish_at:
        msg = (f"Uploaded to YouTube as Private; YouTube will make it public at {req.publish_at} "
               "(UTC) by itself — your computer can be off. " + LOCK_NOTE)
    elif req.visibility != "private":
        msg += " " + LOCK_NOTE
    if req.thumbnail_path and os.path.exists(req.thumbnail_path):
        ext = os.path.splitext(req.thumbnail_path)[1].lower()
        ctype = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}.get(ext)
        if not ctype:
            msg += " Thumbnail skipped (use a .jpg or .png)."
        else:
            try:
                with open(req.thumbnail_path, "rb") as f:
                    request("POST", f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                            headers={"Authorization": f"Bearer {access_token('youtube')}",
                                     "Content-Type": ctype}, data=f.read())
                msg += " Thumbnail set."
            except PlatformError as exc:
                msg += (" Thumbnail not set (custom thumbnails need a verified YouTube channel): "
                        f"{str(exc)[:120]}")
    # The Studio link works whatever the visibility turns out to be.
    return PostResult(status="uploaded", message=msg, remote_id=vid,
                      url=f"https://studio.youtube.com/video/{vid}/edit",
                      visibility_requested=req.visibility, visibility_actual=reported)
