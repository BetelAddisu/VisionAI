"""Direct posting, against fake platform APIs (no real network, no real posts)."""
from __future__ import annotations

import json
import re
import time
import urllib.parse

import pytest

from backend.publish import meta, oauth, store, tiktok, youtube
from backend.publish.net import PlatformError, Response
from backend.publish.types import PostRequest


class FakeAPI:
    """Routes (method, url-regex) -> handler(url, headers, body) -> Response."""

    def __init__(self, monkeypatch):
        self.routes, self.calls = [], []
        for mod in (youtube, meta, tiktok, oauth):
            monkeypatch.setattr(mod, "request", self)
        monkeypatch.setattr(time, "sleep", lambda s: None)

    def on(self, method, pattern, handler):
        self.routes.append((method, re.compile(pattern), handler))

    def __call__(self, method, url, *, headers=None, data=None, json_body=None, form=None, **kw):
        body = data() if callable(data) else data
        if body is not None and not isinstance(body, (bytes, bytearray)):
            body = b"".join(body)           # streamed generator -> bytes (test only)
        if json_body is not None:
            body = json.dumps(json_body).encode()
        if form is not None:
            body = urllib.parse.urlencode(form).encode()
        self.calls.append({"method": method, "url": url, "headers": headers or {},
                           "body": body or b"", "form": form, "json": json_body})
        for m, rx, handler in self.routes:
            if m == method and rx.search(url):
                return handler(url, headers or {}, body or b"")
        raise AssertionError(f"unexpected call {method} {url}")


def js(data, status=200, headers=None):
    return Response(status, headers or {}, json.dumps(data).encode())


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "final.mp4"
    p.write_bytes(bytes(range(256)) * 4096)   # 1 MiB of known bytes
    return p


@pytest.fixture
def keys(tmp_settings, monkeypatch):
    from backend.config import secrets
    for k in ("youtube_client_id", "youtube_client_secret", "meta_app_id", "meta_app_secret",
              "tiktok_client_key", "tiktok_client_secret"):
        secrets.set_secret(k, f"test-{k}", tmp_settings)
    return tmp_settings


def test_authorize_urls_and_state(keys):
    yt = oauth.authorize_url("youtube")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(yt).query)
    assert q["client_id"] == ["test-youtube_client_id"]
    assert q["redirect_uri"] == ["http://localhost:12000/api/publish/oauth/youtube/callback"]
    assert "youtube.upload" in q["scope"][0] and q["access_type"] == ["offline"]
    tt = urllib.parse.parse_qs(urllib.parse.urlparse(oauth.authorize_url("tiktok")).query)
    assert len(tt["code_challenge"][0]) == 64 and tt["client_key"] == ["test-tiktok_client_key"]
    with pytest.raises(PlatformError):
        oauth.take_state("forged", "youtube")


def test_youtube_connect_upload_and_private_lock(keys, video, monkeypatch, tmp_path):
    api = FakeAPI(monkeypatch)
    api.on("POST", r"oauth2\.googleapis\.com/token", lambda u, h, b: js(
        {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600}))
    api.on("GET", r"youtube/v3/channels", lambda u, h, b: js(
        {"items": [{"id": "UC1", "snippet": {"title": "Betel Channel"}}]}))
    state = urllib.parse.parse_qs(urllib.parse.urlparse(oauth.authorize_url("youtube")).query)["state"][0]
    data = oauth.finish("youtube", "CODE", state)
    assert data["accounts"][0]["name"] == "Betel Channel"
    assert "access_token" not in json.dumps(store.public_status())  # never exposed

    received = bytearray()
    api.on("POST", r"upload/youtube/v3/videos\?uploadType=resumable",
           lambda u, h, b: Response(200, {"Location": "https://upload.example/session1"}, b""))

    def put(u, h, b):
        start, end, total = map(int, re.match(r"bytes (\d+)-(\d+)/(\d+)", h["Content-Range"]).groups())
        assert start == len(received) and end - start + 1 == len(b)
        received.extend(b)
        if len(received) < total:
            return Response(308, {}, b"")
        return js({"id": "VID1", "status": {"privacyStatus": "private"}})
    api.on("PUT", r"upload\.example/session1", put)
    thumb = tmp_path / "t.jpg"
    thumb.write_bytes(b"jpg")
    api.on("POST", r"thumbnails/set\?videoId=VID1", lambda u, h, b: js({}))
    monkeypatch.setattr(youtube, "CHUNK", 256 * 1024)
    res = youtube.post(PostRequest(destination="youtube_shorts", file_path=str(video),
                                   visibility="public", title="My short", caption="Hi",
                                   tags=["#coffee"], thumbnail_path=str(thumb)))
    assert bytes(received) == video.read_bytes()
    meta_body = json.loads(next(c for c in api.calls if "uploadType=resumable" in c["url"])["body"])
    assert "#Shorts" in meta_body["snippet"]["description"]
    assert meta_body["status"]["privacyStatus"] == "public" and meta_body["snippet"]["tags"] == ["coffee"]
    assert res.visibility_actual == "private" and "locks" in res.message and res.status == "uploaded"
    assert res.url.startswith("https://studio.youtube.com/video/VID1")


