"""Style templates: learn an editing style from an inspiration video, or use a
built-in "director" preset, and turn it into numbers the planner follows.

Only the *style* is learned (rhythm, hook speed, length, captions, structure,
mood). No footage or audio from the inspiration is ever used in an edit.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import cv2
import numpy as np

from backend.logging import get_logger
from backend.utils.media_tools import detect_cuts, detect_silences, mean_volume_db
from backend.utils.imageio import cv_path, uimread, uimwrite  # noqa: F401

log = get_logger("style")

PRESETS: dict[str, dict] = {
    "fast_tiktok": {
        "name": "Fast TikTok", "vertical": True, "duration": 25, "avg_shot": 1.6,
        "first_cut": 1.0, "captions": True, "remove_silences": True, "broll_ratio": 0.4,
        "energy": "high", "summary": "Hook in the first second, a cut every 1-2 s, big captions, no pauses.",
    },
    "cinematic": {
        "name": "Cinematic", "vertical": False, "duration": 90, "avg_shot": 4.5,
        "first_cut": 4.0, "captions": False, "remove_silences": False, "broll_ratio": 0.7,
        "energy": "calm", "summary": "Long, beautiful shots, room to breathe, visuals carry the story.",
    },
    "documentary": {
        "name": "Documentary", "vertical": False, "duration": 300, "avg_shot": 5.0,
        "first_cut": 6.0, "captions": True, "remove_silences": False, "broll_ratio": 0.5,
        "energy": "medium", "summary": "Interview + B-roll over the words, steady pace, clear subtitles.",
    },
    "tech_youtube": {
        "name": "Tech YouTube", "vertical": False, "duration": 600, "avg_shot": 3.5,
        "first_cut": 2.0, "captions": False, "remove_silences": True, "broll_ratio": 0.35,
        "energy": "medium", "summary": "Talking head with jump cuts, frequent screen/B-roll cutaways.",
    },
    "vlog": {
        "name": "Vlog", "vertical": False, "duration": 480, "avg_shot": 3.0,
        "first_cut": 2.0, "captions": False, "remove_silences": True, "broll_ratio": 0.5,
        "energy": "medium", "summary": "Personal, fast jump cuts, lots of everyday B-roll.",
    },
    "podcast_clip": {
        "name": "Podcast clip", "vertical": True, "duration": 45, "avg_shot": 6.0,
        "first_cut": 3.0, "captions": True, "remove_silences": True, "broll_ratio": 0.1,
        "energy": "medium", "summary": "One strong statement, word-by-word captions, few cuts.",
    },
}


def _as_number(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def _as_bool(v) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "yes"):
        return True
    if isinstance(v, str) and v.strip().lower() in ("false", "no"):
        return False
    return None


def _str_list(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v if isinstance(x, (str, int, float))] if isinstance(v, list) else []


def preset_templates() -> list[dict]:
    return [{"id": f"preset:{k}", "source": "preset", **v} for k, v in PRESETS.items()]


def _probe(path: str | Path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe was not found")
    out = subprocess.run([exe, "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,width,height", "-of", "json",
                          str(path)], capture_output=True, text=True, timeout=120).stdout
    data = json.loads(out or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    return {"duration": float(data.get("format", {}).get("duration") or 0),
            "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
            "has_audio": any(s.get("codec_type") == "audio" for s in streams)}


def _sample_frames(path: str | Path, duration: float, count: int, out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(cv_path(path))
    paths = []
    try:
        for i in range(count):
            t = duration * (i + 0.5) / count
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            h, w = frame.shape[:2]
            if w > 512:
                frame = cv2.resize(frame, (512, int(h * 512 / w)))
            p = out_dir / f"insp_{i:02d}.jpg"
            uimwrite(str(p), frame)
            paths.append(str(p))
    finally:
        cap.release()
    return paths


def _color_profile(frame_paths: list[str]) -> dict:
    """Average colour character of the inspiration + the closest built-in look."""
    from backend.creative.color import closest_look, frame_stats
    stats = [frame_stats(img) for img in (uimread(p) for p in frame_paths) if img is not None]
    if not stats:
        return {}
    prof = {k: round(float(np.mean([s[k] for s in stats])), 3)
            for k in ("brightness", "contrast", "saturation", "warmth")}
    prof["look"] = closest_look(prof)
    return prof


def captions_likely(frame_paths: list[str]) -> bool:
    """Burned-in captions: bright, high-contrast text strokes in the lower
    part of many frames (and not just a bright sky)."""
    hits = 0
    for p in frame_paths:
        img = uimread(p)
        if img is None:
            continue
        h = img.shape[0]
        band = cv2.cvtColor(img[int(h * 0.45):int(h * 0.92)], cv2.COLOR_BGR2GRAY)
        bright = band > 225
        edges = cv2.Canny(band, 100, 200) > 0
        ratio = bright.mean()
        edge_near_bright = (cv2.dilate(bright.astype(np.uint8), np.ones((3, 3))) > 0) & edges
        if 0.003 < ratio < 0.12 and edge_near_bright.mean() > 0.004:
            hits += 1
    return bool(frame_paths) and hits >= max(2, len(frame_paths) * 0.4)


def _energy(avg_shot: float, loudness: float | None) -> str:
    score = (2 if avg_shot < 2 else 1 if avg_shot < 4 else 0) + \
            (1 if loudness is not None and loudness > -20 else 0)
    return "high" if score >= 2 else "medium" if score == 1 else "calm"


INSPIRATION_PROMPT = """You are a video editor studying an inspiration video to copy its STYLE
(not its content). {context}
Return ONLY JSON:
{{"hook_technique": "how the first 3 seconds grab attention",
 "structure": [{{"label": "Hook|Setup|Build-up|Payoff|Call to action|...", "start": seconds, "end": seconds, "what": "..."}}],
 "caption_style": "none | word-by-word | sentence | big keywords; colours/position",
 "mood": "...", "music": "type of music/sound design if any",
 "techniques": ["editing techniques: jump cuts, zooms, B-roll, text pop-ups, transitions..."],
 "pacing_summary": "one sentence", "why_it_works": "one or two sentences",
 "how_to_recreate": ["3-5 concrete instructions for an editor"],
 "estimates": {{"duration_seconds": n, "avg_shot_seconds": n, "first_cut_seconds": n,
               "captions": true/false, "vertical": true/false, "speech_ratio": 0-1}}}}"""


def analyze_inspiration(*, video_path: str | None = None, youtube_url: str | None = None,
                        name: str = "", gemini=None, work_dir: Path | None = None) -> dict:
    """Build a style template from a video file and/or a YouTube link."""
    if not video_path and not youtube_url:
        raise ValueError("Give an inspiration video file or a YouTube link")
    tpl: dict = {"id": uuid.uuid4().hex, "name": name or "Inspiration",
                 "source": "video" if video_path else "youtube", "created_at": time.time(),
                 "ai": {}, "measured": bool(video_path)}
    tmp = Path(work_dir or tempfile.mkdtemp(prefix="visionai-insp-"))
    try:
        return _analyze(tpl, tmp, video_path, youtube_url, gemini)
    finally:
        if work_dir is None:
            shutil.rmtree(tmp, ignore_errors=True)


def _analyze(tpl: dict, tmp: Path, video_path, youtube_url, gemini) -> dict:
    frames: list[str] = []
    if video_path:
        info = _probe(video_path)
        if info["duration"] <= 0:
            raise ValueError("Could not read that video")
        cuts = [c for c in detect_cuts(video_path) if c < info["duration"] - 0.1]
        bounds = [0.0] + cuts + [info["duration"]]
        shots = [b - a for a, b in zip(bounds, bounds[1:]) if b - a > 0.05]
        silences = detect_silences(video_path) if info["has_audio"] else []
        silent = sum(min(e, info["duration"]) - s for s, e in silences)
        loud = mean_volume_db(video_path) if info["has_audio"] else None
        frames = _sample_frames(video_path, info["duration"], 10, tmp)
        tpl["color"] = _color_profile(frames)
        tpl.update({
            "duration": round(info["duration"], 1),
            "vertical": info["height"] > info["width"],
            "aspect": f"{info['width']}x{info['height']}",
            "cuts": len(cuts),
            "avg_shot": round(sum(shots) / len(shots), 2) if shots else round(info["duration"], 2),
            "min_shot": round(min(shots), 2) if shots else None,
            "max_shot": round(max(shots), 2) if shots else None,
            "first_cut": round(cuts[0], 2) if cuts else round(info["duration"], 2),
            "cuts_per_10s": round(10 * len(cuts) / info["duration"], 1),
            "speech_ratio": round(max(0.0, 1 - silent / info["duration"]), 2) if info["has_audio"] else 0.0,
            "loudness_db": loud,
            "captions": captions_likely(frames),
        })
        tpl["energy"] = _energy(tpl["avg_shot"], loud)
    if gemini is not None and getattr(gemini, "available", False):
        context = ""
        if video_path:
            context = ("The images are evenly spaced frames. Measured facts: "
                       + json.dumps({k: tpl.get(k) for k in ("duration", "vertical", "avg_shot",
                                                              "first_cut", "cuts", "speech_ratio",
                                                              "captions")}))
        try:
            extra = [{"file_data": {"file_uri": youtube_url}}] if youtube_url else None
            data = gemini.generate_json(INSPIRATION_PROMPT.format(context=context),
                                        images=frames or None, extra_parts=extra,
                                        temperature=0.2, max_tokens=3000)
            if isinstance(data, dict):
                for key in ("techniques", "how_to_recreate"):
                    data[key] = _str_list(data.get(key))
                if not isinstance(data.get("structure"), list):
                    data["structure"] = []
                tpl["ai"] = data
                est = data.get("estimates") if isinstance(data.get("estimates"), dict) else {}
                for key, src, conv in (("duration", "duration_seconds", _as_number),
                                       ("avg_shot", "avg_shot_seconds", _as_number),
                                       ("first_cut", "first_cut_seconds", _as_number),
                                       ("captions", "captions", _as_bool),
                                       ("vertical", "vertical", _as_bool),
                                       ("speech_ratio", "speech_ratio", _as_number)):
                    value = conv(est.get(src))
                    if tpl.get(key) is None and value is not None:
                        tpl[key] = value
        except Exception as exc:  # noqa: BLE001
            log.warning("gemini inspiration analysis failed", extra={"error": str(exc)})
            tpl["ai_error"] = str(exc)[:300]
    elif youtube_url and not video_path:
        raise ValueError("Reading a YouTube link needs a Gemini key (Settings). "
                         "Or save the video and upload the file.")
    if youtube_url and not tpl.get("duration") and not tpl.get("ai"):
        raise ValueError(f"Gemini could not read that link: {tpl.get('ai_error', 'no answer')}")
    tpl.setdefault("avg_shot", 3.0)
    tpl.setdefault("first_cut", 2.0)
    tpl.setdefault("captions", False)
    tpl.setdefault("vertical", False)
    tpl.setdefault("speech_ratio", 0.5)
    tpl["energy"] = tpl.get("energy") or _energy(float(tpl["avg_shot"] or 3), None)
    sr = float(tpl.get("speech_ratio") or 0)
    tpl["remove_silences"] = bool(sr > 0.5 and float(tpl["avg_shot"] or 9) < 4)
    tpl["broll_ratio"] = round(min(0.8, max(0.1, 1 - sr)) if sr else 0.6, 2)
    tpl["summary"] = summarize(tpl)
    return tpl


def summarize(tpl: dict) -> str:
    parts = []
    if tpl.get("duration"):
        parts.append(f"{float(tpl['duration']):.0f} s")
    parts.append("vertical" if tpl.get("vertical") else "horizontal")
    if tpl.get("avg_shot"):
        parts.append(f"a cut every {float(tpl['avg_shot']):.1f} s")
    if tpl.get("first_cut") is not None:
        parts.append(f"first cut at {float(tpl['first_cut']):.1f} s")
    parts.append("captions on" if tpl.get("captions") else "no captions")
    if tpl.get("speech_ratio") is not None and tpl.get("measured"):
        parts.append(f"sound/speech {float(tpl['speech_ratio']) * 100:.0f}% of the time")
    if tpl.get("energy"):
        parts.append(f"{tpl['energy']} energy")
    if (tpl.get("color") or {}).get("look"):
        from backend.creative.color import LOOKS
        parts.append(f"colours: {LOOKS[tpl['color']['look']]['label'].lower()}")
    return ", ".join(parts)


def pacing_from_template(tpl: dict) -> tuple[float, float]:
    """(min, max) seconds between visual changes that copies the template."""
    avg = max(0.6, float(tpl.get("avg_shot") or 3.0))
    return (round(max(0.5, avg * 0.6), 2), round(max(0.9, avg * 1.4), 2))


def apply_template_hints(tpl: dict) -> dict:
    """Render/timeline hints carried on the plan."""
    return {"style_name": tpl.get("name", ""), "style_id": tpl.get("id", ""),
            "burn_subtitles": bool(tpl.get("captions")),
            "remove_silences": bool(tpl.get("remove_silences")),
            "broll_ratio": float(tpl.get("broll_ratio") or 0.4),
            "vertical": bool(tpl.get("vertical"))}
