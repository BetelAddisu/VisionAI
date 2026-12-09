"""Desktop launcher: what VisionAI.exe runs.

Starts the local server on a free port, opens the browser, and keeps a small
console window open ("close this window to stop"). Bundled ffmpeg (next to
the app) is put on PATH first.

    VisionAI.exe                 normal start
    VisionAI.exe --self-check    verify the bundle (used by the automated build)
    VisionAI.exe --no-browser    start without opening a browser
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[1]


def _setup_ffmpeg() -> None:
    for candidate in (_bundle_dir() / "ffmpeg", Path(sys.executable).parent / "ffmpeg"):
        if (candidate / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).exists():
            os.environ["PATH"] = str(candidate) + os.pathsep + os.environ.get("PATH", "")
            return
    if sys.platform == "darwin":
        # Apps started from Finder get a minimal PATH without Homebrew, where
        # `brew install ffmpeg` puts ffmpeg (Apple silicon / Intel).
        path = os.environ.get("PATH", "").split(os.pathsep)
        extra = [d for d in ("/opt/homebrew/bin", "/usr/local/bin")
                 if d not in path and Path(d, "ffmpeg").exists()]
        if extra:
            os.environ["PATH"] = os.pathsep.join(extra + path)


def _free_port(preferred: int = 12000) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 50)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No free port found between 12000 and 12049")


def self_check() -> int:
    """Import every heavy dependency and run ffmpeg; exit code 0 = OK."""
    import shutil
    import subprocess
    problems = []
    for mod in ("numpy", "cv2", "onnxruntime", "tokenizers", "huggingface_hub",
                "faster_whisper", "ctranslate2", "PIL", "fastapi", "uvicorn", "yaml"):
        try:
            __import__(mod)
            print(f"ok   import {mod}")
        except Exception as exc:  # noqa: BLE001
            problems.append(f"import {mod}: {exc}")
            print(f"FAIL import {mod}: {exc}")
    import cv2
    if not hasattr(cv2, "CascadeClassifier"):
        problems.append("OpenCV without face detection")
    for tool in ("ffmpeg", "ffprobe"):
        exe = shutil.which(tool)
        if not exe:
            problems.append(f"{tool} not found")
            print(f"FAIL {tool} not found")
            continue
        out = subprocess.run([exe, "-version"], capture_output=True, text=True).stdout.split("\n")[0]
        print(f"ok   {out}")
    from backend.config import get_settings
    s = get_settings()
    print(f"ok   data folder: {s.resolve(s.app.data_dir)}")
    from backend.api.app import STATIC_DIR
    if not (STATIC_DIR / "index.html").exists():
        problems.append(f"UI files missing at {STATIC_DIR}")
    print("SELF-CHECK", "FAILED: " + "; ".join(problems) if problems else "PASSED")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _setup_ffmpeg()
    if "--self-check" in argv:
        return self_check()
    import uvicorn

    from backend.config import get_settings
    settings = get_settings()
    port = _free_port(int(os.environ.get("VISIONAI_PORT", "12000")))
    url = f"http://127.0.0.1:{port}"
    data_dir = settings.resolve(settings.app.data_dir)
    print("=" * 60)
    print("  VisionAI is starting…")
    print(f"  Open in your browser: {url}")
    print(f"  Your projects and exports are saved in: {data_dir}")
    print("  Close this window to stop VisionAI.")
    print("=" * 60, flush=True)

    from backend.main import app
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    if "--no-browser" not in argv and not os.environ.get("VISIONAI_NO_BROWSER"):
        def _open() -> None:
            for _ in range(100):
                if server.started:
                    webbrowser.open(url)
                    return
                time.sleep(0.2)
        threading.Thread(target=_open, daemon=True).start()
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