def test_youtube_token_refresh(keys, monkeypatch):
    api = FakeAPI(monkeypatch)
    store.save("youtube", {"access_token": "OLD", "refresh_token": "RT", "expires_at": 0})
    api.on("POST", r"oauth2\.googleapis\.com/token", lambda u, h, b: js(
        {"access_token": "NEW", "expires_in": 3600}))
    assert oauth.access_token("youtube") == "NEW"
    assert store.get("youtube")["refresh_token"] == "RT"


def _meta_connected():
    store.save("meta", {"access_token": "UT", "name": "Betel", "pages": [
        {"id": "P1", "name": "Betel Page", "token": "PT", "ig_id": "IG1", "ig_username": "betel"}],
        "accounts": []})


def test_instagram_reel(keys, video, monkeypatch):
    api = FakeAPI(monkeypatch)
    _meta_connected()
    api.on("POST", r"/IG1/media$", lambda u, h, b: js({"id": "C1", "uri": "https://rupload.facebook.com/ig-api-upload/C1"}))
    got = {}

    def rup(u, h, b):
        got.update(h)
        got["bytes"] = b
        return js({"success": True})
    api.on("POST", r"rupload\.facebook\.com/ig-api-upload/C1", rup)
    states = iter(["IN_PROGRESS", "FINISHED"])
    api.on("GET", r"/C1\?fields=status_code", lambda u, h, b: js({"status_code": next(states)}))
    api.on("POST", r"/IG1/media_publish", lambda u, h, b: js({"id": "M1"}))
    api.on("GET", r"/M1\?fields=permalink", lambda u, h, b: js({"permalink": "https://instagram.com/reel/x"}))
    res = meta.post_instagram(PostRequest(destination="instagram", file_path=str(video), caption="Cap #x"))
    create = next(c for c in api.calls if c["url"].endswith("/IG1/media"))
    assert create["form"]["media_type"] == "REELS" and create["form"]["upload_type"] == "resumable"
    assert got["bytes"] == video.read_bytes() and got["offset"] == "0"
    assert got["Authorization"] == "OAuth PT" and got["file_size"] == str(video.stat().st_size)
    assert res.status == "published" and res.url.endswith("/reel/x")


def test_facebook_reel_draft_and_horizontal_video(keys, video, monkeypatch):
    api = FakeAPI(monkeypatch)
    _meta_connected()
    api.on("POST", r"/P1/video_reels", lambda u, h, b: js(
        {"video_id": "V1", "upload_url": "https://rupload.facebook.com/video-upload/V1"}
        if b"upload_phase=start" in b else {"success": True}))
    api.on("POST", r"rupload\.facebook\.com/video-upload/V1", lambda u, h, b: js({"success": True}))
    api.on("GET", r"/V[12]\?fields=status", lambda u, h, b: js({"status": {"video_status": "ready"}}))
    res = meta.post_facebook(PostRequest(destination="facebook", file_path=str(video),
                                         visibility="draft", caption="hello"), vertical=True)
    finish = [c for c in api.calls if c["form"] and c["form"].get("upload_phase") == "finish"][0]
    assert finish["form"]["video_state"] == "DRAFT" and res.status == "draft"
    api.on("POST", r"graph-video\.facebook\.com/.*/P1/videos", lambda u, h, b: js({"id": "V2"}))
    res2 = meta.post_facebook(PostRequest(destination="facebook", file_path=str(video),
                                          visibility="public", title="Long"), vertical=False)
    mp = [c for c in api.calls if "graph-video" in c["url"]][0]
    assert video.read_bytes() in mp["body"] and b'name="published"\r\n\r\ntrue' in mp["body"]
    assert int(mp["headers"]["Content-Length"]) == len(mp["body"]) and res2.status == "published"


def test_meta_no_instagram_professional_account(keys, video, monkeypatch):
    FakeAPI(monkeypatch)
    store.save("meta", {"access_token": "UT", "pages": [{"id": "P1", "name": "Pg", "token": "PT"}]})
    with pytest.raises(PlatformError, match="assisted posting"):
        meta.post_instagram(PostRequest(destination="instagram", file_path=str(video)))


