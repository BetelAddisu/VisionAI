"""Video routes."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend.api.deps import get_container, get_project_context
from backend.core import ProjectContext
from backend.pipeline import AnalysisPipeline

router = APIRouter()


@router.get("/projects/{project_id}/videos")
def list_videos(ctx: ProjectContext = Depends(get_project_context)) -> list[dict[str, Any]]:
    videos = ctx.repo.list_videos(ctx.project_id)
    for v in videos:
        v["playable"] = (v.get("codec") or "").lower() in _PLAYABLE
    return videos


@router.post("/projects/{project_id}/videos/{video_id}/retry")
def retry_analysis(video_id: str, force: bool = False,
                   ctx: ProjectContext = Depends(get_project_context),
                   container=Depends(get_container)) -> dict[str, Any]:
    """Analyse a video again in the background (after a failure, or ``force`` to redo
    every step, e.g. to get word timings for a video analysed before they existed)."""
    if not ctx.repo.get_video(video_id):
        raise HTTPException(status_code=404, detail="Video not found")
    for j in ctx.repo.list_jobs(ctx.project_id):
        if j.get("video_id") == video_id and j["job_type"] == "analyze_video" \
                and j["status"] in ("pending", "running"):
            if force and j["status"] == "pending" and not (j.get("payload") or {}).get("force"):
                import json
                ctx.repo.execute("UPDATE jobs SET payload = ? WHERE id = ? AND status = 'pending';",
                                 (json.dumps({**(j.get("payload") or {}), "force": True}), j["id"]))
            return {"job_id": j["id"], "status": j["status"]}
    job_id = ctx.repo.create_job(project_id=ctx.project_id, job_type="analyze_video",
                                 video_id=video_id, payload={"force": force})
    container.worker.start_background()
    return {"job_id": job_id, "status": "pending"}


@router.get("/projects/{project_id}/videos/{video_id}")
def get_video(video_id: str,
              ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    video = ctx.repo.get_video(video_id)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    video["scenes"] = ctx.repo.list_scenes(video_id)
    video["transcript"] = ctx.repo.list_transcript(video_id)
    video["analysis_state"] = ctx.repo.get_analysis_state(video_id)
    return video


@router.post("/projects/{project_id}/videos/{video_id}/analyze")
def analyze_video(video_id: str, force: bool = False,
                  ctx: ProjectContext = Depends(get_project_context),
                  container=Depends(lambda: None)) -> dict[str, Any]:
    # Run synchronously for direct API use; background jobs use the worker.
    pipeline = AnalysisPipeline(ctx)
    return pipeline.analyze(video_id, force=force)


@router.get("/projects/{project_id}/videos/{video_id}/transcript")
def get_transcript(video_id: str,
                   ctx: ProjectContext = Depends(get_project_context)) -> list[dict[str, Any]]:
    return ctx.repo.list_transcript(video_id)


@router.get("/projects/{project_id}/videos/{video_id}/scenes")
def get_scenes(video_id: str,
               ctx: ProjectContext = Depends(get_project_context)) -> list[dict[str, Any]]:
    return ctx.repo.list_scenes(video_id)


@router.get("/projects/{project_id}/videos/{video_id}/visual")
def list_visual(video_id: str,
                ctx: ProjectContext = Depends(get_project_context)) -> list[dict[str, Any]]:
    """What VisionAI saw in each short window of the video."""
    rows = ctx.repo.list_visual_segments(video_id)
    for r in rows:
        r["has_keyframe"] = bool(r.pop("keyframe_path", None))
    return rows


@router.get("/projects/{project_id}/visual/{segment_id}/keyframe")
def visual_keyframe(segment_id: str, ctx: ProjectContext = Depends(get_project_context)):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    seg = ctx.repo.get_visual_segment(segment_id)
    if not seg or not seg.get("keyframe_path"):
        raise HTTPException(status_code=404, detail="Keyframe not found")
    from pathlib import Path
    if not Path(seg["keyframe_path"]).exists():
        raise HTTPException(status_code=404, detail="Keyframe file missing")
    return FileResponse(seg["keyframe_path"], media_type="image/jpeg")


# Formats most browsers can play directly (others: use the exact preview).
_PLAYABLE = {"h264", "vp8", "vp9", "av1", "mpeg4"}


@router.get("/projects/{project_id}/videos/{video_id}/media")
def video_media(video_id: str, ctx: ProjectContext = Depends(get_project_context)):
    """The original file, streamed with seeking (Range) for the in-app player."""
    from fastapi.responses import FileResponse
    video = ctx.repo.get_video(video_id)
    if not video or not Path(video["path"]).is_file():
        raise HTTPException(status_code=404, detail="Video not found")
    ext = Path(video["path"]).suffix.lower()
    media_type = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/mp4",
                  ".webm": "video/webm", ".mkv": "video/webm"}.get(ext, "application/octet-stream")
    return FileResponse(video["path"], media_type=media_type)
