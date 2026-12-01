"""Publishing kit: chapters, titles, description and hashtags for an edit.

YouTube chapter rules (YouTube Help): the first chapter starts at 0:00, there
are at least 3 chapters, and each is at least 10 seconds long.
"""
from __future__ import annotations

import re
from collections import Counter

from backend.creative.virality import STOP, offline_titles
from backend.logging import get_logger
from backend.planner.platform_rules import normalize_platform, profile_for

log = get_logger("publish")


def _ts(seconds: float) -> str:
    seconds = int(seconds)
    h, m, s = seconds // 3600, (seconds % 3600) // 60, seconds % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def timeline_text(ctx, timeline) -> list[tuple[float, str]]:
    """(timeline time, spoken text) for the main track, in order."""
    out, seen = [], set()
    for clip in timeline.clips_on("V1"):
        rows = ctx.repo.query_all(
            """SELECT start_time, text FROM transcript_segments WHERE video_id = ?
               AND start_time < ? AND end_time > ? ORDER BY start_time;""",
            (clip.video_id, clip.source_end, clip.source_start))
        for r in rows:
            if (clip.video_id, r["start_time"]) in seen:
                continue  # same sentence split by a removed pause
            seen.add((clip.video_id, r["start_time"]))
            out.append((clip.timeline_start + max(0.0, r["start_time"] - clip.source_start), r["text"]))
    return out


def youtube_chapters(timeline, spoken: list[tuple[float, str]]) -> list[dict]:
    duration = timeline.duration
    marks = sorted({round(float(m.get("start", 0)), 1): m.get("name", "")
                    for m in timeline.markers}.items())
    chapters = []
    for t, name in marks:
        if chapters and t - chapters[-1]["start"] < 10:
            continue  # YouTube needs >= 10 s per chapter
        chapters.append({"start": 0.0 if not chapters else t, "title": name or "Part"})
    if chapters and duration - chapters[-1]["start"] < 10 and len(chapters) > 1:
        chapters.pop()
    if len(chapters) < 3:
        return []
    generic = {"Hook", "Setup", "Problem", "Development", "Resolution", "Conclusion",
               "Call to Action", "Ending", "Part", "Short"}
    for ch in chapters:  # replace generic section names with the first spoken words
        words = [txt for t, txt in spoken if ch["start"] <= t < ch["start"] + 10]
        if words and (ch["title"] in generic or ch["title"].startswith("Beat ")):
            first = re.sub(r"\s+", " ", words[0]).strip().rstrip(".!?")
            ch["title"] = (first[:45] + "…") if len(first) > 45 else first
        ch["time"] = _ts(ch["start"])
    return chapters


def offline_hashtags(text: str, n: int = 5) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z']{3,}", text)]
    common = [w for w, _ in Counter(w for w in words if w not in STOP).most_common(n)]
    return ["#" + w.replace("'", "") for w in common]


PUBLISH_PROMPT = """Write publishing text for this {platform} video. Be specific to the content,
no clickbait lies. Return ONLY JSON:
{{"titles": ["5 options, max {title_max} chars"], "description": "first 2 lines hook the viewer,
then a short summary{chapters_hint}", "hashtags": ["{h_lo}-{h_hi} hashtags"],
"pinned_comment": "a question that invites comments"}}

Title idea: {title}
What is said:
{text}"""


def build_publish_kit(ctx, timeline, llm=None) -> dict:
    platform = normalize_platform(timeline.platform)
    profile = profile_for(platform)
    spoken = timeline_text(ctx, timeline)
    text = " ".join(t for _, t in spoken)
    chapters = youtube_chapters(timeline, spoken) if platform == "youtube" else []
    chapter_block = "\n".join(f"{c['time']} {c['title']}" for c in chapters)
    kit = {"platform": platform, "chapters": chapters, "titles": [], "description": "",
           "hashtags": [], "pinned_comment": "", "engine": "offline", "notes": []}
    if llm is not None and getattr(llm, "available", False) and text:
        try:
            resp = llm.generate(
                "You write video titles and descriptions. Respond ONLY with JSON.",
                PUBLISH_PROMPT.format(platform=profile["label"],
                                      title_max=min(profile["title_max"], 100),
                                      chapters_hint=" (chapters are added separately)" if chapters else "",
                                      h_lo=profile["hashtags"][0], h_hi=max(1, profile["hashtags"][1]),
                                      title=timeline.name, text=text[:6000]),
                max_tokens=1500, temperature=0.5)
            if resp.valid and resp.text:
                from backend.ai.gemini import extract_json
                data = extract_json(resp.text)
                for k in ("titles", "hashtags"):
                    v = data.get(k)
                    if isinstance(v, str):
                        v = [x.strip() for x in v.replace(",", " ").split() if x.strip()] \
                            if k == "hashtags" else [v]
                    if isinstance(v, list):
                        kit[k] = [str(x) for x in v if isinstance(x, (str, int, float))]
                for k in ("description", "pinned_comment"):
                    if isinstance(data.get(k), str):
                        kit[k] = data[k]
                kit["engine"] = llm.model_version
        except Exception as exc:  # noqa: BLE001
            kit["notes"].append(f"AI text failed, using offline suggestions: {str(exc)[:150]}")
    source = text or timeline.name
    if not kit["titles"]:
        kit["titles"] = offline_titles(source, profile)
    if not kit["hashtags"]:
        kit["hashtags"] = offline_hashtags(source, max(3, profile["hashtags"][1]))
    if not kit["description"]:
        first = re.split(r"(?<=[.!?])\s+", source.strip())[:2]
        kit["description"] = " ".join(first)
    if chapter_block:
        kit["description"] = f"{kit['description']}\n\nChapters:\n{chapter_block}"
    if not kit["pinned_comment"]:
        kit["pinned_comment"] = "What would you like to see next? Tell me in the comments!"
    if platform == "youtube" and not chapters:
        kit["notes"].append("No chapters: YouTube needs at least 3 parts of 10 s or more.")
    return kit
