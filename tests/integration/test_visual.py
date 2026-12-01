"""Visual understanding: footage without speech becomes searchable/plannable.

Uses stub vision/CLIP models (no network, no model download) that "see" the
dominant colour of each keyframe.
"""
from __future__ import annotations

import shutil
import subprocess

import cv2
import numpy as np
import pytest

from backend.ai.base import VisionDescription, VisionProvider
from backend.ai.http import QuotaExceeded
from backend.indexing import VideoIndexer
from backend.pipeline import AnalysisPipeline
from backend.planner import AIPlanner, PlanInput
from backend.search import SearchEngine
from backend.timeline import TimelineBuilder

COLORS = {"red": 0, "green": 1, "blue": 2}


def _silent_clip(path, color: str, duration: int = 4) -> None:
    subprocess.run([shutil.which("ffmpeg"), "-y", "-f", "lavfi", "-i",
                    f"color=c={color}:s=320x240:d={duration}:r=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
                   capture_output=True, check=True, timeout=60)


def _dominant(path) -> str:
    b, g, r = cv2.imread(str(path)).reshape(-1, 3).mean(axis=0)
    return ["blue", "green", "red"][int(np.argmax([b, g, r]))]


class StubClip:
    """Pretends to be CLIP: one dimension per colour."""
    available = True
    downloaded = True

    def embed_images(self, paths):
        out = np.zeros((len(paths), 3), dtype=np.float32)
        for i, p in enumerate(paths):
            out[i, COLORS[_dominant(p)]] = 1.0
        return out

    def embed_texts(self, texts):
        out = np.full((len(texts), 3), 0.01, dtype=np.float32)
        for i, t in enumerate(texts):
            for name, idx in COLORS.items():
                if name in t.lower():
                    out[i, idx] = 1.0
        return out / np.linalg.norm(out, axis=1, keepdims=True)

    def tag_images(self, vectors):
        return [{"setting": [("a park", 0.9)], "subject": [("a car", 0.6)],
                 "shot": [("a wide shot", 0.8)], "time": [("daytime", 0.9)],
                 "mood": [("calm and peaceful", 0.7)]} for _ in vectors]


class StubVision(VisionProvider):
    batch_size = 8

    def __init__(self, fail: bool = False):
        self.calls = 0
        self.fail = fail

    @property
    def available(self):
        return True

    @property
    def model_version(self):
        return "stub-vision"

    def describe_frame(self, image_path):
        return self.describe_frames([image_path])[0]

    def describe_frames(self, paths):
        self.calls += 1
        if self.fail:
            raise QuotaExceeded("free tier used up")
        return [VisionDescription(description=f"a plain {_dominant(p)} wall",
                                  objects=[_dominant(p), "wall"], broll_score=0.8,
                                  source="stub-vision") for p in paths]


@pytest.fixture
def silent_project(project_manager, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not available")
    media = tmp_path / "broll"
    media.mkdir()
    _silent_clip(media / "red_clip.mp4", "red")
    _silent_clip(media / "blue_clip.mp4", "blue")
    ctx = project_manager.create_project(name="B-roll", folder_path=str(media))
    VideoIndexer(ctx).index_project(generate_thumbnails=False)
    return ctx


def _analyze(ctx, settings, vision, clip, force=False):
    pipe = AnalysisPipeline(ctx, settings=settings, vision=vision, clip=clip)
    for v in ctx.repo.list_videos(ctx.project_id):
        pipe.analyze(v["id"], force=force)


def test_silent_footage_is_described_and_searchable(silent_project, tmp_settings):
    ctx = silent_project
    _analyze(ctx, tmp_settings, StubVision(), StubClip())
    for v in ctx.repo.list_videos(ctx.project_id):
        segs = ctx.repo.list_visual_segments(v["id"])
        assert segs and all(s["description"] for s in segs)
        assert ctx.repo.get_stage_status(v["id"], "visual") == "completed"

    engine = SearchEngine(ctx, tmp_settings, clip=StubClip())
    results = engine.search("red wall")
    assert results, "silent footage must be findable"
    assert results[0].filename == "red_clip.mp4"
    assert results[0].source == "visual"
    # Pure visual similarity (no keyword in descriptions) also works.
    assert engine.search("something blue")[0].filename == "blue_clip.mp4"


def test_vision_answers_are_cached(silent_project, tmp_settings):
    ctx = silent_project
    vision = StubVision()
    _analyze(ctx, tmp_settings, vision, StubClip())
    first = vision.calls
    _analyze(ctx, tmp_settings, vision, StubClip(), force=True)
    assert vision.calls == first, "re-analysis must not spend cloud quota again"


def test_cloud_failure_falls_back_to_offline_tags(silent_project, tmp_settings):
    ctx = silent_project
    _analyze(ctx, tmp_settings, StubVision(fail=True), StubClip())
    for v in ctx.repo.list_videos(ctx.project_id):
        segs = ctx.repo.list_visual_segments(v["id"])
        assert segs and all("park" in s["description"] for s in segs)
        assert all(s["provider"] == "clip-vit-b32-tags" for s in segs)


def test_visual_stage_skipped_without_any_provider(silent_project, tmp_settings):
    ctx = silent_project
    from backend.ai.vision.provider import NoneVisionProvider
    pipe = AnalysisPipeline(ctx, settings=tmp_settings, vision=NoneVisionProvider(), clip=None)
    v = ctx.repo.list_videos(ctx.project_id)[0]
    assert pipe.analyze(v["id"])["stages"]["visual"] == "skipped"


def test_planner_builds_edit_from_broll_only(silent_project, tmp_settings):
    ctx = silent_project
    _analyze(ctx, tmp_settings, StubVision(), StubClip())
    engine = SearchEngine(ctx, tmp_settings, clip=StubClip())
    planner = AIPlanner(ctx, settings=tmp_settings, search_engine=engine)
    _, plan = planner.create_plan(PlanInput(
        brief="calm colours", script="A red wall glows. Then a blue wall.",
        platform="tiktok", target_length="10s"))
    clips = plan.all_clips()
    assert clips, "B-roll-only library must still produce an edit"
    assert clips[0].filename == "red_clip.mp4"
    assert plan.sections[0].label == "Hook"
    timeline = TimelineBuilder(ctx).build(plan)
    assert timeline.duration > 0
    assert timeline.duration <= 10.5


def test_story_beats_follow_the_script():
    beats = AIPlanner._story_beats("One. Two. Three.", 30, 5)
    assert beats == ["One.", "Two.", "Three."]
    merged = AIPlanner._story_beats(" ".join(f"Sentence {i}." for i in range(20)), 10, 5)
    assert 2 <= len(merged) <= 4
    assert AIPlanner._story_beats("", 30, 5) == []
