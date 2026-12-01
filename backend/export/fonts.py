"""Find a bold font for subtitles and thumbnails on Windows, macOS or Linux."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

_CANDIDATES = {
    "bold": [
        # Windows
        r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\seguibl.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\verdanab.ttf",
        # macOS
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc",
        # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    "impact": [
        r"C:\Windows\Fonts\impact.ttf", "/System/Library/Fonts/Supplemental/Impact.ttf",
        "/Library/Fonts/Impact.ttf",
    ],
}


@lru_cache(maxsize=4)
def font_path(style: str = "bold") -> str | None:
    windir = os.environ.get("WINDIR")
    for path in _CANDIDATES.get(style, []) + _CANDIDATES["bold"]:
        if windir and path.lower().startswith(r"c:\windows"):
            path = windir + path[len(r"C:\Windows"):]
        if Path(path).exists():
            return path
    return None


def load_font(size: int, style: str = "bold"):
    from PIL import ImageFont
    path = font_path(style)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1, scalable
    except TypeError:
        return ImageFont.load_default()
