# PyInstaller recipe for the VisionAI desktop app.
# Build (from the repository root):  pyinstaller packaging/visionai.spec --noconfirm
# Output: dist/VisionAI/VisionAI(.exe) + supporting files. Put ffmpeg(.exe) and
# ffprobe(.exe) in dist/VisionAI/ffmpeg/ (the GitHub workflow does this).
# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "frontend" / "static"), "frontend/static"),
    (str(ROOT / "config" / "default.yaml"), "config"),
    (str(ROOT / "backend" / "database" / "migrations"), "backend/database/migrations"),
]
binaries = []
hiddenimports = collect_submodules("backend") + collect_submodules("uvicorn") + [
    "multipart", "python_multipart",
]

for pkg in ("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "hf_xet"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as exc:  # optional packages
        print(f"skip {pkg}: {exc}")

# OpenCV face detector data (Haar cascades).
try:
    import cv2
    datas.append((str(Path(cv2.data.haarcascades)), "cv2/data"))
except Exception as exc:
    print(f"no cv2 data: {exc}")

a = Analysis(
    [str(ROOT / "packaging" / "run_visionai.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "skimage", "pytest", "IPython",
              "torch", "tensorflow"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VisionAI",
    console=True,          # the console window shows the address and "close to stop"
    icon=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="VisionAI")
