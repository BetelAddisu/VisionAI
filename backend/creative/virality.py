"""Virality estimate for a story (before filming/editing) and for an edit.

Honest by design: nobody can predict a hit. This scores the things that
platform research and creators consistently tie to retention — a fast hook,
curiosity, emotion, clarity, specificity, a payoff, and length/pacing that
fit the platform — and explains every point with a concrete fix.

* Rule-based checks always run (offline, explainable, repeatable).
* If a free AI key is set (Gemini / Groq), the AI reviews the story against
  the same rubric and adds better hooks, titles and hashtags. The final score
  blends both; the parts are shown separately.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from backend.logging import get_logger
from backend.planner.platform_rules import normalize_platform, profile_for

log = get_logger("virality")

WORDS_PER_SECOND = 2.5  # typical voice-over speed

CURIOSITY = {"secret", "secrets", "why", "how", "never", "nobody", "mistake", "mistakes",
             "truth", "hidden", "stop", "wrong", "actually", "finally", "until", "but",
             "surprising", "shocking", "what happened", "this is why", "here's", "revealed",
             "nobody tells", "don't", "dont", "before you", "the real", "?"}
EMOTION = {"love", "hate", "scared", "afraid", "amazing", "crazy", "insane", "beautiful",
           "heartbreaking", "funny", "laugh", "cry", "cried", "angry", "proud", "happy", "sad",
           "shocked", "excited", "terrified", "incredible", "unbelievable", "worst", "best",
           "lost", "won", "dream", "fear", "hope", "struggle", "pain", "joy", "wow"}
PAYOFF = {"so", "finally", "result", "now", "that's why", "lesson", "learned", "turns out",
          "in the end", "follow", "subscribe", "comment", "share", "try", "visit", "save",
          "link", "watch", "part 2", "tell me"}
YOU_WORDS = {"you", "your", "you're", "youre", "yourself"}


@dataclass
class Criterion:
    key: str
    label: str
    score: float          # 0-10
    weight: float
    finding: str
    tip: str = ""


@dataclass
class ViralityReport:
    kind: str                         # story | edit
    platform: str
    score: int                        # 0-100 final
    rule_score: int
    ai_score: int | None = None
    verdict: str = ""
    criteria: list[Criterion] = field(default_factory=list)
    ai: dict = field(default_factory=dict)   # hooks, titles, hashtags, strengths...
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["criteria"] = [asdict(c) for c in self.criteria]
        return d


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9']+", (text or "").lower())


def _has_any(text: str, vocab: set[str]) -> list[str]:
    low = (text or "").lower()
    words = set(_words(low))
    found = [v for v in vocab if (" " in v or v == "?") and v in low]
    found += [v for v in vocab if " " not in v and v != "?" and v in words]
    return sorted(set(found))


def _verdict(score: int) -> str:
    if score >= 80:
        return "Strong — ready to make"
    if score >= 65:
        return "Good — a few fixes will make it stronger"
    if score >= 45:
        return "Average — the hook and payoff need work"
    return "Weak — rework the idea before filming"


def _blend(rule: float, ai: float | None) -> int:
    return int(round(rule if ai is None else 0.5 * rule + 0.5 * ai))


def _weighted(criteria: list[Criterion]) -> float:
    total_w = sum(c.weight for c in criteria) or 1.0
    return 10.0 * sum(c.score * c.weight for c in criteria) / total_w


# ---- Story ---------------------------------------------------------------
def rule_story_criteria(story: str, platform: str) -> list[Criterion]:
    profile = profile_for(platform)
    short_form = profile["aspect"] == "9:16"
    sents = _sentences(story)
    words = _words(story)
    crit: list[Criterion] = []
    first = sents[0] if sents else ""
    fw = _words(first)

    # Hook
    hook = 4.0
    hook_hits = _has_any(first, CURIOSITY | EMOTION)
    if hook_hits:
        hook += 2.5
    if set(fw) & YOU_WORDS:
        hook += 1.0
    if re.search(r"\d", first):
        hook += 1.0
    limit = 12 if short_form else 20
    if 0 < len(fw) <= limit:
        hook += 1.5
    elif len(fw) > limit * 1.5:
        hook -= 2.0
    hook = max(0.0, min(10.0, hook))
    crit.append(Criterion(
        "hook", "Hook (first line)", hook, 3.0,
        f'First line has {len(fw)} words' + (f"; strong words: {', '.join(hook_hits[:4])}" if hook_hits else "; no curiosity or emotion words"),
        "" if hook >= 8 else (f"Open with a question, a bold claim or a surprising number in under {limit} words "
                              "(e.g. 'Nobody tells you this about…', 'I tried X for 30 days…')."),
    ))

    # Curiosity
    cur_hits = _has_any(story, CURIOSITY)
    cur = min(10.0, 3.0 + 1.5 * len(cur_hits))
    crit.append(Criterion("curiosity", "Curiosity / open loop", cur, 2.0,
                          f"Curiosity cues: {', '.join(cur_hits[:6]) or 'none'}",
                          "" if cur >= 7 else "Tease the outcome early and reveal it near the end, so people stay to find out."))

    # Emotion
    emo_hits = _has_any(story, EMOTION)
    emo = min(10.0, 3.0 + 1.5 * len(emo_hits))
    crit.append(Criterion("emotion", "Emotion", emo, 2.0,
                          f"Emotion words: {', '.join(emo_hits[:6]) or 'none'}",
                          "" if emo >= 7 else "Say how it felt — fear, joy, surprise, struggle. Feelings drive shares and comments."))

    # Clarity
    avg = (len(words) / len(sents)) if sents else 0
    clarity = 10.0 if 0 < avg <= 14 else (7.0 if avg <= 20 else (4.0 if avg <= 28 else 2.0))
    if not sents:
        clarity = 0.0
    crit.append(Criterion("clarity", "Clarity", clarity, 1.5,
                          f"Average sentence: {avg:.0f} words",
                          "" if clarity >= 7 else "Use shorter sentences — one idea per line, like you'd say it out loud."))

    # Specificity
    numbers = len(re.findall(r"\d+", story))
    caps = len(re.findall(r"(?<!^)(?<![.!?]\s)\b[A-Z][a-z]{2,}", story))
    spec = min(10.0, 4.0 + 1.5 * numbers + 0.5 * caps)
    crit.append(Criterion("specificity", "Specific details", spec, 1.0,
                          f"{numbers} numbers, {caps} names/places",
                          "" if spec >= 7 else "Add concrete details: numbers, names, places, prices, times."))

    # Payoff
    last = sents[-1] if sents else ""
    pay_hits = _has_any(last, PAYOFF)
    payoff = 7.5 if pay_hits else 4.0
    if len(sents) >= 3:
        payoff += 1.0
    crit.append(Criterion("payoff", "Payoff & call to action", min(10.0, payoff), 1.5,
                          f"Ending: {'has ' + ', '.join(pay_hits[:3]) if pay_hits else 'no clear payoff or call to action'}",
                          "" if payoff >= 7 else "End with the result/lesson and one clear ask (follow for part 2, comment, visit)."))

    # Length fit
    seconds = len(words) / WORDS_PER_SECOND
    lo, hi = profile["sweet_spot"]
    if lo <= seconds <= hi:
        fit, msg = 10.0, "fits the platform sweet spot"
    elif seconds < lo:
        fit, msg = (7.0 if seconds >= lo * 0.5 else 4.0), "shorter than usual (fine if visuals carry it)"
    else:
        over = seconds / hi
        fit, msg = (6.0 if over <= 1.5 else 3.0), "longer than the sweet spot — cut to the strongest moments"
    crit.append(Criterion("length", "Length for platform", fit, 1.0,
                          f"~{seconds:.0f} s of voice-over vs {lo}-{hi} s ideal for {profile['label']}: {msg}",
                          "" if fit >= 8 else f"Aim for {lo}-{hi} s on {profile['label']}."))
    return crit


AI_STORY_PROMPT = """You are a short-form and YouTube growth strategist. Evaluate this video idea
for {platform_label} honestly (do not flatter). Score each criterion 0-10:
hook, curiosity, emotion, clarity, specificity, payoff, length, originality, shareability.
Return ONLY JSON:
{{"scores": {{"hook": n, "curiosity": n, "emotion": n, "clarity": n, "specificity": n,
  "payoff": n, "length": n, "originality": n, "shareability": n}},
 "strengths": ["..."], "weaknesses": ["..."],
 "better_hooks": ["3 alternative opening lines, each under 15 words"],
 "titles": ["5 titles/captions for {platform_label}, max {title_ideal} characters"],
 "hashtags": ["{h_lo}-{h_hi} relevant hashtags without spaces"],
 "thumbnail_text": ["3 options, 2-4 words each, for the thumbnail"],
 "shot_ideas": ["3-5 B-roll shots that would make this more engaging"],
 "one_line_summary": "..."}}

