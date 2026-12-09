"""Concrete job handlers executed by the worker."""
from __future__ import annotations

from backend.indexing import VideoIndexer
from backend.logging import get_logger
from backend.pipeline import AnalysisPipeline
from backend.planner import AIPlanner, PlanInput

log = get_logger("jobs")


def handle_index(job: dict, ctx) -> None:
    """Index a project's video folder."""
    indexer = VideoIndexer(ctx)
    result = indexer.index_project()
    log.info("index job done", extra={
        "job_id": job["id"], "project_id": ctx.project_id,
        "added": result.added, "updated": result.updated,
        "unchanged": result.unchanged, "failed": len(result.failed)})


def handle_analyze_video(job: dict, ctx) -> None:
    """Run the analysis pipeline for a single video."""
    video_id = job.get("video_id")
    if not video_id:
        raise RuntimeError("analyze_video job missing video_id")
    pipeline = AnalysisPipeline(ctx)
    pipeline.analyze(video_id, force=bool((job.get("payload") or {}).get("force")))


def handle_plan(job: dict, ctx) -> None:
    """Run the AI planner from a job payload."""
    payload = job.get("payload") or {}
    plan_input = PlanInput(
        brief=payload.get("brief", ""),
        script=payload.get("script", ""),
        audience=payload.get("audience", ""),
        platform=payload.get("platform", "youtube"),
        target_length=payload.get("target_length", ""),
        style=payload.get("style", ""),
    )
    if payload.get("style_id"):
        from backend.api.routes.planner import resolve_style
        plan_input.template = resolve_style(ctx, payload["style_id"])
    planner = AIPlanner(ctx)
    planner.create_plan(plan_input)


def _load_timeline(ctx, timeline_id: str):
    from backend.timeline.models import Timeline
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise RuntimeError(f"Timeline not found: {timeline_id}")
    return Timeline.from_record(record)


def _lut_for(ctx, grade):
    from backend.api.routes.color import lut_path_for
    return lut_path_for(ctx, grade)


def _write_grade_lut(ctx, timeline, folder):
    """Bake the timeline's grade into a .cube next to an export (Resolve / CapCut)."""
    from pathlib import Path

    from backend.creative.color import export_cube, is_identity, normalize_grade
    from backend.export.davinci import safe_name
    grade = normalize_grade(timeline.hints.get("grade"))
    lut = _lut_for(ctx, grade)
    if is_identity(dict(grade, match=False), lut):
        return None
    return export_cube(grade, Path(folder) / f"{safe_name(timeline.name, 40)}_grade.cube",
                       lut_path=lut, title=f"VisionAI {grade['look']}")


