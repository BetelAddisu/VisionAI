"""Timeline Builder: converts an EditPlan into a deterministic timeline.

Deterministic: same plan + library -> same timeline. Validates every clip
against the library, assigns tracks (V1 main, V2 broll), and places clips
sequentially with hard cuts by default.
"""
from __future__ import annotations

import uuid

from backend.core import ProjectContext
from backend.logging import get_logger
from backend.planner.types import EditPlan
from backend.timeline.models import Timeline, TimelineClip
from backend.timeline.subtitles import build_subtitles
from backend.timeline.validator import validate_timeline

log = get_logger("timeline_builder")


class TimelineBuilder:
    def __init__(self, ctx: ProjectContext, fps: float | None = None) -> None:
        self.ctx = ctx
        # Default to the most common frame rate in the project's footage so the
        # exported timeline matches the source clips (was hardcoded to 30).
        self.fps = fps or self._project_fps()

    def _project_fps(self) -> float:
        counts: dict[float, int] = {}
        for video in self.ctx.repo.list_videos(self.ctx.project_id):
            fps = round(float(video.get("fps") or 0), 3)
            if fps > 0:
                counts[fps] = counts.get(fps, 0) + 1
        if not counts:
            return 30.0
        return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]

    def build(self, plan: EditPlan, *, session_id: str | None = None,
              name: str | None = None) -> Timeline:
        timeline = Timeline(
            id=uuid.uuid4().hex,
            name=name or plan.title,
            fps=self.fps,
            platform=plan.platform,
            hints=dict(getattr(plan, "hints", {}) or {}),
        )
        remove_silences = bool(timeline.hints.get("remove_silences"))
        cursor = 0.0
        for section in plan.sections:
            section_start = cursor
            overlays = []
            if section.clips:
                note = "; ".join(section.instructions[:3])
                timeline.markers.append({"start": cursor, "name": section.label, "note": note})
            for clip in section.clips:
                video = self.ctx.repo.get_video(clip.video_id)
                if not video:
                    log.warning("clip skipped: unknown video", extra={
                        "video_id": clip.video_id})
                    continue
                # Clamp source range to video duration.
                src_end = min(clip.source_end, video["duration"] or clip.source_end)
                src_start = max(0.0, min(clip.source_start, src_end - 0.1))
                duration = max(0.5, src_end - src_start)
                if clip.purpose.lower().startswith(("b-roll", "broll")):
                    overlays.append((clip, video, src_start, duration))
                    continue
                pieces = [(src_start, src_start + duration)]
                if remove_silences and video.get("has_audio"):
                    pieces = self._speech_pieces(video, src_start, src_start + duration)
                for p_start, p_end in pieces:
                    timeline.clips.append(self._clip(clip, video, "V1", p_start, p_end - p_start,
                                                     cursor, section.type))
                    cursor += p_end - p_start
            # B-roll cutaways sit on V2 over this section's main clips, spread
            # evenly and never running past the end of the section.
            span = cursor - section_start
            if overlays and span > 0:
                slot = span / len(overlays)
                for i, (clip, video, src_start, duration) in enumerate(overlays):
                    start = section_start + i * slot + min(0.5, slot * 0.2)
                    duration = min(duration, section_start + span - start, slot)
                    if duration >= 0.8:
                        timeline.clips.append(self._clip(clip, video, "V2", src_start,
                                                         duration, start, section.type))

        # Build subtitles from the selected clips' transcripts.
        segs: list[dict] = []
        # A sentence that spans a removed pause belongs to the piece holding most of it
        # (otherwise it would be shown once per piece).
        owner: dict[tuple, tuple[str, float]] = {}
        for clip in timeline.clips_on("V1"):
            for r in self.ctx.repo.query_all(
                    """SELECT start_time, end_time FROM transcript_segments
                       WHERE video_id = ? AND start_time < ? AND end_time > ?;""",
                    (clip.video_id, clip.source_end, clip.source_start)):
                key = (clip.video_id, r["start_time"])
                overlap = min(r["end_time"], clip.source_end) - max(r["start_time"], clip.source_start)
                if key not in owner or overlap > owner[key][1]:
                    owner[key] = (clip.id, overlap)
        for clip in timeline.clips:
            if clip.track != "V1":
                continue  # B-roll audio is not used, so no subtitles from it
            rows = self.ctx.repo.query_all(
                """SELECT start_time, end_time, text FROM transcript_segments
                   WHERE video_id = ? AND start_time < ? AND end_time > ?
                   ORDER BY start_time;""",
                (clip.video_id, clip.source_end, clip.source_start))
            # Offset transcript times to timeline position (clamped to the clip).
            offset = clip.timeline_start - clip.source_start
            for r in rows:
                if owner.get((clip.video_id, r["start_time"]), (clip.id,))[0] != clip.id:
                    continue
                s_start = max(r["start_time"], clip.source_start)
                s_end = min(r["end_time"], clip.source_end)
                if s_end - s_start < 0.3:
                    continue
                segs.append({
                    "start_time": s_start + offset,
                    "end_time": s_end + offset,
                    "text": r["text"],
                })
        timeline.subtitles = build_subtitles(segs, style="clean")

        errors = validate_timeline(self.ctx, timeline)
        if errors:
            log.warning("timeline validation issues", extra={
                "timeline_id": timeline.id, "errors": errors})

        # Persist to database.
        self._persist(timeline, plan, session_id)
        return timeline

    def _speech_pieces(self, video: dict, start: float, end: float) -> list[tuple[float, float]]:
        """Jump cuts: drop long silences inside a talking clip."""
        from pathlib import Path

        from backend.utils.media_tools import cached_silences, speech_pieces
        try:
            wav = Path(self.ctx.cache_path) / "audio" / f"{video['id']}.wav"
            silences = cached_silences(self.ctx.cache_path, video["id"],
                                       wav if wav.exists() else video["path"])
        except Exception as exc:  # noqa: BLE001 - never fail a build over this
            log.warning("silence detection failed", extra={"error": str(exc)})
            return [(start, end)]
        return speech_pieces(start, end, silences)

    def _clip(self, clip, video: dict, track: str, src_start: float, duration: float,
              start: float, label: str) -> TimelineClip:
        return TimelineClip(
            id=uuid.uuid4().hex, video_id=clip.video_id, filename=video["filename"],
            source_path=video["path"], track=track, source_start=src_start,
            source_end=src_start + duration, timeline_start=start,
            timeline_end=start + duration,
            clip_type="broll" if track == "V2" else "video",
            transition="hard_cut", label=label)

    def _persist(self, timeline: Timeline, plan: EditPlan,
                 session_id: str | None) -> None:
        timeline_id = self.ctx.repo.create_timeline(
            project_id=self.ctx.project_id, name=timeline.name,
            fps=timeline.fps, duration=timeline.duration,
            timeline_json=timeline.to_dict(), session_id=session_id)
        timeline.id = timeline_id
        for i, clip in enumerate(timeline.clips):
            self.ctx.repo.add_timeline_clip(
                timeline_id=timeline_id, video_id=clip.video_id, track=clip.track,
                source_start=clip.source_start, source_end=clip.source_end,
                timeline_start=clip.timeline_start, timeline_end=clip.timeline_end,
                order_index=i, clip_type=clip.clip_type,
                transition=clip.transition, label=clip.label)
        log.info("timeline built", extra={
            "project_id": self.ctx.project_id, "timeline_id": timeline_id,
            "clips": len(timeline.clips), "duration": timeline.duration})
