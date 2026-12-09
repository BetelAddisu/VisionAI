"""Timeline routes."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.api.deps import get_container, get_project_context
from backend.core import ProjectContext
from backend.export import export_davinci_xml, export_srt
from backend.planner import AIPlanner, PlanInput
from backend.timeline import TimelineBuilder

router = APIRouter()


def log_lut_error(exc: Exception) -> None:
    from backend.logging import get_logger
    get_logger("export").warning("grade LUT not written", extra={"error": str(exc)})


class BuildTimelineRequest(BaseModel):
    session_id: str
    name: str | None = None


@router.post("/projects/{project_id}/timelines")
def build_timeline(payload: BuildTimelineRequest,
                   ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    session = ctx.repo.get_planner_session(payload.session_id)
    if not session or not session.get("plan"):
        raise HTTPException(status_code=404, detail="Plan session not found")
    from backend.planner.types import EditPlan
    plan = EditPlan.from_dict(session["plan"])
    builder = TimelineBuilder(ctx)
    timeline = builder.build(plan, session_id=payload.session_id, name=payload.name)
    return {"timeline_id": timeline.id, "timeline": timeline.to_dict()}


@router.get("/projects/{project_id}/timelines")
def list_timelines(ctx: ProjectContext = Depends(get_project_context)) -> list[dict[str, Any]]:
    return ctx.repo.list_timelines(ctx.project_id)


@router.get("/projects/{project_id}/timelines/{timeline_id}")
def get_timeline(timeline_id: str,
                 ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    timeline = ctx.repo.get_timeline(timeline_id)
    if not timeline:
        raise HTTPException(status_code=404, detail="Timeline not found")
    return timeline


@router.post("/projects/{project_id}/timelines/{timeline_id}/export")
def export_timeline(timeline_id: str, version: int | None = None,
                    ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    tl_dict = ctx.repo.get_timeline(timeline_id)
    if not tl_dict:
        raise HTTPException(status_code=404, detail="Timeline not found")
    from backend.timeline.models import Timeline
    timeline = Timeline.from_record(tl_dict)
    result = export_davinci_xml(ctx, timeline, version=version)
    from backend.jobs_handlers.handlers import _write_grade_lut
    try:
        lut = _write_grade_lut(ctx, timeline, Path(result["xml"]).parent)
    except Exception as exc:  # noqa: BLE001 - the XML is written; the LUT is a bonus
        log_lut_error(exc)
        lut = None
    result["lut"] = str(lut) if lut else None
    return result


@router.post("/projects/{project_id}/timelines/{timeline_id}/export-srt")
def export_timeline_srt(timeline_id: str,
                        ctx: ProjectContext = Depends(get_project_context)) -> dict:
    tl_dict = ctx.repo.get_timeline(timeline_id)
    if not tl_dict:
        raise HTTPException(status_code=404, detail="Timeline not found")
    from backend.timeline.models import Timeline
    tl_json = tl_dict["timeline"] or {"subtitles": []}
    timeline = Timeline(id=tl_dict["id"], name=tl_dict["name"],
                        fps=tl_dict.get("fps", 30), subtitles=tl_json.get("subtitles", []))
    path = export_srt(ctx, timeline)
    return {"srt": path}


# ---- Render (finished MP4) and CapCut pack -------------------------------
class RenderRequest(BaseModel):
    platform: str | None = None       # default: the timeline's platform
    burn_subtitles: bool = True
    music: str | None = None           # a file uploaded via /music (your own track)
    music_volume: float = 0.25
    grade: dict | None = None          # colour grade; saved on the timeline when given
    quality: str = "standard"          # standard | master (best file for uploading)
    caption_style: str | None = None   # classic | bold | karaoke | pop | minimal (saved)


@router.post("/projects/{project_id}/timelines/{timeline_id}/render")
def render_timeline(timeline_id: str, payload: RenderRequest,
                    ctx: ProjectContext = Depends(get_project_context),
                    container=Depends(get_container)) -> dict[str, Any]:
    if not ctx.repo.get_timeline(timeline_id):
        raise HTTPException(status_code=404, detail="Timeline not found")
    grade = None
    if payload.grade is not None:
        from backend.creative.color import normalize_grade
        grade = normalize_grade(payload.grade)
        ctx.repo.update_timeline_hints(timeline_id, grade=grade)
    caption_style = None
    if payload.caption_style:
        from backend.export.captions import normalize_style
        caption_style = normalize_style(payload.caption_style)
        ctx.repo.update_timeline_hints(timeline_id, caption_style=caption_style)
    job_id = ctx.repo.create_job(project_id=ctx.project_id, job_type="render", payload={
        "caption_style": caption_style,
        "grade": grade, "quality": "master" if payload.quality == "master" else "standard",
        "timeline_id": timeline_id, "platform": payload.platform,
        "burn_subtitles": payload.burn_subtitles, "music": payload.music,
        "music_volume": payload.music_volume})
    container.worker.start_background()
    return {"job_id": job_id, "status": "pending"}


@router.post("/projects/{project_id}/timelines/{timeline_id}/capcut")
def capcut_pack(timeline_id: str, ctx: ProjectContext = Depends(get_project_context),
                container=Depends(get_container)) -> dict[str, Any]:
    if not ctx.repo.get_timeline(timeline_id):
        raise HTTPException(status_code=404, detail="Timeline not found")
    job_id = ctx.repo.create_job(project_id=ctx.project_id, job_type="capcut",
                                 payload={"timeline_id": timeline_id})
    container.worker.start_background()
    return {"job_id": job_id, "status": "pending"}


@router.get("/projects/{project_id}/exports")
def list_exports(ctx: ProjectContext = Depends(get_project_context)) -> list[dict[str, Any]]:
    root = Path(ctx.exports_path)
    files = []
    if root.exists():
        for f in root.rglob("*"):
            if f.is_file() and not f.name.startswith(".") and "_work" not in f.parts:
                st = f.stat()
                files.append({"path": f.relative_to(root).as_posix(), "name": f.name,
                              "folder": f.parent.relative_to(root).as_posix(),
                              "size": st.st_size, "modified": st.st_mtime,
                              "full_path": str(f)})
    files.sort(key=lambda x: x["modified"], reverse=True)
    return files


@router.get("/projects/{project_id}/exports/download")
def download_export(path: str, ctx: ProjectContext = Depends(get_project_context)):
    root = Path(ctx.exports_path).resolve()
    target = (root / path).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(target), filename=target.name)


# ---- Editing: player, editor, clean-up (PRD 08) ----------------------------------
@router.get("/caption-styles")
def caption_styles() -> list[dict[str, str]]:
    from backend.export.captions import STYLES
    return [{"id": k, "label": v} for k, v in STYLES.items()]


def _timeline_or_404(ctx, timeline_id: str):
    from backend.timeline.models import Timeline
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise HTTPException(status_code=404, detail="Timeline not found")
    return Timeline.from_record(record)


class EditClip(BaseModel):
    video_id: str
    source_start: float
    source_end: float
    timeline_start: float = 0.0       # B-roll only
    label: str = ""
    id: str | None = None


class EditRequest(BaseModel):
    main: list[EditClip]
    overlays: list[EditClip] = []


@router.put("/projects/{project_id}/timelines/{timeline_id}/edit")
def save_edit(timeline_id: str, payload: EditRequest,
              ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.timeline import editing
    base = _timeline_or_404(ctx, timeline_id)
    try:
        new = editing.layout(ctx, base, [c.model_dump() for c in payload.main],
                             [c.model_dump() for c in payload.overlays])
        return editing.save(ctx, timeline_id, new)
    except editing.EditError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/projects/{project_id}/timelines/{timeline_id}/reset")
def reset_edit(timeline_id: str,
               ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.timeline import editing
    _timeline_or_404(ctx, timeline_id)
    return editing.reset(ctx, timeline_id)


class CleanupRequest(BaseModel):
    pause: float = 0.6                # pauses longer than this are shortened
    strong: bool = False              # also "like", "you know", "I mean"...
    cut_ids: list[str] | None = None  # apply: the cuts to make (from the list)


@router.post("/projects/{project_id}/timelines/{timeline_id}/cleanup")
def cleanup_find(timeline_id: str, payload: CleanupRequest,
                 ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.creative.cleanup import find_cuts
    return find_cuts(ctx, _timeline_or_404(ctx, timeline_id),
                     pause=max(0.3, payload.pause), strong=payload.strong)


@router.post("/projects/{project_id}/timelines/{timeline_id}/cleanup/apply")
def cleanup_apply(timeline_id: str, payload: CleanupRequest,
                  ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.creative.cleanup import apply_cuts, find_cuts
    from backend.timeline import editing
    tl = _timeline_or_404(ctx, timeline_id)
    # The cuts are found again here (never trusted from the browser), then filtered.
    found = find_cuts(ctx, tl, pause=max(0.3, payload.pause), strong=payload.strong)["cuts"]
    wanted = set(payload.cut_ids or [])
    cuts = [c for c in found if c["id"] in wanted] if payload.cut_ids is not None else found
    if not cuts:
        raise HTTPException(status_code=400, detail="No cuts selected.")
    try:
        new = apply_cuts(ctx, tl, cuts)
        record = editing.save(ctx, timeline_id, new)
    except editing.EditError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"applied": len(cuts), "timeline": record}


@router.post("/projects/{project_id}/timelines/{timeline_id}/preview")
def preview_render(timeline_id: str, payload: RenderRequest,
                   ctx: ProjectContext = Depends(get_project_context),
                   container=Depends(get_container)) -> dict[str, Any]:
    """Exact preview: a quick small render with the saved grade and the captions (music is added when given)."""
    _timeline_or_404(ctx, timeline_id)
    from backend.export.captions import normalize_style
    job_id = ctx.repo.create_job(project_id=ctx.project_id, job_type="render", payload={
        "timeline_id": timeline_id, "preview": True, "platform": payload.platform,
        "burn_subtitles": payload.burn_subtitles, "music": payload.music,
        "music_volume": payload.music_volume, "grade": payload.grade,
        "caption_style": normalize_style(payload.caption_style) if payload.caption_style else None})
    container.worker.start_background()
    return {"job_id": job_id, "status": "pending"}


@router.get("/projects/{project_id}/timelines/{timeline_id}/preview-file")
def preview_file(timeline_id: str, ctx: ProjectContext = Depends(get_project_context)):
    path = Path(ctx.cache_path) / "previews" / f"{Path(timeline_id).name}.mp4"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No preview yet")
    return FileResponse(str(path), media_type="video/mp4")
