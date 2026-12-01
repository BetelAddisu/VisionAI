"""Video inspiration, style presets, silence removal, Shorts, publishing kit, music."""
from __future__ import annotations

import json
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from backend.ai.base import TranscriptSegment
from backend.creative.style import analyze_inspiration, pacing_from_template, preset_templates
from backend.utils.media_tools import detect_cuts, detect_silences, speech_pieces

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not available")


def _three_shot_video(path: Path) -> None:
    """3 different 1.5 s shots (red, green, blue) = 2 cuts, vertical, with a tone."""
    subprocess.run([FFMPEG, "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=red:s=360x640:d=1.5:r=25",
                    "-f", "lavfi", "-i", "color=c=green:s=360x640:d=1.5:r=25",
                    "-f", "lavfi", "-i", "color=c=blue:s=360x640:d=1.5:r=25",
                    "-f", "lavfi", "-i", "sine=frequency=500:duration=4.5",
                    "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
                   check=True)


def test_inspiration_video_is_measured(tmp_path):
    vid = tmp_path / "insp.mp4"
    _three_shot_video(vid)
    cuts = detect_cuts(vid)
    assert len(cuts) == 2 and abs(cuts[0] - 1.5) < 0.2
    tpl = analyze_inspiration(video_path=str(vid), name="red green blue")
    assert tpl["vertical"] is True and tpl["cuts"] == 2
    assert abs(tpl["avg_shot"] - 1.5) < 0.2 and abs(tpl["first_cut"] - 1.5) < 0.2
    assert tpl["speech_ratio"] > 0.9 and tpl["captions"] is False
    assert "a cut every 1.5 s" in tpl["summary"]
    lo, hi = pacing_from_template(tpl)
    assert lo < 1.5 < hi


def test_youtube_link_needs_gemini_and_uses_it():
    with pytest.raises(ValueError):
        analyze_inspiration(youtube_url="https://www.youtube.com/watch?v=abc")

    class FakeGemini:
        available = True

        def generate_json(self, prompt, images=None, extra_parts=None, **kw):
            assert extra_parts == [{"file_data": {"file_uri": "https://youtu.be/abc"}}]
            return {"hook_technique": "question", "structure": [
                {"label": "Hook", "start": 0, "end": 3}, {"label": "Payoff", "start": 3, "end": 30}],
                "estimates": {"duration_seconds": 30, "avg_shot_seconds": 2, "first_cut_seconds": 1,
                              "captions": True, "vertical": True, "speech_ratio": 0.8}}
    tpl = analyze_inspiration(youtube_url="https://youtu.be/abc", gemini=FakeGemini())
    assert tpl["duration"] == 30 and tpl["captions"] is True and tpl["ai"]["hook_technique"]


def test_silence_pieces_and_detection(tmp_path):
    wav = tmp_path / "s.wav"
    # 1 s tone, 1.5 s silence, 1 s tone
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=400:duration=1,apad=pad_dur=1.5", "-f", "lavfi", "-i",
                    "sine=frequency=400:duration=1", "-filter_complex", "[0][1]concat=n=2:v=0:a=1",
                    "-ar", "16000", "-ac", "1", str(wav)], check=True)
    sil = detect_silences(wav)
    assert len(sil) == 1 and abs(sil[0][0] - 1.0) < 0.1 and abs(sil[0][1] - 2.5) < 0.1
    pieces = speech_pieces(0, 3.5, sil)
    assert len(pieces) == 2 and pieces[0][1] < 1.3 and pieces[1][0] > 2.2


def _talk_project(project_manager, tmp_path):
    media = tmp_path / "talk"
    media.mkdir()
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=c=gray:s=320x240:d=40:r=10", "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=40", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(media / "talk.mp4")], check=True)
    ctx = project_manager.create_project(name="Talk", folder_path=str(media))
    from backend.indexing import VideoIndexer
    VideoIndexer(ctx).index_project(generate_thumbnails=False)
    return ctx


SENTENCES = [
    "Welcome back to the channel everyone.", "Today we talk about milk and other things.",
    "Some people like oat milk.", "Others prefer regular milk.",
    "Nobody tells you why your coffee tastes bitter.", "I wasted 3 years learning this secret.",
    "The water temperature changed everything and I cried.", "Follow for part 2.",
]