def test_tiktok_drafts_and_unaudited_public(keys, video, monkeypatch):
    api = FakeAPI(monkeypatch)
    store.save("tiktok", {"access_token": "TT", "expires_at": time.time() + 999})
    api.on("POST", r"/inbox/video/init/", lambda u, h, b: js(
        {"data": {"publish_id": "PUB1", "upload_url": "https://upload.tiktok.test/1"}}))
    api.on("PUT", r"upload\.tiktok\.test/1", lambda u, h, b: js({}))
    api.on("POST", r"/status/fetch/", lambda u, h, b: js({"data": {"status": "SEND_TO_USER_INBOX"}}))
    res = tiktok.post(PostRequest(destination="tiktok", file_path=str(video), visibility="drafts"))
    put = [c for c in api.calls if c["method"] == "PUT"][0]
    size = video.stat().st_size
    assert put["headers"]["Content-Range"] == f"bytes 0-{size - 1}/{size}" and put["body"] == video.read_bytes()
    assert res.status == "sent_to_drafts"
    api.on("POST", r"/creator_info/query/", lambda u, h, b: js(
        {"data": {"privacy_level_options": ["SELF_ONLY"]}}))
    with pytest.raises(PlatformError, match="drafts"):
        tiktok.post(PostRequest(destination="tiktok", file_path=str(video), visibility="public"))


def test_tiktok_chunk_math():
    mb = 1024 * 1024
    assert tiktok.chunk_plan(30 * mb) == (30 * mb, 1)
    chunk, count = tiktok.chunk_plan(205 * mb)
    assert chunk == 10 * mb and count == 20      # last chunk carries the extra 5 MB
    assert 205 * mb - chunk * (count - 1) <= 128 * mb


def test_visibility_defaults_are_safe():
    assert PostRequest(destination="youtube", file_path="x").visibility == "private"
    assert PostRequest(destination="tiktok", file_path="x").visibility == "drafts"
    assert PostRequest(destination="facebook", file_path="x", visibility="bogus").visibility == "draft"


def test_publish_api_flow(indexed_project, keys, video, monkeypatch):
    import shutil
    from pathlib import Path
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    from backend.publish import assisted
    ctx = indexed_project
    vid_dir = Path(ctx.exports_path) / "video"
    vid_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(video, vid_dir / "final_tiktok.mp4")
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    st = client.get("/api/publish/status").json()
    assert st["platforms"]["youtube"]["app_keys"] is True
    assert st["platforms"]["meta"]["redirect_uri"].endswith("/api/publish/oauth/meta/callback")
    assert [o["id"] for o in st["destinations"]["tiktok"]["visibility"]][0] == "drafts"
    pid = ctx.project_id
    assert client.post(f"/api/projects/{pid}/publish", json={
        "destination": "tiktok", "export_path": "../../secret.mp4"}).status_code == 404
    api = FakeAPI(monkeypatch)
    store.save("tiktok", {"access_token": "TT", "expires_at": time.time() + 999})
    api.on("POST", r"/inbox/video/init/", lambda u, h, b: js(
        {"data": {"publish_id": "PUB9", "upload_url": "https://upload.tiktok.test/9"}}))
    api.on("PUT", r"upload\.tiktok\.test/9", lambda u, h, b: js({}))
    api.on("POST", r"/status/fetch/", lambda u, h, b: js({"data": {"status": "SEND_TO_USER_INBOX"}}))
    r = client.post(f"/api/projects/{pid}/publish", json={
        "destination": "tiktok", "export_path": "video/final_tiktok.mp4", "caption": "hi #coffee"})
    assert r.status_code == 200 and r.json()["visibility"] == "drafts"
    container.worker.drain(pid)
    hist = client.get(f"/api/projects/{pid}/publish/history").json()
    assert hist[0]["status"] == "sent_to_drafts" and hist[0]["destination"] == "tiktok"
    monkeypatch.setattr(assisted, "reveal_in_file_manager", lambda p: True)
    a = client.post(f"/api/projects/{pid}/publish/assisted", json={
        "destination": "instagram", "export_path": "video/final_tiktok.mp4", "caption": "c"}).json()
    assert a["upload_url"].startswith("https://www.instagram.com") and a["revealed"]
    # Callback with a bad state shows a friendly page, not an error.
    page = client.get("/api/publish/oauth/youtube/callback?code=x&state=bad", headers={"host": "localhost:12000"})
    assert page.status_code == 200 and "Not connected" in page.text


