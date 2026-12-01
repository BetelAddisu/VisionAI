"""Virality estimate and thumbnail helpers."""
from __future__ import annotations

import json

import cv2
import numpy as np

from backend.ai.base import LLMResponse
from backend.creative.thumbnails import analyze_inspo, compose
from backend.creative.virality import analyze_edit, analyze_story, thumbnail_words
from backend.timeline.models import Timeline, TimelineClip

WEAK = ("This video is about our coffee shop which is located downtown and we sell coffee "
        "and also some pastries and we have been open for a while now.")
STRONG = ("Nobody tells you why your coffee tastes bitter. I wasted 3 years and 2000 dollars "
          "learning this. The secret is the water temperature, not the beans. At 92 degrees "
          "everything changed and I cried tasting it. Follow for part 2.")


def test_story_score_separates_weak_and_strong():
    weak = analyze_story(WEAK, platform="tiktok")
    strong = analyze_story(STRONG, platform="tiktok")
    assert strong.score >= weak.score + 25
    assert weak.ai_score is None and weak.ai["titles"]
    hook = next(c for c in weak.criteria if c.key == "hook")
    assert hook.tip  # every weak point comes with a concrete fix


class FakeLLM:
    available = True
    model_version = "fake-llm"

    def generate(self, system, user, **kw):
        return LLMResponse(text=json.dumps({
            "scores": {"hook": 9, "curiosity": 8, "emotion": 8, "clarity": 9, "specificity": 7,
                       "payoff": 8, "length": 9, "originality": 6, "shareability": 8},
            "better_hooks": ["Your coffee is bitter for one reason."],
            "titles": ["Why your coffee tastes bitter"], "hashtags": ["#coffee"],
            "thumbnail_text": ["BITTER?"]}))


def test_story_ai_review_is_blended():
    report = analyze_story(STRONG, platform="youtube_shorts", llm=FakeLLM())
    assert report.ai_score == 80
    assert report.score == round(0.5 * report.rule_score + 0.5 * 80)
    assert report.ai["better_hooks"] and report.ai["engine"] == "fake-llm"


def test_edit_analysis_measures_pacing():
    clips = [TimelineClip(id=str(i), video_id="v", filename="f.mp4", source_path="/x",
                          track="V1", source_start=0, source_end=2, timeline_start=2 * i,
                          timeline_end=2 * i + 2) for i in range(10)]
    tl = Timeline(id="t", name="t", clips=clips, platform="tiktok",
                  subtitles=[{"start": 0.2, "end": 19, "text": "hi"}],
                  markers=[{"start": 18, "name": "Ending"}])
    report = analyze_edit(tl)
    by = {c.key: c for c in report.criteria}
    assert by["hook"].score == 10 and by["pacing"].score >= 7 and by["length"].score == 10
    slow = Timeline(id="t2", name="t", platform="tiktok", clips=[TimelineClip(
        id="a", video_id="v", filename="f", source_path="/x", track="V1", source_start=0,
        source_end=40, timeline_start=0, timeline_end=40)])
    assert analyze_edit(slow).score < report.score


def test_thumbnail_words():
    assert thumbnail_words("I tried space coffee for 30 days").startswith("30 DAYS")
    assert thumbnail_words("") == "WATCH THIS"


def test_inspo_analysis_and_compose(tmp_path):
    img = np.full((360, 640, 3), (20, 20, 200), np.uint8)
    cv2.rectangle(img, (400, 50), (600, 300), (0, 255, 255), -1)
    path = tmp_path / "inspo.png"
    cv2.imwrite(str(path), img)
    style = analyze_inspo(path)
    assert style["palette"] and style["accent_color"].startswith("#")
    frame = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    out, meta = compose(frame, "big news today", style, (1280, 720), "text_left")
    assert out.size == (1280, 720) and meta["layout"] == "text_left"
    out_v, _ = compose(frame, "big news", style, (1080, 1920))
    assert out_v.size == (1080, 1920)
