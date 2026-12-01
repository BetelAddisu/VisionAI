"""AI Planner implementation.

Pipeline (07-ai-planner.md):
1. Story analysis -> sections (hook, setup, problem, development,
   resolution, conclusion, cta) derived from the brief/script.
2. For each section, define a clip requirement and query the search engine.
3. Grounding: only clips returned by search (real indexed footage) are used;
   unmet requirements are recorded in ``unresolved``.
4. Build a structured EditPlan, validate grounding, and store it.

When no LLM is configured, the planner uses a deterministic rule-based
strategy over the actual search results — this is real, grounded planning,
not a fake LLM response. When an LLM IS configured, it is used to refine
section labels/instructions, but clip selection is always validated against
the library.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from backend.ai import LLMProvider, ProviderUnavailable, get_llm_provider
from backend.config import Settings, get_settings
from backend.core import ProjectContext
from backend.logging import get_logger
from backend.planner.editing_rules import (
    detect_filler_phrases,
    pacing_for,
)
from backend.planner.platform_rules import normalize_platform, profile_for
from backend.planner.types import EditPlan, PlanClip, PlanSection
from backend.search import SearchEngine, SearchFilters
from backend.utils.video import parse_time_to_seconds

log = get_logger("planner")

# Story structure templates. Each section has a label and a fraction of the
# target duration. The clip requirement describes what footage to look for.
SECTION_TEMPLATES = [
    {"type": "hook", "label": "Hook", "fraction": 0.10,
     "query_hint": "{topic} introduction highlight"},
    {"type": "setup", "label": "Setup", "fraction": 0.15,
     "query_hint": "{topic} context background"},
    {"type": "problem", "label": "Problem", "fraction": 0.20,
     "query_hint": "{topic} challenge problem"},
    {"type": "development", "label": "Development", "fraction": 0.30,
     "query_hint": "{topic} process building development"},
    {"type": "resolution", "label": "Resolution", "fraction": 0.15,
     "query_hint": "{topic} result success outcome"},
    {"type": "conclusion", "label": "Conclusion", "fraction": 0.07,
     "query_hint": "{topic} conclusion summary"},
    {"type": "cta", "label": "Call to Action", "fraction": 0.03,
     "query_hint": "{topic} call action subscribe"},
]


@dataclass
class PlanInput:
    brief: str
    script: str = ""
    audience: str = ""
    platform: str = "youtube"
    target_length: str = ""   # e.g. "8 minutes" or "short"/"medium"/"long"
    style: str = ""
    # A style template (video inspiration or director preset), see creative/style.py.
    template: dict | None = None

    @property
    def topic(self) -> str:
        return (self.brief or self.script or "").strip().split("\n")[0][:80]


class AIPlanner:
    def __init__(self, ctx: ProjectContext, settings: Settings | None = None,
                 llm: LLMProvider | None = None,
                 search_engine: SearchEngine | None = None) -> None:
        self.ctx = ctx
        self.settings = settings or get_settings()
        self.llm = llm or get_llm_provider(self.settings)
        self.search = search_engine or SearchEngine(ctx, self.settings)
        # Per-instance buffer for "no footage found" notes (was class-level,
        # which leaked notes between planner instances).
        self._unresolved_buffer: list[str] = []

    def create_plan(self, plan_input: PlanInput) -> tuple[str, EditPlan]:
        """Create and store an edit plan. Returns (session_id, plan)."""
        session_id = self.ctx.repo.create_planner_session(
            project_id=self.ctx.project_id, brief=plan_input.brief,
            script=plan_input.script, audience=plan_input.audience,
            platform=plan_input.platform, target_length=plan_input.target_length,
            style=plan_input.style)
        log.info("planner session created", extra={
            "project_id": self.ctx.project_id, "session_id": session_id,
            "action": "plan", "status": "start"})

        plan_input.platform = normalize_platform(plan_input.platform)
        platform_profile = profile_for(plan_input.platform)
        tpl = plan_input.template
        if not (plan_input.target_length or "").strip():
            plan_input.target_length = (f"{float(tpl['duration']):.0f}s" if tpl and tpl.get("duration")
                                        else platform_profile["default_length"])
        if tpl:
            from backend.creative.style import apply_template_hints, pacing_from_template
            self._pace = pacing_from_template(tpl)
            self._hints = apply_template_hints(tpl)
        else:
            self._pace = pacing_for(plan_input.platform, plan_input.target_length)
            self._hints = {"remove_silences": platform_profile["aspect"] == "9:16",
                           "burn_subtitles": platform_profile["aspect"] == "9:16",
                           "broll_ratio": 0.4}
        target_seconds = min(self._target_seconds(plan_input), platform_profile["max_seconds"])
        sections = self._build_sections(plan_input, target_seconds)
        plan = EditPlan(
            title=self._title(plan_input),
            platform=plan_input.platform,
            target_length=plan_input.target_length or platform_profile["default_length"],
            sections=sections,
            hints=dict(self._hints),
        )
        if tpl:
            plan.recommendations.insert(0, f"Style: {tpl.get('name', 'template')} — {tpl.get('summary', '')}")
            for tip in (tpl.get("ai") or {}).get("how_to_recreate", [])[:5]:
                plan.recommendations.append(f"From your inspiration: {tip}")

        # Ground clip selection against the real library.
        valid_ids = {v["id"] for v in self.ctx.repo.list_videos(self.ctx.project_id)}
        unresolved = plan.validate_grounding(valid_ids)
        if unresolved:
            plan.unresolved.extend(unresolved)

        # Add deterministic recommendations.
        self._add_recommendations(plan, plan_input, platform_profile)

        # Optionally refine instructions via LLM (clip selection stays grounded).
        if self.llm.available:
            self._refine_with_llm(plan, plan_input)

        self.ctx.repo.update_planner_session(
            session_id, status="completed", plan_json=plan.to_dict())
        log.info("planner session completed", extra={
            "project_id": self.ctx.project_id, "session_id": session_id,
            "action": "plan", "status": "done",
            "sections": len(plan.sections), "clips": len(plan.all_clips())})
        return session_id, plan

    # ---- Story structure ------------------------------------------------
    def _target_seconds(self, plan_input: PlanInput) -> float:
        """Parse a target length such as "15s", "90 seconds", "8 minutes",
        "2 min 30 s", "1:30" or a bare number of seconds. Named lengths
        short/medium/long are also accepted. Defaults to ~5 minutes."""
        length = (plan_input.target_length or "").lower().strip()
        named = {"short": 60.0, "medium": 300.0, "long": 600.0}
        if length in named:
            return named[length]
        if ":" in length:
            seconds = parse_time_to_seconds(length)
            return seconds if seconds > 0 else 300.0
        total = 0.0
        matched = False
        for num, unit in re.findall(
                r"(\d+(?:\.\d+)?)\s*(h(?:ours?|rs?)?|m(?:in(?:ute)?s?)?|s(?:ec(?:ond)?s?)?)?",
                length):
            value = float(num)
            unit = unit or "s"
            if unit.startswith("h"):
                value *= 3600
            elif unit.startswith("m"):
                value *= 60
            total += value
            matched = True
        return total if matched and total > 0 else 300.0  # default ~5 min

    def _build_sections(self, plan_input: PlanInput, target_seconds: float) -> list[PlanSection]:
        sections: list[PlanSection] = []
        cursor = 0.0
        topic = self._search_topic(plan_input)
        self._used_segments: set[str] = set()
        self._used_ranges: dict[str, list[tuple[float, float]]] = {}
        pace_min, pace_max = getattr(self, "_pace", None) or pacing_for(
            plan_input.platform, plan_input.target_length)
        min_len = min(2.0, pace_max) if target_seconds < 60 else 5.0
        story = self._story_beats(plan_input.script, target_seconds, pace_max)
        if story:
            # Story mode: one section per beat of the user's story, timed by length.
            total_words = sum(len(b.split()) for b in story) or 1
            specs = []
            for i, beat in enumerate(story):
                if i == 0:
                    kind, label = "hook", "Hook"
                elif i == len(story) - 1:
                    kind, label = "conclusion", "Ending"
                else:
                    kind, label = "development", f"Beat {i}"
                specs.append((kind, label, len(beat.split()) / total_words, beat))
        elif self._template_structure(plan_input, target_seconds):
            specs = self._template_structure(plan_input, target_seconds, topic=topic)
        else:
            specs = [(t["type"], t["label"], t["fraction"], t["query_hint"].format(topic=topic))
                     for t in SECTION_TEMPLATES]
        for kind, label, fraction, query in specs:
            duration = max(min_len, target_seconds * fraction)
            clips = self._select_clips(query, duration, pace_max, topic)
            sections.append(PlanSection(
                type=kind, label=label, target_start=cursor, target_duration=duration,
                clips=clips, instructions=self._section_instructions(kind, plan_input)))
            if story:
                sections[-1].instructions.insert(0, f"Story beat: {query}")
            cursor += duration
        return sections

    def _template_structure(self, plan_input: PlanInput, target_seconds: float, topic: str = ""):
        """Sections copied from an inspiration's structure (label + share of time)."""
        tpl = plan_input.template or {}
        parts = [p for p in ((tpl.get("ai") or {}).get("structure") or [])
                 if isinstance(p, dict) and p.get("label")]
        total = float(tpl.get("duration") or 0)
        if len(parts) < 2 or total <= 0:
            return []
        specs = []
        for p in parts:
            try:
                share = max(0.03, (float(p.get("end", 0)) - float(p.get("start", 0))) / total)
            except (TypeError, ValueError):
                share = 1 / len(parts)
            label = str(p["label"])[:30]
            kind = "hook" if not specs else ("cta" if "action" in label.lower() else "development")
            query = f"{topic} {p.get('what', '')}".strip() or topic
            specs.append((kind, label, share, query))
        scale = sum(s[2] for s in specs) or 1.0
        return [(k, lbl, share / scale, q) for k, lbl, share, q in specs]

    @staticmethod
    def _story_beats(script: str, target_seconds: float, pace_max: float) -> list[str]:
        """Split a story/script into beats: sentences, merged so that no beat
        is shorter than one shot. Returns [] when there is no script."""
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", script or "") if s.strip()]
        if not sentences:
            return []
        max_beats = max(2, int(target_seconds // 2.5))  # a beat is at least ~2.5 s
        while len(sentences) > max_beats:
            # Merge the shortest adjacent pair.
            i = min(range(len(sentences) - 1),
                    key=lambda k: len(sentences[k]) + len(sentences[k + 1]))
            sentences[i:i + 2] = [sentences[i] + " " + sentences[i + 1]]
        return sentences

    # Words that describe the video request rather than its content.
    _META_WORDS = {
        "video", "videos", "promo", "promotional", "clip", "clips", "edit", "make", "create",
        "second", "seconds", "sec", "minute", "minutes", "min", "short", "long", "youtube",
        "tiktok", "instagram", "reel", "reels", "shorts", "about", "my", "for", "a", "an",
        "the", "of", "and", "with", "story", "vlog",
    }

    def _search_topic(self, plan_input: PlanInput) -> str:
        words = re.findall(r"[A-Za-z][A-Za-z'-]+", plan_input.topic)
        kept = [w for w in words if w.lower() not in self._META_WORDS]
        return " ".join(kept) or plan_input.topic

    def _select_clips(self, query: str, section_seconds: float, pace_max: float,
                      topic: str = "") -> list[PlanClip]:
        """Fill a section with real footage, never inventing any.

        Spoken clips (transcript matches) go on the main track; matching
        on-screen footage is added as B-roll cutaways over them. When nothing
        is spoken (B-roll-only libraries) the section is built from visual
        matches, each shot at most ``pace_max`` seconds for pacing.
        """
        results = self.search.search(query, limit=25)
        if not results and topic and topic != query:
            results = self.search.search(topic, limit=25)
        fresh = [r for r in results if r.segment_id not in self._used_segments]
        talk = [r for r in fresh if r.source == "transcript"]
        visual = [r for r in fresh if r.source == "visual"]
        clips: list[PlanClip] = []
        filled = 0.0

        def take(r, max_len: float, purpose: str) -> float:
            start, end = r.start_time, r.end_time
            if r.match_start is not None and end - start > max_len:
                # Too long for the slot: keep the matched words, not the padding.
                start = max(start, r.match_start - 0.3)
                end = max(start + 0.8, min(end, r.match_end + 0.3, start + max_len))
            # Never reuse the same seconds of a video (padded ranges overlap).
            for used_start, used_end in self._used_ranges.get(r.video_id, []):
                if start < used_end and end > used_start:
                    if start >= used_start:
                        start = used_end
                    else:
                        end = min(end, used_start)
            length = min(end - start, max_len)
            if length < 0.8:
                return 0.0
            self._used_segments.add(r.segment_id)
            self._used_ranges.setdefault(r.video_id, []).append((start, start + length))
            clips.append(PlanClip(
                video_id=r.video_id, filename=r.filename, source_start=start,
                source_end=start + length, purpose=purpose, score=r.score,
                reason=r.reason))
            return length

        for r in talk:
            if filled >= section_seconds - 0.5:
                break
            filled += take(r, section_seconds - filled, query)
        if talk and clips:
            # Cutaways over the talking: how many follows the style (B-roll ratio).
            ratio = float(getattr(self, "_hints", {}).get("broll_ratio", 0.4))
            for r in visual[: max(1, round(filled * ratio / max(pace_max, 1.0)))]:
                take(r, min(pace_max, filled), f"b-roll: {query}")
        else:
            shot_max = min(pace_max, 5.0)  # silent B-roll shots stay short
            for r in visual:
                if filled >= section_seconds - 0.5:
                    break
                filled += take(r, min(shot_max, section_seconds - filled), query)
        if not clips:
            # Fall back to the best unused B-roll (real footage, flagged), so a
            # short-form edit is not left with holes.
            for seg in self._filler_segments():
                if filled >= section_seconds - 0.5:
                    break
                length = min(seg["end_time"] - seg["start_time"], pace_max, 5.0,
                             section_seconds - filled)
                if length < 0.8:
                    continue
                if any(seg["start_time"] < ue and seg["start_time"] + length > us
                       for us, ue in self._used_ranges.get(seg["video_id"], [])):
                    continue
                self._used_segments.add(seg["id"])
                self._used_ranges.setdefault(seg["video_id"], []).append(
                    (seg["start_time"], seg["start_time"] + length))
                clips.append(PlanClip(
                    video_id=seg["video_id"], filename=seg["filename"],
                    source_start=seg["start_time"], source_end=seg["start_time"] + length,
                    purpose=query, score=0.0,
                    reason="Filler B-roll: no direct match for this part"))
                filled += length
            if clips:
                self._note_unresolved(f"Used filler B-roll (no direct match) for: {query}")
        if not clips:
            # Record unmet requirement instead of inventing footage.
            self._note_unresolved(f"No footage found for: {query}")
        return clips

    def _filler_segments(self) -> list[dict]:
        rows = self.ctx.repo.query_all(
            """SELECT vs.id, vs.video_id, vs.start_time, vs.end_time, v.filename,
                      vs.broll_score, vs.sharpness
               FROM visual_segments vs JOIN videos v ON v.id = vs.video_id
               WHERE v.project_id = ? AND v.available = 1
               ORDER BY (vs.broll_score + vs.sharpness) DESC;""", (self.ctx.project_id,))
        return [dict(r) for r in rows if r["id"] not in self._used_segments]

    def _note_unresolved(self, message: str) -> None:
        # Stored on the plan after sections are built.
        self._unresolved_buffer.append(message)

    def _section_instructions(self, section_type: str, plan_input: PlanInput) -> list[str]:
        pace_min, pace_max = getattr(self, "_pace", None) or pacing_for(
            plan_input.platform, plan_input.target_length)
        instr: list[str] = []
        if section_type == "hook":
            instr.append("Fast cut, capture attention in first seconds")
            instr.append("Subtitle emphasis on key phrase")
        if section_type in ("setup", "development"):
            instr.append(f"Visual change every {pace_min:.0f}-{pace_max:.0f}s")
            instr.append("Insert B-roll over talking head where relevant")
        if section_type == "problem":
            instr.append("Tighten pacing to heighten tension")
        if section_type == "resolution":
            instr.append("Slow slightly, show result")
        if section_type == "cta":
            instr.append("Clear on-screen call to action")
        return instr

    def _title(self, plan_input: PlanInput) -> str:
        topic = plan_input.topic
        return topic[:60] if topic else "Untitled Edit"

    def _add_recommendations(self, plan: EditPlan, plan_input: PlanInput,
                             platform_profile: dict) -> None:
        # Move buffered unresolved notes onto the plan.
        plan.unresolved.extend(self._unresolved_buffer)
        self._unresolved_buffer.clear()

        # Silence / filler detection across selected clips' transcripts.
        for clip in plan.all_clips():
            segs = self.ctx.repo.query_all(
                """SELECT text FROM transcript_segments
                   WHERE video_id = ? AND start_time >= ? AND end_time <= ?;""",
                (clip.video_id, clip.source_start, clip.source_end))
            for seg in segs:
                fillers = detect_filler_phrases(seg["text"])
                if fillers:
                    plan.recommendations.append(
                        f"Remove filler words ({', '.join(fillers[:3])}) in {clip.filename}")

        plan.color_recommendation = self._recommend_color(plan, plan_input)
        plan.hints["grade"] = {k: v for k, v in plan.color_recommendation.items()
                               if k not in ("reasons", "source", "recommendation", "style")}
        plan.music_recommendation = {
            "music_style": "ambient" if plan_input.platform == "youtube" else "energetic",
            "energy": "medium",
            "ducking": "reduce music during voice by -8 dB",
        }
        plan.recommendations.append(
            "Target visual change interval: "
            f"{getattr(self, '_pace', None) or pacing_for(plan_input.platform, plan_input.target_length)}")
        plan.recommendations.append(
            f"Subtitle style: {platform_profile['subtitle_style']}")

    def _recommend_color(self, plan: EditPlan, plan_input: PlanInput) -> dict:
        """Colour grade suggestion from the chosen clips, story, style and platform."""
        from backend.creative.color import clip_stats, describe, recommend_grade
        stats = {}
        for i, clip in enumerate(plan.all_clips()[:8]):
            video = self.ctx.repo.get_video(clip.video_id)
            if video:
                try:
                    stats[str(i)] = clip_stats(video["path"], (clip.source_start + clip.source_end) / 2)
                except Exception:  # noqa: BLE001 - colour advice must never break planning
                    stats[str(i)] = None
        rec = recommend_grade(stats, platform=plan_input.platform,
                              text=f"{plan_input.brief} {plan_input.script} {plan_input.style}",
                              style=plan_input.template)
        rec["recommendation"] = describe(rec)
        rec["style"] = plan_input.style or (plan_input.template or {}).get("name", "auto")
        return rec

    # ---- LLM refinement (optional) -------------------------------------
    def _refine_with_llm(self, plan: EditPlan, plan_input: PlanInput) -> None:
        system = (
            "You are a professional video editing assistant. Refine the section "
            "instructions for an editing plan. Respond ONLY with JSON: "
            '{"sections":[{"type":..., "instructions":[...]}]}. '
            "Do not invent footage or clip references."
        )
        user = json.dumps({
            "topic": plan_input.topic,
            "platform": plan_input.platform,
            "sections": [{"type": s.type, "label": s.label} for s in plan.sections],
        })
        try:
            resp = self.llm.generate(system, user, max_tokens=1024, temperature=0.2)
        except ProviderUnavailable:
            return
        if not resp.valid or not resp.text:
            return
        try:
            data = json.loads(resp.text)
        except json.JSONDecodeError:
            log.warning("LLM returned non-JSON, keeping deterministic instructions")
            return
        for section_data in data.get("sections", []):
            for section in plan.sections:
                if section.type == section_data.get("type"):
                    extra = section_data.get("instructions", [])
                    if isinstance(extra, list):
                        for instr in extra:
                            if isinstance(instr, str) and instr not in section.instructions:
                                section.instructions.append(instr)
