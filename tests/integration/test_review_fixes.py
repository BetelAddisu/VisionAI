"""Regression tests for issues found in the fresh-context review (1 Dec 2026)."""
from __future__ import annotations

import time

import pytest

from backend.ai.http import QuotaExceeded
from backend.planner import AIPlanner, PlanInput
from backend.search.types import SearchResult


class FakeSearch:
    """Two padded transcript hits whose padded ranges overlap (10-14 s, 14-18 s)."""

    def __init__(self, video_id):
        self.vid = video_id

    def search(self, query, limit=20, **kw):
        def hit(seg, s, e):
            return SearchResult(video_id=self.vid, filename="talk.mp4", path="/x",
                                start_time=s - 3, end_time=e + 3, score=0.9, reason="",
                                segment_id=seg, match_start=s, match_end=e)
        return [hit("a", 10, 14), hit("b", 14, 18)]


def test_short_slot_keeps_matched_words_and_never_repeats(indexed_project, tmp_settings):
    ctx = indexed_project
    vid = ctx.repo.list_videos(ctx.project_id)[0]["id"]
    planner = AIPlanner(ctx, settings=tmp_settings, search_engine=FakeSearch(vid))
    planner._used_segments, planner._used_ranges = set(), {}
    clips = planner._select_clips("q", section_seconds=2.5, pace_max=3)
    assert clips[0].source_start >= 9.6, "a short slot must start at the spoken words"
    more = planner._select_clips("q", section_seconds=20, pace_max=3)
    ranges = sorted((c.source_start, c.source_end) for c in clips + more)
    for (s1, e1), (s2, e2) in zip(ranges, ranges[1:]):
        assert s2 >= e1 - 1e-6, f"overlapping (repeated) audio: {ranges}"


def test_job_cannot_be_claimed_twice_and_interrupted_jobs_requeue(indexed_project):
    repo = indexed_project.repo
    pid = indexed_project.project_id
    repo.create_job(project_id=pid, job_type="index")
    claimed = []
    while (job := repo.claim_next_job(pid)) is not None:
        claimed.append(job["id"])
    assert claimed and len(claimed) == len(set(claimed)), "a job was claimed twice"
    assert repo.requeue_interrupted_jobs() == len(claimed)
    assert all(repo.get_job(j)["status"] == "pending" for j in claimed)


def test_delete_project_closes_worker_connections(project_manager, video_folder):
    import threading
    ctx = project_manager.create_project(name="Del", folder_path=str(video_folder))
    t = threading.Thread(target=lambda: ctx.repo.list_videos(ctx.project_id))
    t.start(); t.join()  # another thread now holds a connection
    project_manager.delete_project(ctx.project_id)
    assert not project_manager.project_dir(ctx.project_id).exists()


def test_gemini_zero_based_indices(monkeypatch, tmp_path):
    import cv2
    import numpy as np
    from backend.ai.gemini import GeminiClient
    from backend.ai.vision.provider import GeminiVisionProvider
    paths = []
    for i in range(2):
        p = tmp_path / f"{i}.jpg"
        cv2.imwrite(str(p), np.zeros((8, 8, 3), np.uint8))
        paths.append(str(p))
    client = GeminiClient("k")
    monkeypatch.setattr(client, "generate_json", lambda *a, **k: [
        {"index": 0, "description": "first"}, {"index": 1, "description": "second"}])
    out = GeminiVisionProvider(client).describe_frames(paths)
    assert [d.description for d in out] == ["first", "second"]


def test_gemini_quota_cooldown_skips_waiting(monkeypatch):
    from backend.ai import gemini
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise QuotaExceeded("limit")
    monkeypatch.setattr(gemini, "post_json", boom)
    client = gemini.GeminiClient("cooldown-key")
    with pytest.raises(QuotaExceeded):
        client.generate("hi")
    t = time.time()
    with pytest.raises(QuotaExceeded):
        client.generate("hi again")
    assert len(calls) == 1 and time.time() - t < 1
    gemini._quota_blocked_until.pop("cooldown-key", None)


def test_rejects_foreign_host_header():
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    assert client.get("/health").status_code == 200
    assert client.get("/health", headers={"host": "evil.example.com"}).status_code == 400


# ---- Second review (PRD 05) --------------------------------------------------
def test_speech_pieces_keep_short_word_before_pause():
    from backend.utils.media_tools import speech_pieces
    pieces = speech_pieces(10, 20, [(10.2, 13.0)])
    assert pieces[0][0] == 10 and pieces[-1] == (12.88, 20)


def test_sentence_split_by_pause_is_subtitled_once(indexed_project, tmp_settings, monkeypatch):
    from backend.planner.types import EditPlan, PlanClip, PlanSection
    from backend.timeline import TimelineBuilder
    ctx = indexed_project
    v = ctx.repo.list_videos(ctx.project_id)[0]
    ctx.repo.update_video(v["id"], has_audio=1)
    ctx.repo.add_transcript_segment(video_id=v["id"], start_time=0.0, end_time=2.8,
                                    text="one long sentence", confidence=0, speaker="", language="en")
    monkeypatch.setattr(TimelineBuilder, "_speech_pieces",
                        lambda self, video, s, e: [(0.0, 1.0), (1.8, 2.8)])
    plan = EditPlan(title="t", platform="tiktok", target_length="3s", hints={"remove_silences": True},
                    sections=[PlanSection(type="hook", label="Hook", target_start=0, target_duration=3,
                                          clips=[PlanClip(video_id=v["id"], filename=v["filename"],
                                                          source_start=0, source_end=2.8)])])
    tl = TimelineBuilder(ctx).build(plan)
    assert len(tl.clips_on("V1")) == 2
    assert [s["text"] for s in tl.subtitles].count("one long sentence") == 1


def test_ai_values_are_type_checked():
    from backend.creative.style import analyze_inspiration

    class Gem:
        available = True

        def generate_json(self, *a, **k):
            return {"how_to_recreate": "just one tip", "structure": "oops",
                    "estimates": {"duration_seconds": "0:45", "captions": "false",
                                  "vertical": "yes", "avg_shot_seconds": 2}}
    tpl = analyze_inspiration(youtube_url="https://youtu.be/x", gemini=Gem())
    assert tpl["captions"] is False and tpl["vertical"] is True
    assert tpl["avg_shot"] == 2 and tpl["ai"]["how_to_recreate"] == ["just one tip"]
    assert tpl["ai"]["structure"] == []


def test_youtube_host_check():
    from backend.api.routes.creative import _is_youtube
    assert _is_youtube("https://www.youtube.com/watch?v=abc")
    assert _is_youtube("https://youtu.be/abc")
    assert not _is_youtube("https://evil.example/?youtube.com/")
    assert not _is_youtube("https://www.tiktok.com/@a/video/1")


def test_folder_path_pasted_with_quotes(video_folder, tmp_settings):
    """Windows Explorer's "Copy path" wraps the path in quotes."""
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    r = client.post("/api/projects", json={"name": "q", "folder_path": f'  "{video_folder}"  '})
    assert r.status_code == 200, r.text
    assert r.json()["folder_path"] == str(video_folder.resolve())
    bad = client.post("/api/projects", json={"name": "x", "folder_path": '"C:/does/not/exist"'})
    assert bad.status_code == 400 and "Folder not found" in bad.json()["detail"]
