"""Colour grading: looks, LUT export/import, shot matching, recommendation, render, API."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.creative import color
from backend.timeline.models import Timeline, TimelineClip

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not available")


def _frame_with(vf: str, tmp: Path, name: str):
    out = tmp / f"{name}.png"
    proc = subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                           "testsrc2=s=160x90:d=1", "-frames:v", "1", "-vf", vf, str(out)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return cv2.imread(str(out))


@pytest.mark.parametrize("look", list(color.LOOKS))
def test_every_look_is_valid_ffmpeg(look, tmp_path):
    grade = {"look": look, "intensity": 0.8, "exposure": 0.2, "contrast": -0.3,
             "saturation": 0.4, "warmth": -0.5, "match": False}
    chain = ",".join(["format=yuv420p"] + color.grade_filters(grade))
    _frame_with(chain, tmp_path, look)


def test_looks_change_the_picture_in_the_right_direction(tmp_path):
    base = color.frame_stats(_frame_with("null", tmp_path, "base"))
    warm = color.frame_stats(_frame_with(",".join(color.look_filters("warm", 1)), tmp_path, "w"))
    cool = color.frame_stats(_frame_with(",".join(color.look_filters("cool", 1)), tmp_path, "c"))
    bw = color.frame_stats(_frame_with(",".join(color.look_filters("black_white", 1)), tmp_path, "bw"))
    assert warm["warmth"] > base["warmth"] > cool["warmth"]
    assert bw["saturation"] < 0.05
    assert color.look_filters("warm", 0) == [] and color.look_filters("none", 1) == []


def test_cube_export_identity_and_import(tmp_path):
    cube = color.export_cube({"look": "none", "match": False}, tmp_path / "id.cube", level=4)
    assert color.validate_cube(cube) == 16
    rows = np.loadtxt(cube, skiprows=4)
    n = 16
    expected = np.array([[r, g, b] for b in range(n) for g in range(n) for r in range(n)]) / (n - 1)
    assert np.abs(rows - expected).max() < 0.01
    bad = tmp_path / "bad.cube"
    bad.write_text("LUT_3D_SIZE 4\n0 0 0\n")
    with pytest.raises(ValueError):
        color.validate_cube(bad)


def test_user_lut_in_folder_with_spaces_and_quote(tmp_path):
    folder = tmp_path / "Betel's LUTs folder"
    lut = color.export_cube({"look": "moody", "intensity": 1, "match": False},
                            folder / "my look.cube", level=4)
    chain = ",".join(["format=rgb24"] + color.grade_filters({"look": "none", "match": False},
                                                            lut_path=str(lut)))
    after = color.frame_stats(_frame_with(chain, tmp_path, "lut"))
    before = color.frame_stats(_frame_with("null", tmp_path, "nolut"))
    assert after["brightness"] < before["brightness"]


def test_matching_keeps_intended_look_and_fixes_outliers():
    warm = {"brightness": 0.5, "saturation": 0.4, "r": 0.6, "g": 0.5, "b": 0.4,
            "contrast": 0.2, "warmth": 0.2, "green_cast": 0}
    blue = dict(warm, brightness=0.3, r=0.4, b=0.6, warmth=-0.2)
    corr = color.match_corrections({"a": warm, "b": dict(warm), "c": blue})
    assert corr["a"]["rm"] == 0 and corr["a"]["bm"] == 0
    assert corr["c"]["rm"] > 0 and corr["c"]["bm"] < 0 and corr["c"]["brightness"] > 0
    assert color.match_corrections({"a": blue})["a"]["rm"] == 0


def test_recommendations():
    dark = {"brightness": 0.2, "saturation": 0.1, "contrast": 0.1, "warmth": 0.0,
            "r": 0.2, "g": 0.2, "b": 0.2, "green_cast": 0}
    rec = color.recommend_grade({"a": dark}, platform="youtube", text="my coffee morning")
    assert rec["look"] == "warm" and rec["exposure"] > 0 and rec["saturation"] > 0
    assert any("dark" in r for r in rec["reasons"])
    assert color.recommend_grade({}, platform="tiktok")["look"] == "vibrant"
    assert color.recommend_grade({}, style={"id": "preset:cinematic", "name": "Cinematic"})["look"] == "teal_orange"
    insp = {"id": "x", "name": "Insp", "color": {"look": "film"}}
    assert color.recommend_grade({}, style=insp)["look"] == "film"
    assert color.closest_look({"saturation": 0.02}) == "black_white"


def test_render_applies_grade(indexed_project, tmp_path):
    from backend.export.davinci import media_info_for
    from backend.export.render import render_mp4
    ctx = indexed_project
    v = ctx.repo.list_videos(ctx.project_id)[0]
    tl = Timeline(id="g", name="g", fps=15, platform="youtube", clips=[TimelineClip(
        id="a", video_id=v["id"], filename=v["filename"], source_path=v["path"], track="V1",
        source_start=0, source_end=2, timeline_start=0, timeline_end=2)])
    stats = {}
    for name, grade in (("plain", None), ("bw", {"look": "black_white", "intensity": 1, "match": False})):
        out = render_mp4(tl, tmp_path / f"{name}.mp4", media_info=media_info_for(ctx, tl),
                         work_dir=tmp_path / f"w{name}", burn_subtitles=False, grade=grade)
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", "1", "-i", str(out),
                        "-frames:v", "1", str(tmp_path / f"{name}.png")], check=True)
        stats[name] = color.frame_stats(cv2.imread(str(tmp_path / f"{name}.png")))
    assert stats["plain"]["saturation"] > 0.3 and stats["bw"]["saturation"] < 0.05


def test_color_api_and_exports(indexed_project, tmp_settings):
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    from backend.planner import AIPlanner, PlanInput
    from backend.planner.types import EditPlan, PlanClip, PlanSection
    from backend.timeline import TimelineBuilder
    ctx = indexed_project
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    pid = ctx.project_id
    # The planner recommends a grade and it becomes the timeline default.
    _, plan = AIPlanner(ctx, settings=tmp_settings).create_plan(
        PlanInput(brief="cozy coffee morning", platform="instagram_reels"))
    assert plan.color_recommendation["look"] == "warm" and plan.hints["grade"]["look"] == "warm"
    v = ctx.repo.list_videos(ctx.project_id)[0]
    plan2 = EditPlan(title="Color test", platform="youtube", target_length="2s",
                     hints={"grade": {"look": "teal_orange", "intensity": 0.8}},
                     sections=[PlanSection(type="hook", label="Hook", target_start=0, target_duration=2,
                                           clips=[PlanClip(video_id=v["id"], filename=v["filename"],
                                                           source_start=0, source_end=2)])])
    tid = TimelineBuilder(ctx).build(plan2).id
    assert client.get(f"/api/projects/{pid}/timelines/{tid}/grade").json()["grade"]["look"] == "teal_orange"
    assert len(client.get("/api/color/looks").json()) == len(color.LOOKS)
    lut = color.export_cube({"look": "vintage", "match": False}, Path(ctx.cache_path) / "tmp.cube", level=4)
    with lut.open("rb") as f:
        r = client.post(f"/api/projects/{pid}/luts", files={"lut": ("My LUT.cube", f, "text/plain")})
    assert r.status_code == 200 and r.json()["name"] == "My_LUT.cube"
    r = client.put(f"/api/projects/{pid}/timelines/{tid}/grade",
                   json={"grade": {"look": "warm", "lut": "My_LUT.cube", "exposure": 5}})
    assert r.status_code == 200 and r.json()["grade"]["exposure"] == 1.0  # clamped
    assert client.put(f"/api/projects/{pid}/timelines/{tid}/grade",
                      json={"grade": {"lut": "../../secret.cube"}}).status_code == 400
    prev = client.post(f"/api/projects/{pid}/timelines/{tid}/color/preview", json={"grade": {"look": "moody"}})
    assert prev.status_code == 200 and prev.headers["content-type"] == "image/jpeg" and len(prev.content) > 1000
    rec = client.post(f"/api/projects/{pid}/timelines/{tid}/color/recommend").json()
    assert rec["recommended"]["look"] in color.LOOKS and rec["recommended"]["reasons"]
    lut_out = client.post(f"/api/projects/{pid}/timelines/{tid}/color/lut", json={}).json()
    assert color.validate_cube(Path(lut_out["lut"])) == 36
    xml = client.post(f"/api/projects/{pid}/timelines/{tid}/export").json()
    assert xml["lut"] and Path(xml["lut"]).exists()
    client.post(f"/api/projects/{pid}/timelines/{tid}/render", json={"burn_subtitles": False})
    client.post(f"/api/projects/{pid}/timelines/{tid}/capcut")
    container.worker.drain(pid)
    jobs = client.get(f"/api/projects/{pid}/jobs").json()
    assert all(j["status"] == "completed" for j in jobs if j["job_type"] in ("render", "capcut")), jobs
    files = [f["name"] for f in client.get(f"/api/projects/{pid}/exports").json()]
    assert any(n.endswith("_grade.cube") and "capcut" for n in files)


# ---- Review of the colour grading change ------------------------------------
def test_bad_grade_values_never_crash():
    g = color.normalize_grade({"look": ["x"], "exposure": "abc", "intensity": float("nan"),
                               "lut": {"a": 1}, "warmth": 9})
    assert g["look"] == "none" and g["exposure"] == 0 and g["intensity"] == 0.7
    assert g["lut"] is None and g["warmth"] == 1.0
    assert color.normalize_grade("not a dict")["look"] == "none"


def test_cube_with_bad_numbers_is_rejected(tmp_path):
    p = tmp_path / "x.cube"
    p.write_text("LUT_3D_SIZE 2\n" + "1.0 x 2\n" * 8)
    with pytest.raises(ValueError):
        color.validate_cube(p)


def test_unicode_folders(tmp_path):
    from backend.utils.imageio import uimread, uimwrite
    folder = tmp_path / "Bété Ünïcode"
    folder.mkdir()
    img = np.full((10, 10, 3), 128, np.uint8)
    assert uimwrite(folder / "a.jpg", img) and uimread(folder / "a.jpg").shape == (10, 10, 3)
    cube = color.export_cube({"look": "warm", "match": False}, folder / "warm.cube", level=4)
    assert color.validate_cube(cube) == 16


def test_preview_repeated_and_render_job_keeps_its_grade(indexed_project):
    import threading
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    from backend.planner.types import EditPlan, PlanClip, PlanSection
    from backend.timeline import TimelineBuilder
    ctx = indexed_project
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    pid = ctx.project_id
    v = ctx.repo.list_videos(pid)[0]
    tid = TimelineBuilder(ctx).build(EditPlan(
        title="P", platform="youtube", target_length="2s",
        sections=[PlanSection(type="hook", label="Hook", target_start=0, target_duration=2,
                              clips=[PlanClip(video_id=v["id"], filename=v["filename"],
                                              source_start=0, source_end=2)])])).id
    for _ in range(9):  # used to delete the new image ~1 in 6 times once >5 existed
        r = client.post(f"/api/projects/{pid}/timelines/{tid}/color/preview", json={"grade": {"look": "film"}})
        assert r.status_code == 200
    # A queued render keeps the grade it was queued with.
    client.post(f"/api/projects/{pid}/timelines/{tid}/render",
                json={"burn_subtitles": False, "grade": {"look": "black_white", "intensity": 1}})
    client.put(f"/api/projects/{pid}/timelines/{tid}/grade", json={"grade": {"look": "vibrant"}})
    job = [j for j in client.get(f"/api/projects/{pid}/jobs").json() if j["job_type"] == "render"][0]
    assert job["payload"]["grade"]["look"] == "black_white"
    # Invalid re-upload under an existing name keeps the good LUT.
    good = color.export_cube({"look": "warm", "match": False}, Path(ctx.cache_path) / "g.cube", level=4)
    with good.open("rb") as f:
        assert client.post(f"/api/projects/{pid}/luts", files={"lut": ("keep.cube", f)}).status_code == 200
    r = client.post(f"/api/projects/{pid}/luts", files={"lut": ("keep.cube", b"LUT_3D_SIZE 2\nnope\n")})
    assert r.status_code == 400
    assert color.validate_cube(Path(ctx.cache_path) / "luts" / "keep.cube") == 16
    # Concurrent hint updates don't lose keys.
    threads = [threading.Thread(target=ctx.repo.update_timeline_hints, args=(tid,), kwargs={f"k{i}": i})
               for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    hints = ctx.repo.get_timeline(tid)["timeline"]["hints"]
    assert all(hints.get(f"k{i}") == i for i in range(8))