def test_streaming_upload_over_real_http(tmp_path, monkeypatch):
    """file_body / multipart_body stream from disk through urllib to a real server."""
    import http.server
    import threading
    from backend.publish import net
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_PUT(self):
            got["put"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()

        def do_POST(self):
            got["post"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(201)
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/up"
    f = tmp_path / "v.mp4"
    f.write_bytes(bytes(range(256)) * 20000)
    size = f.stat().st_size
    net.request("PUT", url, data=net.file_body(str(f), 1000, 50000),
                headers={"Content-Length": "50000"})
    assert got["put"] == f.read_bytes()[1000:51000]
    body, ctype, length = net.multipart_body({"a": "1"}, "source", str(f), "video/mp4")
    net.request("POST", url, data=body, headers={"Content-Type": ctype, "Content-Length": str(length)})
    assert len(got["post"]) == length and f.read_bytes() in got["post"]
    srv.shutdown()
    assert size > 0


def test_youtube_resumes_after_a_failed_chunk(keys, video, monkeypatch):
    api = FakeAPI(monkeypatch)
    store.save("youtube", {"access_token": "AT", "refresh_token": "RT", "expires_at": time.time() + 999})
    monkeypatch.setattr(youtube, "CHUNK", 256 * 1024)
    api.on("POST", r"uploadType=resumable", lambda u, h, b: Response(200, {"Location": "https://up.example/s"}, b""))
    data = video.read_bytes()
    stored = bytearray()
    fail_once = {"done": False}

    def put(u, h, b):
        if h["Content-Range"].startswith("bytes */"):
            return Response(308, {"Range": f"bytes=0-{len(stored) - 1}"}, b"")
        start = int(h["Content-Range"].split()[1].split("-")[0])
        assert start == len(stored), "must resume exactly where the server stopped"
        if start == 512 * 1024 and not fail_once["done"]:
            fail_once["done"] = True
            stored.extend(b[:1000])          # partial write, then the connection drops
            raise PlatformError("Network error: ConnectionResetError")
        stored.extend(b)
        if len(stored) < len(data):
            return Response(308, {"Range": f"bytes=0-{len(stored) - 1}"}, b"")
        return js({"id": "V9", "status": {"privacyStatus": "private"}})
    api.on("PUT", r"up\.example/s", put)
    res = youtube.post(PostRequest(destination="youtube", file_path=str(video), title="a <b> c"))
    assert bytes(stored) == data and res.remote_id == "V9"
    meta_body = json.loads(next(c for c in api.calls if "uploadType=resumable" in c["url"])["body"])
    assert meta_body["snippet"]["title"] == "a b c"


def test_youtube_tag_and_text_cleaning():
    tags = youtube.clean_tags(["#a,b", "<x>"] + ["t" * 90] * 10)
    assert tags[0] == "a b" and tags[1] == "x" and sum(len(t) for t in tags) <= 500


def test_interrupted_posts_are_never_repeated(indexed_project):
    repo = indexed_project.repo
    pid = indexed_project.project_id
    pj = repo.create_job(project_id=pid, job_type="publish", payload={"destination": "youtube"})
    rj = repo.create_job(project_id=pid, job_type="render", payload={})
    for j in (pj, rj):
        repo.execute("UPDATE jobs SET status='running' WHERE id=?;", (j,))
    repo.requeue_interrupted_jobs()
    assert repo.get_job(pj)["status"] == "failed" and "Interrupted" in repo.get_job(pj)["error"]
    assert repo.get_job(rj)["status"] == "pending"


def test_dropped_connection_is_a_network_error(monkeypatch):
    import urllib.request
    from backend.publish import net
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise ConnectionResetError(10054, "reset by peer")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(PlatformError, match="Network error"):
        net.request("GET", "https://example.invalid/x", retries=2)
    assert len(calls) == 3
    calls.clear()
    with pytest.raises(PlatformError):
        net.request("POST", "https://example.invalid/x", retries=0)
    assert len(calls) == 1


def test_upload_lane_runs_posts_separately(indexed_project, tmp_settings):
    from backend.app_container import AppContainer
    ctx = indexed_project
    container = AppContainer()
    ran = []
    container.worker.register("publish", lambda job, c: ran.append("publish"))
    pid = ctx.project_id
    ctx.repo.create_job(project_id=pid, job_type="publish", payload={})
    # The heavy lane must not take posts; the network lane takes only posts.
    assert container.worker.process_one(pid, "heavy") is True      # the index/analysis jobs
    while container.worker.process_one(pid, "heavy"):
        pass
    assert ran == []
    assert container.worker.process_one(pid, "network") is True and ran == ["publish"]


def test_cross_site_requests_are_refused(tmp_settings):
    from fastapi.testclient import TestClient
    from backend.api import create_app
    from backend.app_container import AppContainer
    container = AppContainer()
    container.autostart_worker = False
    client = TestClient(create_app(container=container))
    assert client.post("/api/publish/disconnect/youtube",
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/publish/disconnect/youtube",
                       headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    ok = client.post("/api/publish/disconnect/youtube",
                     headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"})
    assert ok.status_code == 200
    assert client.get("/api/publish/status", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200
