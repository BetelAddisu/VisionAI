"""Automatic Shorts: turn long talking videos into several short vertical edits.

1. Candidate moments = runs of consecutive transcript sentences that last about
   the target length and start at the beginning of a sentence.
2. Each moment is scored with the same rules as the story virality check
   (hook, curiosity, emotion, clarity, payoff) — the first sentence matters most.
3. With a free AI key, the AI picks the best moments and writes a title for each.
4. Each pick becomes a normal plan + timeline (main clip = the exact sentences,
   on-screen B-roll cut-aways found by search), ready to render for TikTok,
   Reels or Shorts.
"""
from __future__ import annotations

import json

from backend.creative.virality import rule_story_criteria, thumbnail_words
from backend.logging import get_logger
from backend.planner.platform_rules import normalize_platform, profile_for
from backend.planner.types import EditPlan, PlanClip, PlanSection

log = get_logger("shorts")


def _score(text: str, platform: str) -> float:
    crit = {c.key: c.score for c in rule_story_criteria(text, platform)}
    return (3 * crit.get("hook", 0) + 2 * crit.get("curiosity", 0) + 2 * crit.get("emotion", 0)
            + crit.get("clarity", 0) + 1.5 * crit.get("payoff", 0) + crit.get("specificity", 0)) / 10.5


def candidate_moments(ctx, *, video_id: str | None, target: float, platform: str) -> list[dict]:
    videos = [v for v in ctx.repo.list_videos(ctx.project_id)
              if v.get("available", 1) and (not video_id or v["id"] == video_id)]
    lo, hi = target * 0.6, target * 1.3
    out = []
    for v in videos:
        segs = ctx.repo.list_transcript(v["id"])
        for i, first in enumerate(segs):
            text0 = (first["text"] or "").strip()
            if not text0 or (text0[0].islower() and i > 0):
                continue  # start at the beginning of a sentence
            texts, end = [], first["start_time"]
            for seg in segs[i:]:
                if seg["end_time"] - first["start_time"] > hi:
                    break
                texts.append(seg["text"].strip())
                end = seg["end_time"]
                if end - first["start_time"] >= lo and seg["text"].strip()[-1:] in ".!?":
                    break
            length = end - first["start_time"]
            if length < min(lo, 8.0):
                continue
            text = " ".join(texts)
            out.append({"video_id": v["id"], "filename": v["filename"],
                        "start": float(first["start_time"]), "end": float(end),
                        "text": text, "score": round(_score(text, platform), 3)})
    out.sort(key=lambda m: m["score"], reverse=True)
    picked: list[dict] = []
    for m in out:  # non-overlapping
        if all(m["video_id"] != p["video_id"] or m["end"] <= p["start"] or m["start"] >= p["end"]
               for p in picked):
            picked.append(m)
    return picked


AI_PICK_PROMPT = """These are candidate moments from a creator's long video, to cut into
{platform} clips. Pick the {count} that would perform best as standalone short videos
(strong first line, curiosity, emotion, a clear payoff, understandable without context).
Return ONLY JSON: {{"picks": [{{"index": n, "title": "caption/title, max 80 chars",
"hook_text": "2-5 words for an on-screen hook", "why": "one sentence"}}]}}

{moments}"""


def generate_shorts(ctx, *, count: int = 3, platform: str = "tiktok", length: float = 30,
                    video_id: str | None = None, llm=None, search_engine=None,
                    builder_cls=None) -> list[dict]:
    from backend.search import SearchEngine
    from backend.timeline import TimelineBuilder
    platform = normalize_platform(platform)
    profile = profile_for(platform)
    length = min(float(length), profile["max_seconds"])
    moments = candidate_moments(ctx, video_id=video_id, target=length, platform=platform)
    if not moments:
        raise RuntimeError("Shorts are cut from spoken moments, and no analyzed speech was found. "
                           "Analyze talking videos first (for B-roll only, use the AI Planner).")
    pool = moments[: max(count * 3, 6)]
    picks = [{"index": i} for i in range(min(count, len(pool)))]
    if llm is not None and getattr(llm, "available", False):
        listing = "\n".join(f"[{i}] ({m['end'] - m['start']:.0f}s) {m['text'][:400]}"
                            for i, m in enumerate(pool))
        try:
            resp = llm.generate("You pick viral short-form moments. Respond ONLY with JSON.",
                                AI_PICK_PROMPT.format(platform=profile["label"], count=count,
                                                      moments=listing),
                                max_tokens=1500, temperature=0.3)
            if resp.valid and resp.text:
                from backend.ai.gemini import extract_json
                data = extract_json(resp.text)
                ai = [p for p in data.get("picks", []) if isinstance(p, dict)
                      and str(p.get("index", "")).isdigit() and int(p["index"]) < len(pool)]
                if ai:
                    seen, picks = set(), []
                    for p in ai:
                        if int(p["index"]) not in seen:
                            seen.add(int(p["index"]))
                            picks.append(p)
                    picks = picks[:count]
        except (ValueError, json.JSONDecodeError, Exception) as exc:  # noqa: BLE001
            log.warning("AI shorts pick failed; using rule scores", extra={"error": str(exc)})

    engine = search_engine or SearchEngine(ctx)
    builder = (builder_cls or TimelineBuilder)(ctx)
    results = []
    for n, pick in enumerate(picks, start=1):
        m = pool[int(pick["index"])]
        title = (pick.get("title") or m["text"].split(".")[0])[:80]
        dur = m["end"] - m["start"]
        clips = [PlanClip(video_id=m["video_id"], filename=m["filename"], source_start=m["start"],
                          source_end=m["end"], purpose="short", score=m["score"],
                          reason="Strongest moment")]
        # On-screen B-roll cut-aways about what is being said.
        for r in [r for r in engine.search(m["text"][:200], limit=10)
                  if r.source == "visual" and r.video_id != m["video_id"]][: max(1, int(dur // 8))]:
            clips.append(PlanClip(video_id=r.video_id, filename=r.filename,
                                  source_start=r.start_time,
                                  source_end=min(r.end_time, r.start_time + 3.0),
                                  purpose="b-roll: short", score=r.score, reason=r.reason))
        plan = EditPlan(
            title=f"Short {n}: {title}", platform=platform, target_length=f"{dur:.0f}s",
            sections=[PlanSection(type="hook", label="Short", target_start=0, target_duration=dur,
                                  clips=clips, instructions=[f"Hook text: {pick.get('hook_text') or thumbnail_words(m['text'])}"])],
            hints={"remove_silences": True, "burn_subtitles": True, "broll_ratio": 0.3,
                   "hook_text": pick.get("hook_text") or thumbnail_words(m["text"])})
        timeline = builder.build(plan, name=plan.title)
        results.append({"timeline_id": timeline.id, "title": title, "platform": platform,
                        "video": m["filename"], "start": round(m["start"], 2),
                        "end": round(m["end"], 2), "duration": round(timeline.duration, 1),
                        "score": round(m["score"] * 10), "text": m["text"][:300],
                        "why": pick.get("why", "")})
    return results
