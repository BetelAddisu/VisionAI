"""Instagram Reels (professional accounts) and Facebook Pages (Reels or videos).

Both upload the file itself to rupload.facebook.com (resumable upload), so no
public web address for the video is needed. Personal Instagram accounts and
personal Facebook profiles cannot be posted to by any app — VisionAI uses
assisted posting for those.
"""
from __future__ import annotations

import os
import time
import urllib.parse

from backend.logging import get_logger
from backend.publish import store
from backend.publish.net import PlatformError, file_body, multipart_body, request
from backend.publish.oauth import GRAPH
from backend.publish.types import PostRequest, PostResult

log = get_logger("publish.meta")
BASE = f"https://graph.facebook.com/{GRAPH}"


def _page(account_id: str, need_ig: bool = False) -> dict:
    pages = store.get("meta").get("pages") or []
    if not pages:
        raise PlatformError("Facebook/Instagram is not connected (or no Page was found). "
                            "Click Connect in Settings.")
    for pg in pages:
        if account_id in (pg["id"], pg.get("ig_id")) and (pg.get("ig_id") or not need_ig):
            return pg
    candidates = [p for p in pages if p.get("ig_id")] if need_ig else pages
    if not candidates:
        raise PlatformError("No Instagram professional account is linked to your Facebook "
                            "Pages. Personal Instagram accounts can only use assisted posting.")
    return candidates[0]


def _upload_bytes(url: str, token: str, path: str) -> None:
    size = os.path.getsize(path)
    # Meta's rupload takes the whole file in one request — streamed from disk.
    request("POST", url, data=file_body(path), timeout=3600, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
        "Content-Length": str(size), "Content-Type": "application/octet-stream"})


def post_instagram(req: PostRequest, *, wait_seconds: int = 600) -> PostResult:
    page = _page(req.account_id, need_ig=True)
    token, ig = page["token"], page["ig_id"]
    caption = req.caption or req.title
    created = request("POST", f"{BASE}/{ig}/media", retries=0, form={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200],
        "share_to_feed": "true", "access_token": token}).json() or {}
    container = created.get("id")
    if not container:
        raise PlatformError(f"Instagram did not create the upload: {created}")
    upload_url = created.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH}/{container}"
    _upload_bytes(upload_url, token, req.file_path)
    deadline = time.time() + wait_seconds
    while True:
        st = request("GET", f"{BASE}/{container}?fields=status_code,status&access_token="
                     f"{urllib.parse.quote(token)}").json() or {}
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise PlatformError(f"Instagram could not process the video: {st.get('status', code)}")
        if time.time() > deadline:
            raise PlatformError("Instagram is still processing the video; try again later.")
        time.sleep(5)
    pub = request("POST", f"{BASE}/{ig}/media_publish", retries=0,
                  form={"creation_id": container, "access_token": token}).json() or {}
    media_id = pub.get("id", "")
    link = ""
    try:
        info = request("GET", f"{BASE}/{media_id}?fields=permalink&access_token="
                       f"{urllib.parse.quote(token)}").json() or {}
        link = info.get("permalink", "")
    except PlatformError:
        pass
    return PostResult(status="published", remote_id=media_id, url=link,
                      message=f"Posted to Instagram @{page.get('ig_username', '')} as a Reel.",
                      visibility_requested="public", visibility_actual="public")


def post_facebook(req: PostRequest, *, vertical: bool = True) -> PostResult:
    page = _page(req.account_id)
    token, page_id = page["token"], page["id"]
    text = req.caption or req.title
    publish = req.visibility == "public"
    if vertical:
        start = request("POST", f"{BASE}/{page_id}/video_reels",
                        form={"upload_phase": "start", "access_token": token}).json() or {}
        video_id = start.get("video_id")
        if not video_id:
            raise PlatformError(f"Facebook did not start the upload: {start}")
        upload_url = start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{GRAPH}/{video_id}"
        _upload_bytes(upload_url, token, req.file_path)
        request("POST", f"{BASE}/{page_id}/video_reels", retries=0, form={
            "upload_phase": "finish", "video_id": video_id, "access_token": token,
            "video_state": "PUBLISHED" if publish else "DRAFT", "description": text[:2200]})
        kind = "Reel"
    else:
        fields = {"access_token": token, "description": text[:5000],
                  "title": (req.title or "")[:255], "published": "true" if publish else "false"}
        body, ctype, length = multipart_body(fields, "source", req.file_path, "video/mp4")
        res = request("POST", f"https://graph-video.facebook.com/{GRAPH}/{page_id}/videos", data=body,
                      timeout=3600, retries=0, headers={"Content-Type": ctype,
                                             "Content-Length": str(length)}).json() or {}
        video_id = res.get("id", "")
        kind = "video"
    processing = ""
    if video_id:
        try:
            st = request("GET", f"{BASE}/{video_id}?fields=status&access_token="
                         f"{urllib.parse.quote(token)}").json() or {}
            vs = (st.get("status") or {}).get("video_status", "")
            if vs == "error":
                raise PlatformError(f"Facebook could not process the video: {st.get('status')}")
            if vs and vs != "ready":
                processing = " Facebook is still processing it — it appears when ready."
        except PlatformError as exc:
            if "could not process" in str(exc):
                raise
    state = "published" if publish else "draft"
    return PostResult(status=state, remote_id=video_id,
                      url=f"https://www.facebook.com/{page_id}/videos/{video_id}" if video_id else "",
                      message=f"{'Posted' if publish else ('Saved as a draft' if kind == 'Reel' else 'Uploaded unpublished (hidden)')} "
                              f"on the Facebook Page \"{page.get('name', '')}\" as a {kind}.{processing}",
                      visibility_requested=req.visibility, visibility_actual=state)
