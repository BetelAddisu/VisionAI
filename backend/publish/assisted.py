"""Assisted posting for personal accounts (no app may post to them).

VisionAI copies the caption (done in the browser), opens the platform's upload
page, and shows the video file in File Explorer, ready to drag in. Same file,
same quality.
"""
from __future__ import annotations

import os
import subprocess
import sys

UPLOAD_PAGES = {
    "youtube": "https://www.youtube.com/upload",
    "youtube_shorts": "https://www.youtube.com/upload",
    "tiktok": "https://www.tiktok.com/tiktokstudio/upload",
    "instagram": "https://www.instagram.com/",
    "facebook": "https://www.facebook.com/reels/create",
}
HOW = {
    "instagram": "Click + (Create) → Post/Reel, drag the file in, paste the caption (Ctrl+V).",
    "facebook": "Drag the file into the Reel creator, paste the caption (Ctrl+V), choose who can see it.",
    "tiktok": "Drag the file in, paste the caption (Ctrl+V), choose who can watch it, Post.",
    "youtube": "Drag the file in, paste the description (Ctrl+V), choose Public/Unlisted/Private.",
    "youtube_shorts": "Drag the file in (vertical, under 3 min = Short), paste the description.",
}


def reveal_in_file_manager(path: str) -> bool:
    """Open the folder with the file selected (this computer only)."""
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
        return True
    except OSError:
        return False


def prepare(destination: str, file_path: str, caption: str, reveal: bool = True) -> dict:
    return {"upload_url": UPLOAD_PAGES.get(destination, ""), "caption": caption,
            "how": HOW.get(destination, ""),
            "revealed": reveal_in_file_manager(file_path) if reveal else False,
            "file": file_path}
