"""PRD 08: timeline editor, clean-up, animated captions, word timings, preview, retry."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.planner.types import EditPlan, PlanClip, PlanSection


def _words(text, start, step=0.3, gap_after=None):
    out, t = [], start
    for i, w in enumerate(text.split()):
        out.append({"w": w, "s": round(t, 3), "e": round(t + step - 0.05, 3)})
        t += step + (gap_after.get(i, 0) if gap_after else 0)
    return out


def _build(ctx, sections):
    from backend.timeline import TimelineBuilder
    plan = EditPlan(title="Edit", platform="tiktok", target_length="10s", sections=sections)
    return TimelineBuilder(ctx).build(plan)


def _two_clip_timeline(ctx):
    v1, v2 = sorted(ctx.repo.list_videos(ctx.project_id), key=lambda v: v["filename"])
    ctx.repo.add_transcript_segment(video_id=v1["id"], start_time=0.0, end_time=1.5,
                                    text="hello there friends", words=_words("hello there friends", 0.0))
    tl = _build(ctx, [
        PlanSection(type="hook", label="Hook", target_start=0, target_duration=2, clips=[
            PlanClip(video_id=v1["id"], filename=v1["filename"], source_start=0, source_end=2)]),
        PlanSection(type="body", label="Body", target_start=2, target_duration=2, clips=[
            PlanClip(video_id=v2["id"], filename=v2["filename"], source_start=0, source_end=1.5),
            PlanClip(video_id=v1["id"], filename=v1["filename"], source_start=2, source_end=3,
                     purpose="B-roll")]),
    ])
    return tl, v1, v2


# ---- word timings -----------------------------------------------------------------
def test_words_stored_and_estimated(indexed_project):
    from backend.timeline.words import estimate_words, segment_words
    ctx = indexed_project
    vid = ctx.repo.list_videos(ctx.project_id)[0]["id"]
    ctx.repo.add_transcript_segment(video_id=vid, start_time=0, end_time=1, text="a b",
                                    words=[{"w": "a", "s": 0.1, "e": 0.3}])
    row = dict(ctx.repo.list_transcript(vid)[0])
    assert segment_words(row) == [{"w": "a", "s": 0.1, "e": 0.3}]
    est = estimate_words("one two three", 0.0, 3.0)
    assert len(est) == 3 and est[0]["s"] == 0.0 and abs(est[-1]["e"] - 3.0) < 0.01
    assert all(w["est"] for w in est)


def test_groq_requests_word_timings(monkeypatch, tmp_path):
    import wave
    from backend.ai.speech import provider as sp
    path = tmp_path / "a.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000)
    sent = {}

    def fake(url, fields, *a, **k):
        sent.update(fields)
        return {"language": "en", "segments": [{"start": 0, "end": 1, "text": "um hi"}],
                "words": [{"word": "um", "start": 0.0, "end": 0.2}, {"word": "hi", "start": 0.4, "end": 0.7}]}
    monkeypatch.setattr("backend.ai.http.post_multipart", fake)
    segs = sp.GroqSpeechProvider("k").transcribe(str(path))
    assert sent["timestamp_granularities[]"] == ["segment", "word"] and "prompt" in sent
    assert [w["w"] for w in segs[0].words] == ["um", "hi"]


def test_multipart_repeats_list_fields(monkeypatch):
    from backend.ai import http
    captured = {}

    def fake_request(req, timeout, retries):
        captured["body"] = req.data
        return b"{}"
    monkeypatch.setattr(http, "_request", fake_request)
    http.post_multipart("http://x", {"a[]": ["1", "2"]}, "file", "f.wav", b"x", "audio/wav")
    assert captured["body"].count(b'name="a[]"') == 2


# ---- editor ----------------------------------------------------------------------
def test_edit_reorders_trims_and_rebuilds(indexed_project):
    from backend.timeline import editing
    from backend.timeline.models import Timeline
    ctx = indexed_project
    tl, v1, v2 = _two_clip_timeline(ctx)
    main, overlays = editing.split_timeline(tl)
    assert len(main) == 2 and len(overlays) == 1
    main = [main[1], {**main[0], "source_end": 1.0}]        # swap + trim
    new = editing.layout(ctx, tl, main, overlays)
    v1clips = new.clips_on("V1")
    assert v1clips[0].video_id == v2["id"] and v1clips[0].timeline_start == 0
    assert v1clips[1].timeline_start == pytest.approx(1.5) and v1clips[1].duration == pytest.approx(1.0)
    assert new.duration == pytest.approx(2.5)
    # Subtitles follow: only the words still in the edit, at their new place.
    assert new.subtitles and new.subtitles[0]["start"] == pytest.approx(1.5)
    assert new.subtitles[0]["text"] == "hello there friends"[:len("hello there friends")] or \
        new.subtitles[0]["text"].startswith("hello")
    assert all(1.5 <= w["s"] <= 2.5 for w in new.subtitles[0]["words"])
    # Markers per section label.
    assert [m["name"] for m in new.markers] == ["Body", "Hook"]
    record = editing.save(ctx, tl.id, new)
    assert record["timeline"]["edited"] and record["timeline"]["original"]["clips"]
    assert len(ctx.repo.list_timeline_clips(tl.id)) == len(new.clips)
    again = Timeline.from_record(ctx.repo.get_timeline(tl.id))
    assert again.duration == pytest.approx(2.5)
    back = editing.reset(ctx, tl.id)
    assert Timeline.from_record(back).duration == pytest.approx(tl.duration)


def test_edit_keeps_grade_saved_meanwhile_and_clamps_broll(indexed_project):
    from backend.timeline import editing
    ctx = indexed_project
    tl, v1, _ = _two_clip_timeline(ctx)
    ctx.repo.update_timeline_hints(tl.id, grade={"look": "warm"})
    main, overlays = editing.split_timeline(tl)
    overlays[0]["timeline_start"] = 100        # past the end -> dropped
    new = editing.layout(ctx, tl, main, overlays)
    assert not [c for c in new.clips if c.track == "V2"]
    record = editing.save(ctx, tl.id, new)
    assert record["timeline"]["hints"]["grade"] == {"look": "warm"}
    with pytest.raises(editing.EditError):
        editing.layout(ctx, tl, [], [])
    with pytest.raises(editing.EditError):
        editing.layout(ctx, tl, [{"video_id": "nope", "source_start": 0, "source_end": 1}], [])


def test_time_mapping_through_cuts():
    from backend.timeline.editing import map_time_through_cuts
    f = map_time_through_cuts([(1.0, 2.0), (4.0, 4.5)])
    assert f(0.5) == 0.5 and f(1.5) == 1.0 and f(3.0) == 2.0 and f(5.0) == 3.5


# ---- clean-up ---------------------------------------------------------------------
def _talk_timeline(ctx):
    v1 = sorted(ctx.repo.list_videos(ctx.project_id), key=lambda v: v["filename"])[0]
    # 0.0-1.2 "so the plan is" (first take) ; 1.3-2.9 "so the plan is um simple simple"
    ctx.repo.add_transcript_segment(video_id=v1["id"], start_time=0.0, end_time=1.2,
                                    text="So the plan is", words=_words("So the plan is", 0.0))
    w = _words("so the plan is um simple simple", 1.3, step=0.2, gap_after={4: 0.0})
    ctx.repo.add_transcript_segment(video_id=v1["id"], start_time=1.3, end_time=2.9,
                                    text="so the plan is um simple simple", words=w)
    return _build(ctx, [PlanSection(type="hook", label="Hook", target_start=0, target_duration=3, clips=[
        PlanClip(video_id=v1["id"], filename=v1["filename"], source_start=0, source_end=3)])])


def test_cleanup_finds_bad_take_filler_and_repeat(indexed_project):
    from backend.creative.cleanup import apply_cuts, find_cuts
    ctx = indexed_project
    tl = _talk_timeline(ctx)
    res = find_cuts(ctx, tl)
    kinds = {c["kind"] for c in res["cuts"]}
    assert {"bad_take", "filler", "repeat"} <= kinds, res
    assert not res["estimated_words"]
    take = next(c for c in res["cuts"] if c["kind"] == "bad_take")
    assert take["start"] <= 0.0 + 0.06 and take["end"] <= 1.3
    new = apply_cuts(ctx, tl, res["cuts"])
    assert new.duration < tl.duration - 1.0
    texts = " ".join(s["text"] for s in new.subtitles).lower()
    assert texts.count("so the plan") == 1 and " um " not in f" {texts} "
    assert texts.count("simple") == 1


def test_cleanup_pause_and_estimated_words(indexed_project):
    from backend.creative.cleanup import find_cuts
    ctx = indexed_project
    v1 = sorted(ctx.repo.list_videos(ctx.project_id), key=lambda v: v["filename"])[0]
    ctx.repo.add_transcript_segment(video_id=v1["id"], start_time=0.0, end_time=2.8, text="wait for it",
                                    words=_words("wait for it", 0.0, gap_after={1: 1.5}))
    ctx.repo.add_transcript_segment(video_id=v1["id"], start_time=2.8, end_time=3.0, text="ok")  # no words
    tl = _build(ctx, [PlanSection(type="hook", label="Hook", target_start=0, target_duration=3, clips=[
        PlanClip(video_id=v1["id"], filename=v1["filename"], source_start=0, source_end=3)])])
    res = find_cuts(ctx, tl)
    pauses = [c for c in res["cuts"] if c["kind"] == "pause"]
    assert len(pauses) == 1 and pauses[0]["end"] - pauses[0]["start"] > 1.0
    assert res["estimated_words"] and res["note"]


# ---- captions ---------------------------------------------------------------------
def test_caption_styles_make_word_events(tmp_path):
    from backend.export import captions
    cue = {"start": 0.0, "end": 2.0, "text": "one two three four",
           "words": _words("one two three four", 0.0, step=0.5)}
    classic = captions.events([cue], "classic", True)
    assert len(classic) == 1
    bold = captions.events([cue], "bold", True)
    assert len(bold) == 4 and bold[0]["tokens"][0][1] == captions.ACCENT
    assert bold[3]["tokens"] == [("FOUR", captions.ACCENT)]          # second chunk of 3
    kara = captions.events([cue], "karaoke", False)
    assert sum(1 for _, c in kara[-1]["tokens"] if c == captions.ACCENT) == 4
    pop = captions.events([cue], "pop", True)
    assert len(pop) == 8 and pop[0]["scale"] > 1
    for a, b in zip(pop, pop[1:]):
        assert b["start"] >= a["end"] - 1e-9
    assert captions.normalize_style("weird") == "classic"
    for style in captions.STYLES:
        for i, ev in enumerate(captions.events([cue], style, True)[:2]):
            out = captions.draw(ev, tmp_path / f"{style}{i}.png", 540, 200, True)
            assert out.exists()
    h, y = captions.band("minimal", 1080, 1920)
    assert y + h <= 1920 and y > 1920 * 0.6


@pytest.mark.parametrize("style", ["bold", "pop"])
def test_render_with_animated_captions_and_preview(indexed_project, tmp_path, style):
    from backend.export.davinci import media_info_for
    from backend.export.render import render_mp4
    ctx = indexed_project
    tl, _, _ = _two_clip_timeline(ctx)
    out = tmp_path / f"{style}.mp4"
    render_mp4(tl, out, media_info=media_info_for(ctx, tl), work_dir=tmp_path / f"w{style}",
               caption_style=style, quality="preview")
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height", "-of", "json", str(out)],
                           capture_output=True, text=True).stdout
    s = json.loads(probe)["streams"][0]
    assert (s["width"], s["height"]) == (540, 960)


# ---- API ----------------------------------------------------------------------------
@pytest.fixture
def client(tmp_settings, indexed_project, project_manager):
    from backend.api import create_app
    from backend.app_container import AppContainer
    container = AppContainer()
    container.project_manager = project_manager
    return TestClient(create_app(container)), indexed_project


def test_api_edit_cleanup_media_retry(client):
    c, ctx = client
    tl = _talk_timeline(ctx)
    pid = ctx.project_id
    r = c.post(f"/api/projects/{pid}/timelines/{tl.id}/cleanup", json={})
    assert r.status_code == 200 and r.json()["cuts"]
    first = r.json()["cuts"][0]["id"]
    r = c.post(f"/api/projects/{pid}/timelines/{tl.id}/cleanup/apply", json={"cut_ids": [first]})
    assert r.status_code == 200 and r.json()["applied"] == 1
    assert c.post(f"/api/projects/{pid}/timelines/{tl.id}/cleanup/apply",
                  json={"cut_ids": ["nope"]}).status_code == 400
    rec = c.get(f"/api/projects/{pid}/timelines/{tl.id}").json()
    main = [x for x in rec["timeline"]["clips"] if x["track"] == "V1"]
    r = c.put(f"/api/projects/{pid}/timelines/{tl.id}/edit", json={"main": main[::-1], "overlays": []})
    assert r.status_code == 200, r.text
    assert c.put(f"/api/projects/{pid}/timelines/{tl.id}/edit",
                 json={"main": [], "overlays": []}).status_code == 400
    r = c.post(f"/api/projects/{pid}/timelines/{tl.id}/reset")
    assert r.status_code == 200 and not r.json()["timeline"].get("edited")
    assert len(c.get("/api/caption-styles").json()) == 5
    # Media streaming with seeking.
    vid = main[0]["video_id"]
    r = c.get(f"/api/projects/{pid}/videos/{vid}/media", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100
    assert c.get(f"/api/projects/{pid}/videos").json()[0]["playable"] is True
    # Retry analysis enqueues one job (not two).
    import backend.jobs.worker as w
    w.JobWorker.start_background = lambda self, *a, **k: None
    j1 = c.post(f"/api/projects/{pid}/videos/{vid}/retry?force=true").json()
    j2 = c.post(f"/api/projects/{pid}/videos/{vid}/retry").json()
    assert j1["job_id"] == j2["job_id"]
    assert ctx.repo.get_job(j1["job_id"])["payload"] == {"force": True}
    assert c.get(f"/api/projects/{pid}/timelines/{tl.id}/preview-file").status_code == 404


def test_render_job_records_render_and_preview(indexed_project):
    from backend.jobs_handlers.handlers import handle_render
    ctx = indexed_project
    tl, _, _ = _two_clip_timeline(ctx)
    handle_render({"id": "j1", "payload": {"timeline_id": tl.id, "preview": True,
                                          "caption_style": "karaoke"}}, ctx)
    assert (Path(ctx.cache_path) / "previews" / f"{tl.id}.mp4").exists()
    assert not ctx.repo.query_all("SELECT * FROM renders;")
    handle_render({"id": "j2", "payload": {"timeline_id": tl.id}}, ctx)
    rows = [dict(r) for r in ctx.repo.query_all("SELECT * FROM renders;")]
    assert len(rows) == 1 and rows[0]["path"].startswith("video/")
    assert json.loads(rows[0]["timeline_json"])["clips"]
