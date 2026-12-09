"""YouTube upload (long videos and Shorts) with the Data API's resumable upload."""
from __future__ import annotations

import json
import os

from backend.logging import get_logger
from backend.publish.net import PlatformError, read_chunks, request
from backend.publish.oauth import access_token
from backend.publish.types import PostRequest, PostResult

log = get_logger("publish.youtube")
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
CHUNK = 8 * 1024 * 1024  # multiple of 256 KiB as required


def post(req: PostRequest) -> PostResult:
    token = access_token("youtube")
    title = (req.title or os.path.splitext(os.path.basename(req.file_path))[0])[:100]
    description = req.caption or ""
    if req.destination == "youtube_shorts" and "#shorts" not in (title + description).lower():
        description = (description + "\n\n#Shorts").strip()
    body = {"snippet": {"title": title, "description": description[:5000],
                        "tags": [t.lstrip("#") for t in req.tags][:30], "categoryId": "22"},
            "status": {"privacyStatus": req.visibility, "selfDeclaredMadeForKids": False}}
    size = os.path.getsize(req.file_path)
    init = request("POST", UPLOAD, headers={
        "Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(size)}, json_body=body)
    session = init.header("Location")
    if not session:
        raise PlatformError("YouTube did not start the upload")
    video = None
    for offset, piece in read_chunks(req.file_path, CHUNK):
        end = offset + len(piece) - 1
        resp = request("PUT", session, data=piece, timeout=600, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "video/mp4",
            "Content-Length": str(len(piece)), "Content-Range": f"bytes {offset}-{end}/{size}"})
        if resp.status in (200, 201):
            video = resp.json() or {}
    if not video or not video.get("id"):
        raise PlatformError("YouTube upload did not finish")
    vid = video["id"]
    actual = ((video.get("status") or {}).get("privacyStatus")) or req.visibility
    msg = f"Uploaded to YouTube as {actual}."
    if req.visibility != "private" and actual == "private":
        msg += (" YouTube kept it private because the app is not audited yet — open YouTube "
                "Studio and set it to Public (one click).")
    if req.thumbnail_path and os.path.exists(req.thumbnail_path):
        try:
            with open(req.thumbnail_path, "rb") as f:
                request("POST", f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"},
                        data=f.read())
            msg += " Thumbnail set."
        except PlatformError as exc:
            msg += (" Thumbnail not set (custom thumbnails need a verified YouTube channel): "
                    f"{str(exc)[:120]}")
    status = {"public": "published"}.get(actual, actual)
    return PostResult(status=status, message=msg, remote_id=vid,
                      url=f"https://studio.youtube.com/video/{vid}/edit"
                      if actual != "public" else f"https://youtu.be/{vid}",
                      visibility_requested=req.visibility, visibility_actual=actual)


def describe_response(data) -> str:
    return json.dumps(data)[:300]