def test_shorts_pick_the_strongest_moment(project_manager, tmp_path, tmp_settings):
    from backend.ai.base import SpeechProvider
    from backend.creative.shorts import generate_shorts
    from backend.pipeline import AnalysisPipeline

    class Stub(SpeechProvider):
        available = True
        model_version = "stub"

        def transcribe(self, path):
            return [TranscriptSegment(i * 5.0, i * 5.0 + 4.5, s) for i, s in enumerate(SENTENCES)]
    ctx = _talk_project(project_manager, tmp_path)
    vid = ctx.repo.list_videos(ctx.project_id)[0]["id"]
    AnalysisPipeline(ctx, settings=tmp_settings, speech=Stub(), clip=None).analyze(vid)
    shorts = generate_shorts(ctx, count=1, platform="tiktok", length=18)
    assert shorts and shorts[0]["start"] == 20.0, shorts
    tl = ctx.repo.get_timeline(shorts[0]["timeline_id"])
    assert tl["timeline"]["platform"] == "tiktok"
    assert tl["timeline"]["hints"]["remove_silences"] is True

    from backend.creative.publish import build_publish_kit
    from backend.timeline.models import Timeline
    kit = build_publish_kit(ctx, Timeline.from_record(tl))
    assert kit["titles"] and kit["hashtags"][0].startswith("#")


def test_youtube_chapters_follow_rules():
    from backend.creative.publish import youtube_chapters
    from backend.timeline.models import Timeline, TimelineClip
    clip = TimelineClip(id="a", video_id="v", filename="f", source_path="/x", track="V1",
                        source_start=0, source_end=60, timeline_start=0, timeline_end=60)
    tl = Timeline(id="t", name="t", clips=[clip], markers=[
        {"start": 0, "name": "Hook"}, {"start": 4, "name": "Setup"}, {"start": 15, "name": "Problem"},
        {"start": 35, "name": "Resolution"}, {"start": 55, "name": "Call to Action"}])
    chapters = youtube_chapters(tl, [(16, "Why coffee gets bitter.")])
    assert chapters[0]["time"] == "0:00" and len(chapters) == 3
    assert all(b["start"] - a["start"] >= 10 for a, b in zip(chapters, chapters[1:]))
    assert chapters[1]["title"] == "Why coffee gets bitter"


def test_preset_drives_plan(indexed_project, tmp_settings):
    from backend.planner import AIPlanner, PlanInput
    tpl = next(t for t in preset_templates() if t["id"] == "preset:fast_tiktok")
    _, plan = AIPlanner(indexed_project, settings=tmp_settings).create_plan(
        PlanInput(brief="anything", platform="tiktok", template=tpl))
    assert plan.target_length == "25s"
    assert plan.hints["remove_silences"] and plan.hints["burn_subtitles"]
    assert plan.recommendations[0].startswith("Style: Fast TikTok")


def test_render_with_music_and_keyword(indexed_project, tmp_path):
    from backend.export.davinci import media_info_for
    from backend.export.render import emphasis_word, render_mp4
    from backend.timeline.models import Timeline, TimelineClip
    assert emphasis_word("I saved 2000 dollars") == "2000"
    assert emphasis_word("the secret is patience") == "patience"
    ctx = indexed_project
    v = ctx.repo.list_videos(ctx.project_id)[0]
    music = tmp_path / "m.mp3"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=200:duration=1", str(music)], check=True)  # loops
    tl = Timeline(id="tm", name="m", fps=15, platform="tiktok", clips=[TimelineClip(
        id="a", video_id=v["id"], filename=v["filename"], source_path=v["path"], track="V1",
        source_start=0, source_end=2.5, timeline_start=0, timeline_end=2.5)],
        subtitles=[{"start": 0.1, "end": 2, "text": "the secret is patience"}])
    out = render_mp4(tl, tmp_path / "m.mp4", media_info=media_info_for(ctx, tl),
                     work_dir=tmp_path / "w", music_path=str(music))
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                       "format=duration", "-of", "json", str(out)],
                                      capture_output=True, text=True).stdout)
    assert abs(float(probe["format"]["duration"]) - 2.5) < 0.3


def test_inspiration_api(indexed_project, tmp_path):
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    pid = indexed_project.project_id
    vid = tmp_path / "i.mp4"
    _three_shot_video(vid)
    with vid.open("rb") as f:
        r = client.post(f"/api/projects/{pid}/inspiration", data={"name": "Mine"},
                        files={"video": ("i.mp4", f, "video/mp4")})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert not list((Path(indexed_project.cache_path) / "inspiration").glob("*.mp4")), \
        "the inspiration video must be deleted after analysis"
    styles = client.get(f"/api/projects/{pid}/styles").json()
    assert styles["inspirations"][0]["id"] == tid and len(styles["presets"]) >= 5
    bad = client.post(f"/api/projects/{pid}/inspiration",
                      data={"youtube_url": "https://www.tiktok.com/@x/video/1"})
    assert bad.status_code == 400 and "save the video" in bad.json()["detail"]
    plan = client.post(f"/api/projects/{pid}/plan", json={"brief": "x", "style_id": tid,
                                                         "platform": "tiktok"}).json()
    assert plan["plan"]["hints"]["style_name"] == "Mine"
    assert client.delete(f"/api/projects/{pid}/styles/{tid}").status_code == 200
