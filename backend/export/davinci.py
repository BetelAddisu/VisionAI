"""High-level DaVinci export: writes XML + SRT sidecar, marks exported."""
from __future__ import annotations

import re
from pathlib import Path

from backend.core import ProjectContext
from backend.export.xml_generator import generate_davinci_xml
from backend.timeline.models import Timeline
from backend.timeline.subtitles import to_srt


def safe_name(name: str, max_len: int = 60) -> str:
    """A file name that is valid on Windows, macOS and Linux."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name or "").strip().replace(" ", "_")
    cleaned = re.sub(r"_+", "_", cleaned).strip("._")
    return (cleaned or "edit")[:max_len]


def media_info_for(ctx: ProjectContext, timeline: Timeline) -> dict[str, dict]:
    info = {}
    for vid in {c.video_id for c in timeline.clips}:
        v = ctx.repo.get_video(vid) or {}
        info[vid] = {"width": v.get("width"), "height": v.get("height"),
                     "has_audio": bool(v.get("has_audio", 1)), "duration": v.get("duration")}
    return info


def _next_version(folder: Path, base: str) -> int:
    version = 1
    while (folder / f"{base}_v{version}.xml").exists():
        version += 1
    return version


def export_davinci_xml(ctx: ProjectContext, timeline: Timeline,
                       *, version: int | None = None) -> dict:
    """Export the timeline to DaVinci XML plus an SRT subtitle sidecar.

    Never overwrites a previous export: each export is versioned.
    Returns a dict with the output paths.
    """
    exports_dir = Path(ctx.exports_path) / "xml"
    exports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{safe_name(timeline.name)}_{timeline.id[:8]}"
    if not version or (exports_dir / f"{stem}_v{version}.xml").exists():
        version = _next_version(exports_dir, stem)
    base = f"{stem}_v{version}"
    xml_path = exports_dir / f"{base}.xml"
    generate_davinci_xml(timeline, xml_path, media_info_for(ctx, timeline))

    srt_path = None
    if timeline.subtitles:
        srt_dir = Path(ctx.exports_path) / "srt"
        srt_dir.mkdir(parents=True, exist_ok=True)
        srt_path = srt_dir / f"{base}.srt"
        srt_path.write_text(to_srt(timeline.subtitles), encoding="utf-8")

    ctx.repo.mark_timeline_exported(timeline.id)
    return {"xml": str(xml_path), "srt": str(srt_path) if srt_path else None,
            "timeline_id": timeline.id, "version": version}


def export_srt(ctx: ProjectContext, timeline: Timeline) -> str:
    """Export subtitles only as SRT."""
    srt_dir = Path(ctx.exports_path) / "srt"
    srt_dir.mkdir(parents=True, exist_ok=True)
    path = srt_dir / f"{safe_name(timeline.name)}_{timeline.id[:8]}.srt"
    path.write_text(to_srt(timeline.subtitles), encoding="utf-8")
    return str(path)
