"""Small ffmpeg-based measurements: cut times, silences, loudness.

Fast and dependency-free (only the ffmpeg executable). Used by video
inspiration analysis and by silence removal in the timeline builder.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg was not found")
    return exe


def detect_cuts(video_path: str | Path, threshold: float = 0.3, timeout: int = 900) -> list[float]:
    """Times (seconds) where the picture changes to a new shot."""
    cmd = [_ffmpeg(), "-hide_banner", "-nostats", "-i", str(video_path), "-an",
           "-vf", f"scale=256:-2,format=rgb24,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    cuts = []
    for line in proc.stderr.splitlines():
        if "showinfo" in line and "pts_time:" in line:
            m = re.search(r"pts_time:([0-9.]+)", line)
            if m:
                cuts.append(round(float(m.group(1)), 3))
    # Merge cuts closer than 0.25 s (flashes, transitions).
    merged: list[float] = []
    for t in sorted(cuts):
        if not merged or t - merged[-1] >= 0.25:
            merged.append(t)
    return merged


def detect_silences(media_path: str | Path, noise_db: float = -35.0, min_seconds: float = 0.4,
                    timeout: int = 900) -> list[tuple[float, float]]:
    """(start, end) of silent stretches in the audio."""
    cmd = [_ffmpeg(), "-hide_banner", "-nostats", "-i", str(media_path), "-vn",
           "-af", f"silencedetect=n={noise_db}dB:d={min_seconds}", "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out: list[tuple[float, float]] = []
    start = None
    for line in proc.stderr.splitlines():
        m = re.search(r"silence_start:\s*(-?[0-9.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
            continue
        m = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m and start is not None:
            out.append((round(start, 3), round(float(m.group(1)), 3)))
            start = None
    if start is not None:
        out.append((round(start, 3), float("inf")))
    return out


def mean_volume_db(media_path: str | Path, timeout: int = 900) -> float | None:
    cmd = [_ffmpeg(), "-hide_banner", "-nostats", "-i", str(media_path), "-vn",
           "-af", "volumedetect", "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    m = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", proc.stderr)
    return float(m.group(1)) if m else None


def cached_silences(cache_dir: str | Path, video_id: str, media_path: str | Path) -> list[tuple[float, float]]:
    """Silences of a project video, computed once and cached as JSON."""
    path = Path(cache_dir) / "silences" / f"{video_id}.json"
    if path.exists():
        try:
            return [tuple(x) for x in json.loads(path.read_text())]
        except (ValueError, OSError):
            pass
    sil = detect_silences(media_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([[a, b if b != float("inf") else 1e9] for a, b in sil]))
    return [(a, b if b != float("inf") else 1e9) for a, b in sil]


def speech_pieces(start: float, end: float, silences: list[tuple[float, float]],
                  min_gap: float = 0.5, keep: float = 0.12, min_piece: float = 0.35
                  ) -> list[tuple[float, float]]:
    """Split [start, end] into the parts that are not silence.

    Silences shorter than ``min_gap`` are kept (natural pauses); ``keep``
    seconds of each long pause stay on both sides so cuts don't clip words.
    """
    pieces: list[tuple[float, float]] = []
    cursor = start
    for s, e in silences:
        if e <= start or s >= end or e - s < min_gap:
            continue
        cut_from, cut_to = max(s + keep, start), min(e - keep, end)
        if cut_to - cut_from <= 0.05:
            continue
        if cut_from - cursor >= min_piece:
            pieces.append((cursor, cut_from))
        elif cut_from - cursor > 0.05:
            # A short word before the pause: keep it (extended to a usable length).
            pieces.append((cursor, min(cursor + min_piece, cut_to)))
            cut_to = max(cut_to, cursor + min_piece)
        cursor = max(cursor, cut_to)
    if end - cursor >= min_piece:
        pieces.append((cursor, end))
    return pieces or [(start, end)]
