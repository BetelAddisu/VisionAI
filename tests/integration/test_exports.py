"""Exports: DaVinci XML (audio, markers, frame size), MP4 render, CapCut pack."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from backend.export.davinci import export_davinci_xml, media_info_for, safe_name
from backend.export.render import export_capcut_pack, render_mp4
from backend.timeline.models import Timeline, TimelineClip


@pytest.fixture
def timeline(indexed_project):
    ctx = indexed_project
    v1, v2 = ctx.repo.list_videos(ctx.project_id)[:2]
    clips = [
        TimelineClip(id="a", video_id=v1["id"], filename=v1["filename"], source_path=v1["path"],
                     track="V1", source_start=0.0, source_end=2.0, timeline_start=0.0,
                     timeline_end=2.0, label="hook"),
        TimelineClip(id="b", video_id=v2["id"], filename=v2["filename"], source_path=v2["path"],
                     track="V1", source_start=0.0, source_end=1.5, timeline_start=2.0,
                     timeline_end=3.5, label="ending"),
        TimelineClip(id="c", video_id=v2["id"], filename=v2["filename"], source_path=v2["path"],
                     track="V2", source_start=0.5, source_end=1.5, timeline_start=0.5,
                     timeline_end=1.5, clip_type="broll", label="hook"),
    ]
    tl = Timeline(id="tl12345678", name='My: "Test" / Edit?', fps=15.0, clips=clips,
                  subtitles=[{"start": 0.2, "end": 1.8, "text": "Hello there"}],
                  platform="tiktok", markers=[{"start": 0, "name": "Hook", "note": "fast"}])
    return ctx, tl


def test_safe_name_is_windows_safe():
    assert safe_name('My: "Test" / Edit?') == "My_Test_Edit"
    assert safe_name("???") == "edit"


def test_xml_has_audio_markers_and_vertical_format(timeline):
    ctx, tl = timeline
    result = export_davinci_xml(ctx, tl)
    assert "My_Test_Edit" in result["xml"]
    root = ET.parse(result["xml"]).getroot()
    seq = root.find("sequence")
    sc = seq.find("media/video/format/samplecharacteristics")
    assert (sc.find("width").text, sc.find("height").text) == ("1080", "1920")
    assert len(seq.findall("media/video/track")) == 2          # V1 + V2
    audio_items = seq.findall("media/audio/track/clipitem")
    assert len(audio_items) == 2                                 # sound for both main clips
    assert all(a.find("sourcetrack/mediatype").text == "audio" for a in audio_items)
    assert seq.find("marker/name").text == "Hook"
    # Second export never overwrites the first.
    assert export_davinci_xml(ctx, tl)["version"] == 2


def _probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,width,height:format=duration", "-of", "json",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.parametrize("platform,size", [("tiktok", (1080, 1920)), ("youtube", (1920, 1080))])
def test_render_mp4(timeline, tmp_path, platform, size):
    ctx, tl = timeline
    out = render_mp4(tl, tmp_path / f"{platform}.mp4", media_info=media_info_for(ctx, tl),
                     work_dir=tmp_path / "work", platform=platform)
    info = _probe(out)
    video = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    assert (video["width"], video["height"]) == size
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    assert abs(float(info["format"]["duration"]) - 3.5) < 0.3


def test_capcut_pack(timeline, tmp_path):
    ctx, tl = timeline
    out = export_capcut_pack(tl, tmp_path / "pack", srt_text="1\n00:00:00,200 --> 00:00:01,800\nHello\n")
    names = sorted(p.name for p in out.iterdir())
    assert names[0].startswith("01_") and names[1].startswith("02_")
    assert any(n.startswith("BROLL_at_0m00.5s") for n in names)
    assert "subtitles.srt" in names and "HOW_TO_USE_IN_CAPCUT.txt" in names


def test_render_job_via_api(indexed_project, tmp_settings):
    from fastapi.testclient import TestClient

    from backend.api import create_app
    from backend.app_container import AppContainer
    from backend.planner import AIPlanner, PlanInput
    from backend.timeline import TimelineBuilder
    ctx = indexed_project
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    # Build a timeline from a plan with filler B-roll-free footage: use a manual plan.
    from backend.planner.types import EditPlan, PlanClip, PlanSection
    v = ctx.repo.list_videos(ctx.project_id)[0]
    plan = EditPlan(title="Api render", platform="instagram_reels", target_length="3s",
                    sections=[PlanSection(type="hook", label="Hook", target_start=0,
                                          target_duration=2, clips=[PlanClip(
                                              video_id=v["id"], filename=v["filename"],
                                              source_start=0, source_end=2)])])
    tl = TimelineBuilder(ctx).build(plan)
    pid = ctx.project_id
    r = client.post(f"/api/projects/{pid}/timelines/{tl.id}/render", json={"burn_subtitles": False})
    assert r.status_code == 200
    r = client.post(f"/api/projects/{pid}/timelines/{tl.id}/capcut")
    assert r.status_code == 200
    container.worker.drain(pid)
    jobs = {j["job_type"]: j for j in client.get(f"/api/projects/{pid}/jobs").json()}
    assert jobs["render"]["status"] == "completed", jobs["render"].get("error")
    assert jobs["capcut"]["status"] == "completed", jobs["capcut"].get("error")
    files = client.get(f"/api/projects/{pid}/exports").json()
    mp4 = [f for f in files if f["name"].endswith("_instagram_reels.mp4")]
    assert mp4
    dl = client.get(f"/api/projects/{pid}/exports/download", params={"path": mp4[0]["path"]})
    assert dl.status_code == 200 and len(dl.content) > 1000
    bad = client.get(f"/api/projects/{pid}/exports/download", params={"path": "../../x"})
    assert bad.status_code == 404
    assert client.get("/api/platforms").json()[1]["id"] == "youtube_shorts"
    keys = client.get("/api/settings/keys").json()
    assert {"gemini", "groq", "youtube_client_id", "meta_app_id", "tiktok_client_key"} <= set(keys)
    assert all(set(v) == {"set", "source"} for v in keys.values())  # never the key itself


def test_many_burned_subtitles_are_visible(timeline, tmp_path):
    """Long edits used to drop burned subtitles above 120 cues."""
    import cv2
    ctx, tl = timeline
    tl.subtitles = [{"start": i * 0.0175, "end": (i + 1) * 0.0175, "text": "x"} for i in range(150)]
    tl.subtitles += [{"start": 2.6, "end": 3.4, "text": "VISIBLE SUBTITLE"}]
    out = render_mp4(tl, tmp_path / "subs.mp4", media_info=media_info_for(ctx, tl),
                     work_dir=tmp_path / "w", platform="youtube")
    frame_at = lambda t: (subprocess.run(  # noqa: E731
        ["ffmpeg", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(out), "-frames:v", "1",
         str(tmp_path / f"f{t}.png")], check=True), cv2.imread(str(tmp_path / f"f{t}.png")))[1]
    band = lambda img: img[int(img.shape[0] * 0.78):, :]  # noqa: E731
    white_with = (band(frame_at(3.0)) > 240).all(axis=2).sum()
    white_without = (band(frame_at(2.3)) > 240).all(axis=2).sum()
    assert white_with > white_without + 500


def test_long_edit_renders_in_two_passes(timeline, tmp_path):
    """Many cuts (e.g. silence removal on a long video) must not build a huge command."""
    import json as _json
    from backend.export import render as render_mod
    ctx, tl = timeline
    base = tl.clips_on("V1")[0]
    tl.clips = [TimelineClip(id=f"c{i}", video_id=base.video_id, filename=base.filename,
                             source_path=base.source_path, track="V1", source_start=0.0,
                             source_end=0.2, timeline_start=i * 0.2, timeline_end=(i + 1) * 0.2)
                for i in range(render_mod.TWO_PASS_CLIPS + 10)] + [c for c in tl.clips if c.track == "V2"]
    out = render_mp4(tl, tmp_path / "long.mp4", media_info=media_info_for(ctx, tl),
                     work_dir=tmp_path / "w2", platform="tiktok")
    info = _probe(out)
    assert abs(float(info["format"]["duration"]) - 10.0) < 0.4
    assert any(s["codec_type"] == "audio" for s in info["streams"])
