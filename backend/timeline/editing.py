"""Editing a built timeline: re-layout, subtitles with word timings, save, reset.

Used by the timeline editor (move/trim/delete/add/replace clips), the clean-up
(cuts inside main clips) and the builder (subtitles).
"""
from __future__ import annotations

import copy
import uuid

from backend.timeline.models import Timeline, TimelineClip
from backend.timeline.subtitles import build_subtitles
from backend.timeline.words import segment_words

MIN_CLIP = 0.2       # seconds; shorter pieces are dropped
MIN_BROLL = 0.5


class EditError(ValueError):
    pass


# ---- subtitles ---------------------------------------------------------------
def rebuild_subtitles(ctx, timeline: Timeline) -> list[dict]:
    """Subtitle cues from the main clips' transcripts, with timeline word timings.

    A sentence that runs over several back-to-back pieces (a removed pause or a
    clean-up cut inside it) is one cue; words that were cut away are left out
    when real word timings are known."""
    pieces: list[tuple] = []      # (sentence key, clip, row) in timeline order
    for clip in timeline.clips_on("V1"):
        for r in ctx.repo.query_all(
                """SELECT start_time, end_time, text, words FROM transcript_segments
                   WHERE video_id = ? AND start_time < ? AND end_time > ?
                   ORDER BY start_time;""",
                (clip.video_id, clip.source_end, clip.source_start)):
            r = dict(r)
            pieces.append(((clip.video_id, r["start_time"]), clip, r))
    runs: list[list[tuple]] = []
    for key, clip, r in pieces:
        last = runs[-1][-1] if runs else None
        # same sentence, back to back on the timeline, and the source moves forward
        # (a removed pause or cut) — not a reordered earlier part of it
        if (last and last[0] == key and abs(clip.timeline_start - last[1].timeline_end) < 0.05
                and clip.source_start >= last[1].source_end - 0.05):
            runs[-1].append((key, clip, r))
        else:
            runs.append([(key, clip, r)])
    cues: list[dict] = []
    seen_full: set = set()
    for run in runs:
        key, _, r = run[0]
        all_words = segment_words(r)
        real = bool(all_words) and not any(w.get("est") for w in all_words)
        start = end = None
        kept: list[dict] = []
        for _, clip, _r in run:
            offset = clip.timeline_start - clip.source_start
            s_start = max(r["start_time"], clip.source_start) + offset
            s_end = min(r["end_time"], clip.source_end) + offset
            start = s_start if start is None else min(start, s_start)
            end = s_end if end is None else max(end, s_end)
            for w in all_words:
                if clip.source_start - 0.02 <= (w["s"] + w["e"]) / 2 <= clip.source_end + 0.02:
                    kept.append({"w": w["w"],
                                 "s": round(max(w["s"], clip.source_start) + offset, 3),
                                 "e": round(min(w["e"], clip.source_end) + offset, 3)})
        if real and not kept:
            continue          # the clip only covers silence at the edge of this sentence
        if end - start < 0.3:
            continue
        text = (r["text"] or "").strip()
        if real and kept and len(kept) < len(all_words):
            text = " ".join(w["w"] for w in kept)
        elif not real and key in seen_full:
            continue          # without word times, show a split sentence only once
        seen_full.add(key)
        if not text:
            continue
        cue = build_subtitles([{"start_time": start, "end_time": end, "text": text}])[0]
        if kept:
            cue["words"] = kept
        cues.append(cue)
    return cues


# ---- layout --------------------------------------------------------------------
def _video(ctx, video_id: str, cache: dict) -> dict:
    if video_id not in cache:
        v = ctx.repo.get_video(video_id)
        if not v or v.get("project_id") not in (None, ctx.project_id):
            raise EditError(f"Unknown video {video_id}")
        cache[video_id] = v
    return cache[video_id]


