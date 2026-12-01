"""Unicode-safe image read/write.

OpenCV's cv2.imread / cv2.imwrite cannot open paths with non-ASCII characters
on Windows (e.g. a user folder "C:\\Users\\Bété\\..."), returning None / False.
These helpers read and write the bytes with Python and decode/encode in memory.
"""
from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np


def uimread(path, flags: int = cv2.IMREAD_COLOR):
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except (OSError, ValueError):
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, flags)


def uimwrite(path, img, params: list[int] | None = None) -> bool:
    ext = Path(str(path)).suffix or ".png"
    ok, buf = cv2.imencode(ext, img, params or [])
    if not ok:
        return False
    try:
        Path(str(path)).write_bytes(buf.tobytes())
    except OSError:
        return False
    return True


def cv_path(path) -> str:
    """A path OpenCV's VideoCapture can open. On Windows, paths with non-ASCII
    characters are converted to their short 8.3 form (plain ASCII)."""
    s = str(path)
    if os.name != "nt" or s.isascii():
        return s
    try:
        import ctypes
        from ctypes import wintypes
        get_short = ctypes.windll.kernel32.GetShortPathNameW
        get_short.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        buf = ctypes.create_unicode_buffer(32768)
        if get_short(s, buf, 32768):
            return buf.value
    except Exception:  # noqa: BLE001
        pass
    return s
