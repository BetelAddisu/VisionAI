"""Colour grading routes: looks, LUTs, the timeline's grade, recommendation,
before/after preview and .cube export."""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.api.deps import get_project_context
from backend.core import ProjectContext
from backend.utils.imageio import uimread, uimwrite  # noqa: F401

router = APIRouter()
MAX_LUT_BYTES = 20 * 1024 * 1024


class GradeBody(BaseModel):
    grade: dict[str, Any] | None = None


def luts_dir(ctx) -> Path:
    d = Path(ctx.cache_path) / "luts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def lut_path_for(ctx, grade: dict | None) -> str | None:
    """Absolute path of the grade's user LUT, only if it is a real file in the project."""
    name = (grade or {}).get("lut")
    if not name:
        return None
    path = luts_dir(ctx) / Path(str(name)).name
    return str(path) if path.is_file() and path.suffix.lower() == ".cube" else None


def _timeline(ctx, timeline_id: str):
    from backend.timeline.models import Timeline
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise HTTPException(status_code=404, detail="Timeline not found")
    return Timeline.from_record(record)


@router.get("/color/looks")
def looks() -> list[dict[str, str]]:
    from backend.creative.color import LOOKS
    return [{"id": k, **v} for k, v in LOOKS.items()]


@router.get("/projects/{project_id}/luts")
def list_luts(ctx: ProjectContext = Depends(get_project_context)) -> list[str]:
    return sorted(p.name for p in luts_dir(ctx).glob("*.cube"))


@router.post("/projects/{project_id}/luts")
def upload_lut(lut: UploadFile = File(...),
               ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.api.routes.creative import _save_upload
    from backend.creative.color import validate_cube
    from backend.export.davinci import safe_name
    if Path(lut.filename or "").suffix.lower() != ".cube":
        raise HTTPException(status_code=400, detail="LUTs must be .cube files.")
    name = safe_name(Path(lut.filename).stem, 50) + ".cube"
    import os
    dest = luts_dir(ctx) / name
    part = dest.with_suffix(".part")
    _save_upload(lut, part, MAX_LUT_BYTES)
    try:
        size = validate_cube(part)
    except (ValueError, OSError) as exc:
        part.unlink(missing_ok=True)   # an existing LUT with this name stays untouched
        raise HTTPException(status_code=400, detail=f"That LUT could not be read: {exc}") from exc
    os.replace(part, dest)
    return {"name": name, "size": size}


@router.get("/projects/{project_id}/timelines/{timeline_id}/grade")
def get_grade(timeline_id: str, ctx: ProjectContext = Depends(get_project_context)) -> dict:
    from backend.creative.color import describe, normalize_grade
    tl = _timeline(ctx, timeline_id)
    grade = normalize_grade(tl.hints.get("grade"))
    return {"grade": grade, "description": describe(grade),
            "recommended": tl.hints.get("grade_recommended")}


@router.put("/projects/{project_id}/timelines/{timeline_id}/grade")
def set_grade(timeline_id: str, body: GradeBody,
              ctx: ProjectContext = Depends(get_project_context)) -> dict:
    from backend.creative.color import describe, normalize_grade
    _timeline(ctx, timeline_id)
    grade = normalize_grade(body.grade)
    if grade["lut"] and not lut_path_for(ctx, grade):
        raise HTTPException(status_code=400, detail=f"LUT not found: {grade['lut']}")
    ctx.repo.update_timeline_hints(timeline_id, grade=grade)
    return {"grade": grade, "description": describe(grade)}


@router.post("/projects/{project_id}/timelines/{timeline_id}/color/recommend")
def recommend(timeline_id: str, ctx: ProjectContext = Depends(get_project_context)) -> dict:
    from backend.api.routes.creative import gemini_client
    from backend.creative.color import describe, recommend_grade, timeline_stats
    from backend.creative.thumbnails import grab_frame
    tl = _timeline(ctx, timeline_id)
    stats = timeline_stats(tl)
    text = tl.name
    record = ctx.repo.get_timeline(timeline_id)
    if record and record.get("session_id"):
        session = ctx.repo.get_planner_session(record["session_id"]) or {}
        text = f"{session.get('brief', '')} {session.get('script', '')} {session.get('style', '')}"
    frames = []
    gem = gemini_client()
    tmp = Path(ctx.cache_path) / "color_frames"
    if gem is not None:
        import cv2
        tmp.mkdir(parents=True, exist_ok=True)
        for c in tl.clips_on("V1")[:4]:
            img = grab_frame(c.source_path, (c.source_start + c.source_end) / 2)
            if img is not None:
                p = tmp / f"{uuid.uuid4().hex}.jpg"
                uimwrite(str(p), img)
                frames.append(str(p))
    style = None
    if tl.hints.get("style_id"):
        from backend.api.routes.planner import resolve_style
        style = resolve_style(ctx, tl.hints["style_id"])
    try:
        rec = recommend_grade(stats, platform=tl.platform, text=text, style=style,
                              gemini=gem, frames=frames)
    finally:
        for f in frames:
            Path(f).unlink(missing_ok=True)
    ctx.repo.update_timeline_hints(timeline_id, grade_recommended=rec)
    return {"recommended": rec, "description": describe(rec)}


@router.post("/projects/{project_id}/timelines/{timeline_id}/color/preview")
def preview(timeline_id: str, body: GradeBody,
            ctx: ProjectContext = Depends(get_project_context)):
    from backend.creative.color import normalize_grade, preview_image
    tl = _timeline(ctx, timeline_id)
    grade = normalize_grade(body.grade if body.grade is not None else tl.hints.get("grade"))
    out = Path(ctx.cache_path) / "previews" / f"grade_{timeline_id[:8]}_{uuid.uuid4().hex[:6]}.jpg"
    try:
        preview_image(tl, grade, out, lut_path=lut_path_for(ctx, grade))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    olds = sorted((p for p in out.parent.glob(f"grade_{timeline_id[:8]}_*.jpg") if p != out),
                  key=lambda p: p.stat().st_mtime)
    for old in olds[:-4]:
        old.unlink(missing_ok=True)  # keep the folder small, never the new preview
    return FileResponse(str(out), media_type="image/jpeg")


@router.post("/projects/{project_id}/timelines/{timeline_id}/color/lut")
def export_lut(timeline_id: str, body: GradeBody,
               ctx: ProjectContext = Depends(get_project_context)) -> dict:
    from backend.creative.color import export_cube, normalize_grade
    from backend.export.davinci import safe_name
    tl = _timeline(ctx, timeline_id)
    grade = normalize_grade(body.grade if body.grade is not None else tl.hints.get("grade"))
    out = Path(ctx.exports_path) / "luts" / f"{safe_name(tl.name)}_{grade['look']}.cube"
    try:
        export_cube(grade, out, lut_path=lut_path_for(ctx, grade), title=f"VisionAI {grade['look']}")
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"lut": str(out), "export_path": out.relative_to(Path(ctx.exports_path)).as_posix()}