def handle_render(job: dict, ctx) -> None:
    """Render a timeline to a finished MP4 for a platform."""
    from pathlib import Path

    from backend.export.davinci import media_info_for, safe_name
    from backend.export.render import render_mp4
    from backend.planner.platform_rules import normalize_platform
    payload = job.get("payload") or {}
    timeline = _load_timeline(ctx, payload["timeline_id"])
    platform = normalize_platform(payload.get("platform") or timeline.platform)
    preview = bool(payload.get("preview"))
    if preview:
        # A quick low-resolution check of the edit; replaced each time, not in "Your files".
        out = Path(ctx.cache_path) / "previews" / f"{timeline.id}.mp4"
        out.unlink(missing_ok=True)
    else:
        out_dir = Path(ctx.exports_path) / "video"
        base = f"{safe_name(timeline.name)}_{platform}"
        out = out_dir / f"{base}.mp4"
        n = 2
        while out.exists():
            out = out_dir / f"{base}_{n}.mp4"
            n += 1
    # The grade chosen when the render was queued (later edits don't change it).
    grade = payload.get("grade") if payload.get("grade") is not None else timeline.hints.get("grade")
    lut = _lut_for(ctx, grade)
    if grade and grade.get("lut") and not lut:
        log.warning("grade LUT missing; rendering without it", extra={"lut": grade.get("lut")})
    music_path = None
    if payload.get("music"):
        candidate = (Path(ctx.cache_path) / "music" / Path(payload["music"]).name)
        if candidate.is_file() and candidate.suffix.lower() in {
                ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}:
            music_path = str(candidate)
    render_mp4(timeline, out, media_info=media_info_for(ctx, timeline),
               work_dir=Path(ctx.cache_path) / "render_work" / job["id"],
               burn_subtitles=bool(payload.get("burn_subtitles", True)), platform=platform,
               music_path=music_path, grade=grade, lut_path=lut,
               quality="preview" if preview else (payload.get("quality") or "standard"),
               caption_style=payload.get("caption_style"),
               music_volume=max(0.0, min(1.0, float(0.25 if payload.get("music_volume") is None
                                                    else payload["music_volume"]))))
    if not preview:
        # Remember which edit this file is, so posted-video results can be matched to it.
        import json
        import uuid
        from datetime import datetime, timezone
        ctx.repo.execute(
            "INSERT INTO renders (id, path, timeline_id, platform, timeline_json, created_at) "
            "VALUES (?,?,?,?,?,?);",
            (uuid.uuid4().hex, out.relative_to(Path(ctx.exports_path)).as_posix(), timeline.id,
             platform, json.dumps(timeline.to_dict()), datetime.now(timezone.utc).isoformat()))
    log.info("render job done", extra={"job_id": job["id"], "path": str(out)})


def handle_capcut(job: dict, ctx) -> None:
    """Write a CapCut-ready folder of trimmed clips + subtitles."""
    from pathlib import Path

    from backend.export.davinci import safe_name
    from backend.export.render import export_capcut_pack
    from backend.timeline.subtitles import to_srt
    payload = job.get("payload") or {}
    timeline = _load_timeline(ctx, payload["timeline_id"])
    out = Path(ctx.exports_path) / "capcut" / f"{safe_name(timeline.name)}_{timeline.id[:8]}"
    export_capcut_pack(timeline, out, srt_text=to_srt(timeline.subtitles) if timeline.subtitles else None)
    try:
        lut_written = _write_grade_lut(ctx, timeline, out)
    except Exception as exc:  # noqa: BLE001 - clips are ready; the LUT is a bonus
        log.warning("grade LUT not written for CapCut pack", extra={"error": str(exc)})
        lut_written = None
    if lut_written:
        with (out / "HOW_TO_USE_IN_CAPCUT.txt").open("a", encoding="utf-8") as f:
            f.write("\nColour grade: select all clips > Adjust > LUT > import the *_grade.cube file.\n")
    log.info("capcut job done", extra={"job_id": job["id"], "path": str(out)})


def handle_publish(job: dict, ctx) -> None:
    """Post a rendered video to a platform (YouTube, TikTok, Instagram, Facebook)."""
    from backend.publish.net import PlatformError
    from backend.publish.service import record, run_post
    from backend.publish.types import PostRequest
    p = job.get("payload") or {}
    req = PostRequest(destination=p["destination"], file_path=p["file_path"],
                      visibility=p.get("visibility", ""), account_id=p.get("account_id", ""),
                      title=p.get("title", ""), caption=p.get("caption", ""),
                      tags=p.get("tags") or [], thumbnail_path=p.get("thumbnail_path", ""),
                      publish_at=p.get("publish_at", ""))
    try:
        result = run_post(req)
    except PlatformError as exc:
        record(ctx, req, None, error=str(exc), job_id=job["id"])
        raise RuntimeError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - always leave a history entry
        record(ctx, req, None, error=f"Unexpected error: {exc}", job_id=job["id"])
        raise
    record(ctx, req, result, job_id=job["id"])
    log.info("publish job done", extra={"job_id": job["id"], "destination": req.destination,
                                         "status": result.status})