Brief: {brief}
Story / script:
{story}"""


def analyze_story(story: str, *, brief: str = "", platform: str = "tiktok",
                  llm=None) -> ViralityReport:
    platform = normalize_platform(platform)
    profile = profile_for(platform)
    criteria = rule_story_criteria(story or brief, platform)
    rule = _weighted(criteria)
    report = ViralityReport(kind="story", platform=platform, score=0, rule_score=int(round(rule)),
                            criteria=criteria)
    ai_score = None
    if llm is not None and getattr(llm, "available", False):
        prompt = AI_STORY_PROMPT.format(
            platform_label=profile["label"], title_ideal=profile["title_ideal"],
            h_lo=profile["hashtags"][0], h_hi=max(profile["hashtags"][1], 1),
            brief=brief or "(none)", story=story or brief)
        try:
            resp = llm.generate("You evaluate video ideas. Respond ONLY with JSON.", prompt,
                                max_tokens=2048, temperature=0.4)
            if resp.valid and resp.text:
                from backend.ai.gemini import extract_json
                data = extract_json(resp.text)
                scores = {k: float(v) for k, v in (data.get("scores") or {}).items()
                          if isinstance(v, (int, float))}
                if scores:
                    ai_score = 10.0 * sum(scores.values()) / len(scores)
                report.ai = {}
                for k in ("strengths", "weaknesses", "better_hooks", "titles", "hashtags",
                          "thumbnail_text", "shot_ideas"):
                    v = data.get(k)
                    v = [v] if isinstance(v, str) else v
                    if isinstance(v, list) and v:
                        report.ai[k] = [str(x) for x in v if isinstance(x, (str, int, float))]
                if isinstance(data.get("one_line_summary"), str):
                    report.ai["one_line_summary"] = data["one_line_summary"]
                report.ai["scores"] = scores
                report.ai["engine"] = llm.model_version
            else:
                report.notes.append(f"AI review unavailable: {resp.error[:200]}")
        except (ValueError, json.JSONDecodeError) as exc:
            report.notes.append(f"AI review could not be read: {exc}")
        except Exception as exc:  # noqa: BLE001
            report.notes.append(f"AI review failed: {str(exc)[:200]}")
    else:
        report.notes.append("Add a free Gemini or Groq key in Settings for an AI review, "
                            "better hooks, titles and hashtags.")
    if "titles" not in report.ai:
        report.ai["titles"] = offline_titles(story or brief, profile)
    if "thumbnail_text" not in report.ai:
        report.ai["thumbnail_text"] = [thumbnail_words(story or brief)]
    report.ai_score = None if ai_score is None else int(round(ai_score))
    report.score = _blend(rule, ai_score)
    report.verdict = _verdict(report.score)
    report.notes.append("This is an estimate from known retention patterns, not a guarantee.")
    return report


STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are",
        "was", "i", "my", "we", "our", "it", "this", "that", "at", "by", "be", "you", "your",
        "how", "what", "why", "so", "but", "then", "just", "very", "from", "will", "today",
        "here", "there", "let", "lets", "going", "really", "some", "about", "into", "they",
        "them", "their", "have", "has", "had", "were", "been", "being", "also", "more",
        "most", "much", "make", "makes", "made", "one", "get", "got", "like", "now", "us"}


def thumbnail_words(text: str, max_words: int = 4) -> str:
    """2-4 punchy words for a thumbnail, offline. Numbers keep their noun
    ("30 DAYS") and go first, because numbers attract clicks."""
    first = _sentences(text)[0] if _sentences(text) else (text or "")
    raw = re.findall(r"[A-Za-z0-9$%']+", first)
    tokens, i = [], 0
    while i < len(raw):
        w = raw[i]
        if (re.search(r"\d", w) and i + 1 < len(raw) and not re.search(r"\d", raw[i + 1])
                and raw[i + 1].lower() not in STOP):
            tokens.append((w + " " + raw[i + 1], True))
            i += 2
            continue
        if w.lower() not in STOP:
            tokens.append((w, bool(re.search(r"\d", w))))
        i += 1
    numeric = [t for t, is_num in tokens if is_num]
    others = [t for t, is_num in tokens if not is_num]
    picked: list[str] = []
    for t in numeric[:1] + others:
        if sum(len(x.split()) for x in picked) + len(t.split()) > max_words + 1:
            break
        picked.append(t)
        if len(picked) >= max_words:
            break
    return " ".join(picked).upper() or "WATCH THIS"


def offline_titles(text: str, profile: dict) -> list[str]:
    first = _sentences(text)[0] if _sentences(text) else (text or "My video")
    core = first.rstrip(".!?")
    key = thumbnail_words(text, 3).title()
    ideas = [core, f"{key}: what nobody tells you", f"I tried {key.lower()} — here's what happened",
             f"The truth about {key.lower()}"]
    return [t[: profile["title_ideal"]] for t in ideas]


# ---- Edit (timeline) -------------------------------------------------------
def analyze_edit(timeline, ctx=None) -> ViralityReport:
    """Measure an edit against the platform: hook speed, pacing, length, captions."""
    platform = normalize_platform(timeline.platform)
    profile = profile_for(platform)
    main = timeline.clips_on("V1")
    cuts = sorted({round(c.timeline_start, 2) for c in timeline.clips if c.timeline_start > 0.05})
    duration = timeline.duration
    crit: list[Criterion] = []
    lo_c, hi_c = profile["shot_change"]

    # Hook speed: first visual change / speech within hook window
    first_change = cuts[0] if cuts else duration
    hook_window = profile["hook_seconds"] if profile["hook_seconds"] < 10 else 8
    first_sub = min((float(s["start"]) for s in timeline.subtitles), default=None)
    hook = 10.0 if first_change <= hook_window else (6.0 if first_change <= hook_window * 2 else 3.0)
    if first_sub is not None and first_sub <= 1.0:
        hook = min(10.0, hook + 1.0)
    crit.append(Criterion("hook", "Hook speed", hook, 3.0,
                          f"First cut at {first_change:.1f} s" + (f", first words at {first_sub:.1f} s" if first_sub is not None else ", no speech"),
                          "" if hook >= 8 else f"Change the picture or start talking within {hook_window} s."))

    # Pacing
    events = [0.0] + cuts + [duration]
    shots = [b - a for a, b in zip(events, events[1:]) if b - a > 0.05]
    avg = sum(shots) / len(shots) if shots else duration
    longest = max(shots) if shots else duration
    pace = 10.0 if lo_c <= avg <= hi_c else (7.0 if avg < lo_c else (5.0 if avg <= hi_c * 1.6 else 2.5))
    crit.append(Criterion("pacing", "Pacing", pace, 2.0,
                          f"Average shot {avg:.1f} s (ideal {lo_c}-{hi_c} s), longest {longest:.1f} s",
                          "" if pace >= 8 else ("Add cuts or B-roll so the picture changes more often." if avg > hi_c else "Let key moments breathe a little longer.")))

    # Length
    lo, hi = profile["sweet_spot"]
    fit = 10.0 if lo <= duration <= hi else (6.0 if duration < lo else (5.0 if duration <= hi * 1.5 else 2.0))
    if duration > profile["max_seconds"]:
        fit = 0.0
    crit.append(Criterion("length", "Length", fit, 1.5,
                          f"{duration:.1f} s (ideal {lo}-{hi} s for {profile['label']}, max {profile['max_seconds']} s)",
                          "" if fit >= 8 else f"Aim for {lo}-{hi} s."))

    # Captions
    covered = sum(float(s["end"]) - float(s["start"]) for s in timeline.subtitles)
    has_speech = bool(timeline.subtitles)
    vertical = profile["aspect"] == "9:16"
    if has_speech:
        cap = 10.0 if covered >= 0.5 * duration or not vertical else 6.0
        finding = f"Subtitles cover {covered:.0f} of {duration:.0f} s"
        tip = "" if cap >= 8 else "Burn in captions — most short-form is watched on mute."
    else:
        cap = 7.0
        finding = "No speech; add on-screen text to tell the story"
        tip = "Add 1-3 text overlays (hook line, key moment, call to action)."
    crit.append(Criterion("captions", "Captions / on-screen text", cap, 1.0, finding, tip))

    # Visual variety
    sources = {c.video_id for c in timeline.clips}
    broll = len([c for c in timeline.clips if c.track != "V1"])
    variety = min(10.0, 3.0 + 1.5 * len(sources) + 1.0 * broll)
    crit.append(Criterion("variety", "Visual variety", variety, 1.0,
                          f"{len(sources)} different source clips, {broll} B-roll cutaways",
                          "" if variety >= 7 else "Mix angles and B-roll; avoid one static shot."))

    # Ending
    ends_cta = any(m.get("name", "").lower() in ("call to action", "ending", "conclusion")
                   for m in timeline.markers)
    crit.append(Criterion("ending", "Ending", 8.0 if ends_cta else 5.0, 0.5,
                          "Has a closing section" if ends_cta else "No clear ending section",
                          "" if ends_cta else "End on the payoff and one clear call to action."))

    rule = _weighted(crit)
    report = ViralityReport(kind="edit", platform=platform, score=int(round(rule)),
                            rule_score=int(round(rule)), criteria=crit)
    report.verdict = _verdict(report.score)
    if not main:
        report.notes.append("The timeline is empty.")
    report.notes.append("Measured from the timeline itself; real results depend on the idea, "
                        "the thumbnail/title and the audience.")
    return report