def layout(ctx, base: Timeline, main: list[dict], overlays: list[dict]) -> Timeline:
    """A new Timeline: ``main`` placed end to end on V1 in the given order;
    ``overlays`` (B-roll) kept at their timeline_start, inside the edit, no overlaps."""
    videos: dict[str, dict] = {}
    tl = Timeline(id=base.id, name=base.name, fps=base.fps, platform=base.platform,
                  hints=dict(base.hints))
    # Clips carry their section's type ("hook"); markers carry its display name ("Hook").
    names: dict[str, tuple[str, str]] = {}
    for m in base.markers:
        for c in base.clips_on("V1"):
            if abs(c.timeline_start - float(m.get("start", 0))) < 0.01 and c.label:
                names.setdefault(c.label, (m.get("name", c.label), m.get("note", "")))
    cursor = 0.0
    last_label = None
    for item in main:
        v = _video(ctx, item["video_id"], videos)
        dur_v = float(v.get("duration") or 0) or float(item["source_end"])
        s = max(0.0, min(float(item["source_start"]), dur_v))
        e = max(0.0, min(float(item["source_end"]), dur_v))
        if e - s < MIN_CLIP:
            continue
        label = item.get("label") or ""
        if label and label != last_label:
            name, note = names.get(label, (label[:1].upper() + label[1:], ""))
            tl.markers.append({"start": round(cursor, 3), "name": name,
                               "note": item.get("note") or note})
        last_label = label or last_label
        tl.clips.append(TimelineClip(
            id=item.get("id") or uuid.uuid4().hex, video_id=v["id"], filename=v["filename"],
            source_path=v["path"], track="V1", source_start=round(s, 3), source_end=round(e, 3),
            timeline_start=round(cursor, 3), timeline_end=round(cursor + e - s, 3),
            clip_type="video", transition=item.get("transition", "hard_cut"), label=label))
        cursor += e - s
    total = cursor
    placed_end = 0.0
    for item in sorted(overlays, key=lambda o: float(o["timeline_start"])):
        v = _video(ctx, item["video_id"], videos)
        dur_v = float(v.get("duration") or 0) or float(item["source_end"])
        s = max(0.0, min(float(item["source_start"]), dur_v))
        e = max(0.0, min(float(item["source_end"]), dur_v))
        start = max(float(item["timeline_start"]), placed_end, 0.0)
        length = min(e - s, total - start)
        if length < MIN_BROLL:
            continue
        tl.clips.append(TimelineClip(
            id=item.get("id") or uuid.uuid4().hex, video_id=v["id"], filename=v["filename"],
            source_path=v["path"], track=item.get("track") or "V2",
            source_start=round(s, 3), source_end=round(s + length, 3),
            timeline_start=round(start, 3), timeline_end=round(start + length, 3),
            clip_type="broll", transition="hard_cut", label=item.get("label") or ""))
        placed_end = start + length
    if not tl.clips_on("V1"):
        raise EditError("The edit needs at least one clip on the main track.")
    tl.subtitles = rebuild_subtitles(ctx, tl)
    return tl


def split_timeline(timeline: Timeline) -> tuple[list[dict], list[dict]]:
    """The editable form of a timeline: main clips in order + overlays."""
    main = [c.to_dict() for c in timeline.clips_on("V1")]
    overlays = [c.to_dict() for c in timeline.clips
                if c.track != "V1" and c.track.startswith("V")]
    return main, overlays


def map_time_through_cuts(removed: list[tuple[float, float]]):
    """Old timeline time -> new time after removing the given intervals."""
    removed = sorted(removed)

    def f(t: float) -> float:
        shift = 0.0
        for a, b in removed:
            if b <= t:
                shift += b - a
            elif a < t:
                shift += t - a
        return max(0.0, t - shift)
    return f


# ---- persistence -----------------------------------------------------------------
def save(ctx, timeline_id: str, new: Timeline) -> dict:
    """Store an edited timeline. The first saved edit keeps the AI's version for Reset."""
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise EditError("Timeline not found")
    original = (record.get("timeline") or {}).get("original")
    if original is None:
        current = copy.deepcopy(record.get("timeline") or {})
        current.pop("original", None)
        original = current
    data = new.to_dict()
    data["original"] = original
    data["edited"] = True
    ctx.repo.replace_timeline(timeline_id, data)
    return ctx.repo.get_timeline(timeline_id)


def reset(ctx, timeline_id: str) -> dict:
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise EditError("Timeline not found")
    data = record.get("timeline") or {}
    original = data.get("original")
    if not original:
        return record          # never edited
    original = copy.deepcopy(original)
    original["edited"] = False
    ctx.repo.replace_timeline(timeline_id, original)
    return ctx.repo.get_timeline(timeline_id)
