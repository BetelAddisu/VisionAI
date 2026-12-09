"""End-to-end smoke test of a built VisionAI app (stdlib only).

Starts the packaged executable, generates test videos with the bundled
ffmpeg, and drives the real workflow through the API: index -> analyze
(offline speech + visual models) -> search -> story score -> plan ->
timeline -> render MP4 + DaVinci XML + CapCut pack + thumbnails.

    python packaging/smoke_test.py dist/VisionAI/VisionAI.exe
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

PORT = 12765
BASE = f"http://127.0.0.1:{PORT}/api"


def call(method: str, path: str, body=None, timeout=600):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "null")


def multipart(path: str, fields: dict[str, str], timeout=600, files=None):
    boundary = uuid.uuid4().hex
    body = b"".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in fields.items())
    for k, file_path in (files or {}).items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; '
                 f'filename="{Path(file_path).name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        body += Path(file_path).read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def wait_jobs(pid: str, minutes: float = 20) -> list[dict]:
    end = time.time() + minutes * 60
    while time.time() < end:
        jobs = call("GET", f"/projects/{pid}/jobs")
        if jobs and all(j["status"] not in ("pending", "running") for j in jobs):
            return jobs
        time.sleep(3)
    raise TimeoutError("jobs did not finish")


def step(msg: str) -> None:
    print(f"--- {msg}", flush=True)


def main() -> int:
    exe = Path(sys.argv[1]).resolve()
    # Accented folder names on purpose: Windows user folders like "C:\\Users\\Bété" must work.
    home = Path(tempfile.mkdtemp(prefix="visionai-smoke-Bété-"))
    media = home / "vidéos à monter"
    media.mkdir()
    ffmpeg = exe.parent / "ffmpeg" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    ffmpeg = str(ffmpeg) if ffmpeg.exists() else shutil.which("ffmpeg")
    step(f"making test videos with {ffmpeg}")
    for name, src in (("blue_talk.mp4", "color=c=blue:s=640x360:r=25"),
                      ("pattern.mp4", "testsrc2=s=640x360:r=25"),
                      ("fractal.mp4", "mandelbrot=s=640x360:r=25")):
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", src]
        if name == "blue_talk.mp4":
            cmd += ["-f", "lavfi", "-i", "sine=frequency=300", "-c:a", "aac"]
        cmd += ["-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(media / name)]
        subprocess.run(cmd, check=True)

    cfg = home / "config.yaml"
    cfg.write_text("models:\n  speech: {provider: local, model: tiny}\n"
                   "  vision: {provider: auto}\n  visual_search: {provider: clip}\n",
                   encoding="utf-8")
    env = dict(os.environ, VISIONAI_HOME=str(home), VISIONAI_CONFIG=str(cfg),
               VISIONAI_NO_BROWSER="1", VISIONAI_PORT=str(PORT))
    log = open(home / "app.log", "w", encoding="utf-8")
    proc = subprocess.Popen([str(exe)], env=env, stdout=log, stderr=subprocess.STDOUT)
    ok = False
    try:
        step("waiting for the app to start")
        for _ in range(120):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(1)
        else:
            raise RuntimeError("app did not start")
        assert b"VisionAI" in urllib.request.urlopen(f"http://127.0.0.1:{PORT}/").read()

        step("create project + index + analyze (downloads offline models on first run)")
        pid = call("POST", "/projects", {"name": "Smoke", "folder_path": str(media)})["id"]
        call("POST", f"/projects/{pid}/index")
        jobs = wait_jobs(pid)
        failed = [j for j in jobs if j["status"] != "completed"]
        assert not failed, f"jobs failed: {failed}"
        videos = call("GET", f"/projects/{pid}/videos")
        assert len(videos) == 3, videos
        visual = call("GET", f"/projects/{pid}/videos/{videos[0]['id']}/visual")
        assert visual, "no visual segments"
        providers = call("GET", "/settings/providers")
        print(json.dumps(providers))

        step("search")
        res = call("POST", f"/projects/{pid}/search", {"query": "colorful fractal pattern"})
        assert res["results"] and res["results"][0]["source"] == "visual", res

        step("story score")
        rep = call("POST", f"/projects/{pid}/story/analyze",
                   {"story": "Nobody tells you this. I tried it for 30 days. Follow for part 2.",
                    "platform": "tiktok"})
        assert 0 <= rep["score"] <= 100

        step("video inspiration + director preset")
        insp = multipart(f"/projects/{pid}/inspiration", {"name": "Smoke inspiration"},
                         files={"video": str(media / "pattern.mp4")})
        assert insp.get("summary"), insp
        styles = call("GET", f"/projects/{pid}/styles")
        assert styles["inspirations"] and styles["presets"]

        step("plan + timeline")
        plan = call("POST", f"/projects/{pid}/plan", {
            "brief": "colourful patterns", "script": "A fractal. A test pattern. A blue screen.",
            "platform": "tiktok", "target_length": "9s", "style_id": "preset:fast_tiktok"})
        assert any(s["clips"] for s in plan["plan"]["sections"]), plan
        tl = call("POST", f"/projects/{pid}/timelines", {"session_id": plan["session_id"]})
        tid = tl["timeline_id"]
        kit = call("POST", f"/projects/{pid}/timelines/{tid}/publish-kit")
        assert kit["titles"], kit

        step("colour grading: user LUT (Windows path escaping), grade, preview, LUT export")
        cube = home / "Smoke Warm LUT.cube"
        rows = ["LUT_3D_SIZE 2"] + [f"{min(1, r * 1.0 + 0.05):.3f} {g:.3f} {max(0, b - 0.05):.3f}"
                                    for b in (0, 1) for g in (0, 1) for r in (0, 1)]
        cube.write_text("\n".join(rows) + "\n", encoding="utf-8")
        lut = multipart(f"/projects/{pid}/luts", {}, files={"lut": str(cube)})
        assert lut["size"] == 2, lut
        grade = {"look": "teal_orange", "intensity": 0.8, "warmth": 0.2, "match": True,
                 "lut": lut["name"]}
        call("PUT", f"/projects/{pid}/timelines/{tid}/grade", {"grade": grade})
        req = urllib.request.Request(f"{BASE}/projects/{pid}/timelines/{tid}/color/preview",
                                     data=json.dumps({"grade": grade}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            assert r.headers.get("content-type") == "image/jpeg" and len(r.read()) > 1000
        rec = call("POST", f"/projects/{pid}/timelines/{tid}/color/recommend")
        assert rec["recommended"]["look"], rec
        out_lut = call("POST", f"/projects/{pid}/timelines/{tid}/color/lut", {"grade": grade})
        assert Path(out_lut["lut"]).exists()

        step("render MP4 + CapCut pack + DaVinci XML + thumbnails")
        call("POST", f"/projects/{pid}/timelines/{tid}/render", {"burn_subtitles": True})
        call("POST", f"/projects/{pid}/timelines/{tid}/capcut")
        xml = call("POST", f"/projects/{pid}/timelines/{tid}/export")
        assert Path(xml["xml"]).exists() and xml.get("lut") and Path(xml["lut"]).exists(), xml
        jobs = wait_jobs(pid, 10)
        failed = [j for j in jobs if j["status"] != "completed"]
        assert not failed, f"export jobs failed: {failed}"
        files = call("GET", f"/projects/{pid}/exports")
        names = [f["name"] for f in files]
        assert any(n.endswith("_tiktok.mp4") for n in names), names
        assert any(n.startswith("01_") for n in names), names
        step("posting: status, and a post to a not-connected account fails politely")
        st = call("GET", "/publish/status")
        assert set(st["platforms"]) == {"youtube", "meta", "tiktok"}, st
        mp4 = [f for f in files if f["name"].endswith("_tiktok.mp4")][0]
        call("POST", f"/projects/{pid}/publish", {"destination": "youtube_shorts",
                                                  "export_path": mp4["path"], "title": "Smoke"})
        wait_jobs(pid, 5)
        hist = call("GET", f"/projects/{pid}/publish/history")
        assert hist and hist[0]["status"] == "failed" and "not connected" in hist[0]["message"], hist
        th = multipart(f"/projects/{pid}/thumbnails", {"title": "Smoke test 3 colours",
                                                       "platform": "youtube", "count": "2"})
        assert th["thumbnails"], th
        ok = True
        step("SMOKE TEST PASSED")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        if not ok:
            print("--- app log (last 80 lines)")
            print("\n".join((home / "app.log").read_text(encoding="utf-8", errors="replace")
                            .splitlines()[-80:]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
