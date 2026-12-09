"""TikTok: send to drafts (inbox) or direct post with a privacy choice.

Direct posts from an app TikTok has not audited can only be private
("Only me") and the account itself must be private; sending to drafts has no
such limit — the user finishes the post in the TikTok app.
"""
from __future__ import annotations

import os
import time

from backend.logging import get_logger
from backend.publish.net import PlatformError, file_body, request
from backend.publish.oauth import access_token
from backend.publish.types import PostRequest, PostResult

log = get_logger("publish.tiktok")
API = "https://open.tiktokapis.com/v2/post/publish"
MAX_SINGLE = 64 * 1024 * 1024
CHUNK = 10 * 1024 * 1024   # TikTok accepts 5-64 MB chunks (last one may be larger)
PRIVACY = {"public": "PUBLIC_TO_EVERYONE", "friends": "MUTUAL_FOLLOW_FRIENDS",
           "only_me": "SELF_ONLY"}


def _chunks(size: int) -> tuple[int, int]:
    if size <= MAX_SINGLE:
        return size, 1
    count = max(1, size // CHUNK)          # the remainder joins the last chunk
    return CHUNK, count


def _upload(upload_url: str, path: str, size: int, chunk: int, count: int) -> None:
    """PUT the file in ``count`` pieces; the last piece takes the remainder."""
    for i in range(count):
        start = i * chunk
        length = (size - start) if i == count - 1 else chunk
        request("PUT", upload_url, data=file_body(path, start, length), timeout=1800, headers={
            "Content-Type": "video/mp4", "Content-Length": str(length),
            "Content-Range": f"bytes {start}-{start + length - 1}/{size}"})


def post(req: PostRequest, *, wait_seconds: int = 300) -> PostResult:
    token = access_token("tiktok")
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
    size = os.path.getsize(req.file_path)
    chunk, count = _chunks(size)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
              "total_chunk_count": count}
    if req.visibility == "drafts":
        init = request("POST", f"{API}/inbox/video/init/", headers=auth, retries=0,
                       json_body={"source_info": source}).json() or {}
    else:
        creator = request("POST", f"{API}/creator_info/query/", headers=auth, json_body={}).json() or {}
        options = ((creator.get("data") or {}).get("privacy_level_options")) or []
        wanted = PRIVACY[req.visibility]
        if options and wanted not in options:
            raise PlatformError(
                f"TikTok does not allow '{req.visibility}' for this account right now "
                f"(allowed: {', '.join(options)}). Until TikTok audits the app, use "
                "'Send to TikTok drafts' or 'Only me' with a private account.")
        try:
            init = request("POST", f"{API}/video/init/", headers=auth, retries=0, json_body={
                "post_info": {"title": (req.caption or req.title)[:2200], "privacy_level": wanted,
                              "disable_comment": False, "disable_duet": False,
                              "disable_stitch": False},
                "source_info": source}).json() or {}
        except PlatformError as exc:
            if "unaudited" in (exc.code + exc.body):
                raise PlatformError(
                    "TikTok only allows private posts from apps it has not audited yet, and your "
                    "account must be private. Choose 'Send to TikTok drafts' instead, or apply "
                    "for TikTok's audit.", code=exc.code) from exc
            raise
    data = init.get("data") or {}
    publish_id, upload_url = data.get("publish_id"), data.get("upload_url")
    if not (publish_id and upload_url):
        raise PlatformError(f"TikTok did not start the upload: {init}")
    _upload(upload_url, req.file_path, size, chunk, count)
    deadline = time.time() + wait_seconds
    status = ""
    while time.time() < deadline:
        st = request("POST", f"{API}/status/fetch/", headers=auth,
                     json_body={"publish_id": publish_id}).json() or {}
        status = (st.get("data") or {}).get("status", "")
        if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
            break
        if status == "FAILED":
            raise PlatformError(f"TikTok could not process the video: {(st.get('data') or {}).get('fail_reason', '')}")
        time.sleep(4)
    if req.visibility == "drafts":
        return PostResult(status="sent_to_drafts", remote_id=publish_id,
                          message="Sent to your TikTok drafts. Open TikTok (notifications/inbox) "
                                  "to add sounds or effects and tap Post.",
                          visibility_requested="drafts", visibility_actual="drafts")
    return PostResult(status="published" if req.visibility == "public" else req.visibility,
                      remote_id=publish_id,
                      message=f"Posted to TikTok ({req.visibility.replace('_', ' ')})."
                              + ("" if status == "PUBLISH_COMPLETE" else " TikTok is still processing it."),
                      visibility_requested=req.visibility, visibility_actual=req.visibility)


def chunk_plan(size: int) -> tuple[int, int]:
    """Exposed for tests: (chunk_size, chunk_count)."""
    return _chunks(size)

