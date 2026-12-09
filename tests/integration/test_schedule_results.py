"""PRD 08: scheduled posts, YouTube results (fake API), benchmarks, cancel rules."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api(tmp_settings, indexed_project, project_manager, monkeypatch):
    from backend.api import create_app
    from backend.app_container import AppContainer
    import backend.jobs.worker as w
    monkeypatch.setattr(w.JobWorker, "start_background", lambda self, *a, **k: None)
    container = AppContainer()
    container.project_manager = project_manager
    ctx = indexed_project
    out = Path(ctx.exports_path) / "video"
    out.mkdir(parents=True, exist_ok=True)
    (out / "edit_tiktok.mp4").write_bytes(b"\0" * 2048)
    return TestClient(create_app(container)), ctx


def _iso(minutes):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def test_scheduled_post_waits_until_its_time(api):
    from backend.jobs.queue import JobQueue
    c, ctx = api
    pid = ctx.project_id
    for j in ctx.repo.list_jobs(pid):           # indexing queued analysis jobs; clear them
        ctx.repo.update_job(j["id"], status="completed")
    r = c.post(f"/api/projects/{pid}/publish", json={
        "destination": "tiktok", "export_path": "video/edit_tiktok.mp4", "visibility": "drafts",
        "schedule_at": _iso(60)})
    assert r.status_code == 200, r.text
    assert r.json()["scheduled"] == "visionai"
    job_id = r.json()["job_id"]
    assert JobQueue(ctx.repo).claim_next(pid) is None, "must not run before its time"
    sched = c.get(f"/api/projects/{pid}/publish/scheduled").json()
    assert [s["job_id"] for s in sched] == [job_id]
    # Time passes (or VisionAI was closed and opens later): it runs.
    ctx.repo.execute("UPDATE jobs SET run_after = ? WHERE id = ?;", (_iso(-1), job_id))
    claimed = JobQueue(ctx.repo).claim_next(pid)
    assert claimed and claimed["id"] == job_id
    # A started job can't be cancelled.
    assert c.post(f"/api/projects/{pid}/jobs/{job_id}/cancel").status_code == 409


def test_youtube_public_schedule_uses_publish_at_and_cancel(api, monkeypatch):
    c, ctx = api
    pid = ctx.project_id
    r = c.post(f"/api/projects/{pid}/publish", json={
        "destination": "youtube", "export_path": "video/edit_tiktok.mp4", "visibility": "public",
        "schedule_at": _iso(120)})
    assert r.json()["scheduled"] == "youtube"
    job = ctx.repo.get_job(r.json()["job_id"])
    assert job["run_after"] is None and job["payload"]["publish_at"].endswith("Z")
    # Private + schedule -> waits in VisionAI instead.
    r2 = c.post(f"/api/projects/{pid}/publish", json={
        "destination": "youtube", "export_path": "video/edit_tiktok.mp4", "visibility": "private",
        "schedule_at": _iso(120)})
    assert r2.json()["scheduled"] == "visionai"
    assert c.post(f"/api/projects/{pid}/jobs/{r2.json()['job_id']}/cancel").json()["cancelled"]
    for bad in [_iso(-5), _iso(60 * 24 * 365), "2026-13-01T00:00", "2030-01-01T10:00:00"]:
        r = c.post(f"/api/projects/{pid}/publish", json={
            "destination": "tiktok", "export_path": "video/edit_tiktok.mp4", "schedule_at": bad})
        assert r.status_code == 400, bad


def test_youtube_upload_body_with_publish_at(monkeypatch, tmp_path):
    from backend.publish import youtube
    from backend.publish.types import PostRequest
    f = tmp_path / "v.mp4"
    f.write_bytes(b"\0" * 100)
    sent = {}

    class R:
        def __init__(self, status=200, headers=None, body=None):
            self.status, self._h, self._b = status, headers or {}, body

        def header(self, k):
            return self._h.get(k)

        def json(self):
            return self._b

    def fake(method, url, **kw):
        if method == "POST" and "uploadType=resumable" in url:
            sent["body"] = kw["json_body"]
            return R(headers={"Location": "https://up/session"})
        return R(body={"id": "vid1", "status": {"privacyStatus": "private"}})
    monkeypatch.setattr(youtube, "request", fake)
    monkeypatch.setattr(youtube, "access_token", lambda p: "tok")
    res = youtube.post(PostRequest(destination="youtube", file_path=str(f), visibility="public",
                                   publish_at="2027-01-01T10:00:00Z"))
    assert sent["body"]["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                                      "publishAt": "2027-01-01T10:00:00Z"}
    assert "make it public" in res.message


def _fake_fetch(video_id, posted_at=""):
    curve = [{"ratio": r / 10, "watch": w, "relative": 0.5} for r, w in
             enumerate([1.0, 0.8, 0.75, 0.72, 0.70, 0.40, 0.38, 0.36, 0.35, 0.34, 0.33])]
    return {"totals": {"views": 120, "averageViewDuration": 30, "averageViewPercentage": 48.5},
            "curve": curve}


def test_results_match_drops_to_the_edit_and_feed_benchmarks(indexed_project):
    from backend.creative.virality import analyze_edit  # noqa: F401 (route uses it)
    from backend.publish import results as res
    from backend.timeline.models import Timeline, TimelineClip
    ctx = indexed_project
    vid = ctx.repo.list_videos(ctx.project_id)[0]
    tl = Timeline(id="t1", name="My edit", clips=[
        TimelineClip(id="a", video_id=vid["id"], filename="intro.mp4", source_path=vid["path"], track="V1",
                     source_start=0, source_end=40, timeline_start=0, timeline_end=40, label="hook"),
        TimelineClip(id="b", video_id=vid["id"], filename="long_explainer.mp4", source_path=vid["path"],
                     track="V1", source_start=0, source_end=60, timeline_start=40, timeline_end=100,
                     label="body")],
        subtitles=[{"start": 45, "end": 55, "text": "now the boring part"}],
        markers=[{"start": 0, "name": "Hook"}, {"start": 40, "name": "Body"}])
    (Path(ctx.exports_path) / "video").mkdir(parents=True, exist_ok=True)
    f = Path(ctx.exports_path) / "video" / "my_edit.mp4"
    f.write_bytes(b"x")
    ctx.repo.execute("INSERT INTO renders (id, path, timeline_id, platform, timeline_json, created_at) "
                     "VALUES ('r1','video/my_edit.mp4','t1','youtube',?, '2026-12-01');",
                     (json.dumps(tl.to_dict()),))
    ctx.repo.execute("INSERT INTO publish_history (id, destination, file_path, status, remote_id, created_at) "
                     "VALUES ('p1','youtube',?,'uploaded','abc','2026-12-02T10:00:00+00:00');", (str(f),))
    rep = res.results_for(ctx, "p1", fetch=_fake_fetch)
    assert rep["matched_edit"] == "My edit" and rep["views"] == 120
    top = rep["biggest_drops"][0]
    assert top["lost"] == 30.0 and 40 <= top["time"] <= 50
    assert top["on_screen"]["section"] == "Body" and "long_explainer" in top["on_screen"]["main"]
    assert top["on_screen"]["saying"] == "now the boring part"
    assert rep["kept_after_30s"] is not None
    b = res.benchmarks(ctx)
    assert b["videos"] == 1 and b["average_view_percent"] == 48.5
    assert "Your real results" in res.benchmark_notes(b)[0]
    ctx.repo.execute("INSERT INTO publish_history (id, destination, file_path, status, remote_id, created_at) "
                     "VALUES ('p2','tiktok',?,'uploaded','x','2026-12-02');", (str(f),))
    with pytest.raises(res.PlatformError):
        res.results_for(ctx, "p2", fetch=_fake_fetch)


def test_results_permission_error_is_explained(monkeypatch):
    from backend.publish import results as res
    from backend.publish.net import PlatformError

    def refuse(*a, **k):
        raise PlatformError("forbidden", status=403)
    monkeypatch.setattr(res, "request", refuse)
    monkeypatch.setattr(res, "access_token", lambda p: "t")
    with pytest.raises(PlatformError) as e:
        res.fetch_youtube("abc")
    assert "YouTube Analytics API" in str(e.value)


def test_analytics_scope_requested():
    from backend.publish.oauth import SCOPES
    assert "https://www.googleapis.com/auth/yt-analytics.readonly" in SCOPES["youtube"]
