"""Posting routes: connect accounts, post (background job), assisted posting, history."""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from backend.api.deps import get_container, get_project_context
from backend.core import ProjectContext

router = APIRouter()

DESTINATIONS = {
    "youtube": {"label": "YouTube (long video)", "connect": "youtube"},
    "youtube_shorts": {"label": "YouTube Shorts", "connect": "youtube"},
    "tiktok": {"label": "TikTok", "connect": "tiktok"},
    "instagram": {"label": "Instagram Reels", "connect": "meta"},
    "facebook": {"label": "Facebook Page", "connect": "meta"},
}


def _port(request: Request) -> int:
    return request.url.port or 12000


@router.get("/publish/status")
def status(request: Request) -> dict[str, Any]:
    from backend.publish import oauth, store
    from backend.publish.types import LABELS, VISIBILITY
    conn = store.public_status()
    port = _port(request)
    platforms = {p: {**conn[p], "app_keys": oauth.has_app_keys(p),
                     "redirect_uri": oauth.redirect_uri(p, port)} for p in store.PLATFORMS}
    return {"platforms": platforms, "port_ok": port == 12000,
            "destinations": {k: {**v, "visibility": [{"id": o, "label": LABELS[o]}
                                                     for o in VISIBILITY[k]]}
                             for k, v in DESTINATIONS.items()}}


@router.get("/publish/connect/{platform}")
def connect(platform: str, request: Request):
    from backend.publish import oauth
    from backend.publish.net import PlatformError
    if platform not in oauth.KEYS:
        raise HTTPException(status_code=404, detail="Unknown platform")
    try:
        return RedirectResponse(oauth.authorize_url(platform, _port(request)))
    except PlatformError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _page(title: str, text: str, ok: bool) -> HTMLResponse:
    colour = "#3ecf8e" if ok else "#ef4444"
    return HTMLResponse(
        f"<!doctype html><meta charset=utf-8><title>VisionAI</title>"
        f"<body style='font-family:Arial;background:#0f1115;color:#e6e8ee;padding:40px'>"
        f"<h2 style='color:{colour}'>{html.escape(title)}</h2><p>{html.escape(text)}</p>"
        f"<p><a style='color:#4f9cf9' href='/'>Back to VisionAI</a> (you can close this tab)</p>")


@router.get("/publish/oauth/{platform}/callback")
def callback(platform: str, code: str = "", state: str = "", error: str = "",
             error_description: str = ""):
    from backend.publish import oauth
    from backend.publish.net import PlatformError
    if error:
        return _page("Not connected", f"{error}: {error_description}", False)
    try:
        data = oauth.finish(platform, code, state)
    except PlatformError as exc:
        return _page("Not connected", str(exc), False)
    names = ", ".join(a.get("name", "") for a in data.get("accounts", [])) or data.get("name", "")
    return _page("Connected", f"VisionAI can now post to: {names or platform}.", True)


@router.post("/publish/disconnect/{platform}")
def disconnect(platform: str) -> dict:
    from backend.publish import store
    store.save(platform, None)
    return {"disconnected": platform}


class PostBody(BaseModel):
    destination: str
    export_path: str                  # file inside the project's exports folder
    visibility: str = ""
    account_id: str = ""
    title: str = ""
    caption: str = ""
    tags: list[str] = []
    thumbnail_export_path: str = ""


def _export_file(ctx, rel: str) -> Path:
    root = Path(ctx.exports_path).resolve()
    target = (root / rel).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail=f"File not found in exports: {rel}")
    return target


@router.post("/projects/{project_id}/publish")
def post(body: PostBody, ctx: ProjectContext = Depends(get_project_context),
         container=Depends(get_container)) -> dict[str, Any]:
    from backend.publish.types import PostRequest
    if body.destination not in DESTINATIONS:
        raise HTTPException(status_code=400, detail="Unknown destination")
    video = _export_file(ctx, body.export_path)
    if video.suffix.lower() not in (".mp4", ".mov"):
        raise HTTPException(status_code=400, detail="Choose a rendered video (.mp4).")
    thumb = str(_export_file(ctx, body.thumbnail_export_path)) if body.thumbnail_export_path else ""
    req = PostRequest(destination=body.destination, file_path=str(video),
                      visibility=body.visibility, account_id=body.account_id, title=body.title,
                      caption=body.caption, tags=body.tags, thumbnail_path=thumb)
    job_id = ctx.repo.create_job(project_id=ctx.project_id, job_type="publish", payload={
        "destination": req.destination, "file_path": req.file_path, "visibility": req.visibility,
        "account_id": req.account_id, "title": req.title, "caption": req.caption,
        "tags": req.tags, "thumbnail_path": req.thumbnail_path})
    container.worker.start_background()
    return {"job_id": job_id, "visibility": req.visibility}


class AssistBody(BaseModel):
    destination: str
    export_path: str
    caption: str = ""


@router.post("/projects/{project_id}/publish/assisted")
def assisted(body: AssistBody, ctx: ProjectContext = Depends(get_project_context)) -> dict:
    from backend.publish.assisted import prepare
    from backend.publish.service import record
    from backend.publish.types import PostRequest, PostResult
    if body.destination not in DESTINATIONS:
        raise HTTPException(status_code=400, detail="Unknown destination")
    video = _export_file(ctx, body.export_path)
    info = prepare(body.destination, str(video), body.caption)
    req = PostRequest(destination=body.destination, file_path=str(video), mode="assisted")
    record(ctx, req, PostResult(status="assisted", url=info["upload_url"],
                                message="Opened the upload page for posting by hand."))
    return info


@router.get("/projects/{project_id}/publish/history")
def history(ctx: ProjectContext = Depends(get_project_context)) -> list[dict]:
    from backend.publish.service import history as h
    return h(ctx)
