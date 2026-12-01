"""Colour grading: looks, manual adjustments, LUTs, shot matching, recommendations.

A *grade* is a small dict stored on the timeline (``timeline.hints["grade"]``):

    {"look": "teal_orange", "intensity": 0.7,
     "exposure": 0.0, "contrast": 0.0, "saturation": 0.0, "warmth": 0.0,   # -1..1
     "match": true,            # even out brightness / white balance between clips
     "lut": "my_look.cube"}    # optional user LUT (project's luts folder)

Everything is done with ffmpeg filters (eq, colorbalance, curves, hue, lut3d), so
it works offline and identically on Windows. Any grade can also be exported as
a .cube LUT for DaVinci Resolve or CapCut.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from backend.logging import get_logger
from backend.utils.imageio import uimread, uimwrite  # noqa: F401

log = get_logger("color")

LOOKS: dict[str, dict] = {
    "none": {"label": "No look (original colours)", "about": "Only corrections, no style."},
    "natural": {"label": "Natural", "about": "Clean, slightly richer contrast and colour."},
    "warm": {"label": "Warm", "about": "Golden, friendly, sunny — food, travel, lifestyle."},
    "cool": {"label": "Cool", "about": "Fresh, blue-ish, modern — tech, winter, calm."},
    "teal_orange": {"label": "Cinematic (teal & orange)",
                    "about": "Teal shadows, warm skin and highlights — the film look."},
    "film": {"label": "Film", "about": "Soft lifted blacks, gentle colours, analogue feel."},
    "moody": {"label": "Moody", "about": "Darker, desaturated, dramatic."},
    "vibrant": {"label": "Vibrant", "about": "Punchy colours that pop on phones."},
    "black_white": {"label": "Black & white", "about": "Timeless, high-contrast monochrome."},
    "vintage": {"label": "Vintage", "about": "Faded, warm, retro."},
}

DEFAULT_GRADE = {"look": "none", "intensity": 0.7, "exposure": 0.0, "contrast": 0.0,
                 "saturation": 0.0, "warmth": 0.0, "match": True, "lut": None}


def _f(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".") if abs(x) > 1e-6 else "0"


def normalize_grade(grade: dict | None) -> dict:
    g = dict(DEFAULT_GRADE)
    src = grade if isinstance(grade, dict) else {}

    def num(key, lo, hi):
        try:
            v = float(src.get(key, g[key]) or 0)
        except (TypeError, ValueError):
            v = float(DEFAULT_GRADE[key])
        return max(lo, min(hi, v)) if v == v else float(DEFAULT_GRADE[key])  # NaN guard
    look = src.get("look", "none")
    g["look"] = look if isinstance(look, str) and look in LOOKS else "none"
    g["intensity"] = num("intensity", 0.0, 1.0)
    for k in ("exposure", "contrast", "saturation", "warmth"):
        g[k] = num(k, -1.0, 1.0)
    g["match"] = bool(src.get("match", True))
    lut = src.get("lut")
    g["lut"] = Path(lut).name if isinstance(lut, str) and lut.strip() else None
    return g


def look_filters(look: str, t: float) -> list[str]:
    """ffmpeg filters for a look at intensity t (0..1)."""
    if look in ("none", None) or t <= 0:
        return []
    cb = lambda **k: "colorbalance=" + ":".join(f"{a}={_f(b * t)}" for a, b in k.items())  # noqa: E731
    if look == "natural":
        return [f"eq=contrast={_f(1 + 0.08 * t)}:saturation={_f(1 + 0.08 * t)}"]
    if look == "warm":
        return [cb(rs=0.05, bs=-0.05, rm=0.06, gm=0.01, bm=-0.06, rh=0.03, bh=-0.04),
                f"eq=saturation={_f(1 + 0.1 * t)}"]
    if look == "cool":
        return [cb(rs=-0.05, bs=0.06, rm=-0.04, bm=0.05, rh=-0.02, bh=0.03),
                f"eq=contrast={_f(1 + 0.05 * t)}:saturation={_f(1 - 0.05 * t)}"]
    if look == "teal_orange":
        return [cb(rs=-0.08, gs=0.02, bs=0.1, rm=0.04, bm=-0.04, rh=0.08, gh=0.02, bh=-0.08),
                f"eq=contrast={_f(1 + 0.12 * t)}:saturation={_f(1 + 0.06 * t)}"]
    if look == "film":
        return [f"curves=all='0/{_f(0.07 * t)} 0.5/0.5 1/{_f(1 - 0.05 * t)}'",
                cb(rm=0.02, bm=-0.02, bs=0.02), f"eq=saturation={_f(1 - 0.12 * t)}"]
    if look == "moody":
        return [f"eq=contrast={_f(1 + 0.15 * t)}:saturation={_f(1 - 0.3 * t)}:brightness={_f(-0.04 * t)}",
                cb(bs=0.05, gs=0.01)]
    if look == "vibrant":
        return [f"eq=saturation={_f(1 + 0.35 * t)}:contrast={_f(1 + 0.08 * t)}"]
    if look == "black_white":
        return [f"hue=s={_f(1 - t)}", f"eq=contrast={_f(1 + 0.15 * t)}"]
    if look == "vintage":
        return [f"curves=all='0/{_f(0.08 * t)} 1/{_f(1 - 0.08 * t)}'",
                cb(rs=0.04, bs=-0.06, rm=0.05, bm=-0.05),
                f"eq=saturation={_f(1 - 0.2 * t)}"]
    return []


def adjustment_filters(g: dict) -> list[str]:
    out = []
    if g["exposure"] or g["contrast"] or g["saturation"]:
        out.append(f"eq=brightness={_f(0.15 * g['exposure'])}:contrast={_f(1 + 0.4 * g['contrast'])}"
                   f":saturation={_f(max(0.0, 1 + g['saturation']))}")
    if g["warmth"]:
        w = g["warmth"]
        out.append(f"colorbalance=rs={_f(0.06 * w)}:bs={_f(-0.06 * w)}:rm={_f(0.08 * w)}"
                   f":bm={_f(-0.08 * w)}")
    return out


def escape_filter_path(path: str) -> str:
    """A file path as an unquoted filter option value, escaped for both ffmpeg
    levels (option value, then filter graph) — handles Windows drive colons,
    spaces, apostrophes (e.g. a user folder "Betel's"), commas and brackets."""
    p = str(Path(path).resolve()).replace("\\", "/")
    for ch in ("\\", ":", "'"):            # level 1: option value
        p = p.replace(ch, "\\" + ch)
    for ch in ("\\", "'", "[", "]", ",", ";"):   # level 2: filter graph
        p = p.replace(ch, "\\" + ch)
    return p


def grade_filters(grade: dict | None, *, lut_path: str | None = None,
                  correction: dict | None = None) -> list[str]:
    """Full chain for one clip: shot-match correction, look, adjustments, LUT."""
    g = normalize_grade(grade)
    chain: list[str] = []
    if correction and g["match"]:
        chain += correction_filters(correction)
    chain += look_filters(g["look"], g["intensity"])
    chain += adjustment_filters(g)
    if lut_path:
        chain.append(f"lut3d=file={escape_filter_path(lut_path)}")
    return chain


def is_identity(grade: dict | None, lut_path: str | None = None) -> bool:
    g = normalize_grade(grade)
    return not lut_path and not g["match"] and not look_filters(g["look"], g["intensity"]) \
        and not adjustment_filters(g)


# ---- Measuring footage --------------------------------------------------------
def frame_stats(img_bgr) -> dict:
    """Brightness, contrast, saturation and colour cast of one frame (0..1)."""
    img = img_bgr.astype(np.float32) / 255.0
    b, g, r = img[..., 0].mean(), img[..., 1].mean(), img[..., 2].mean()
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    return {"brightness": float(gray.mean()), "contrast": float(gray.std()),
            "saturation": float(hsv[..., 1].mean() / 255.0),
            "warmth": float(r - b), "green_cast": float(g - (r + b) / 2),
            "r": float(r), "g": float(g), "b": float(b)}


def clip_stats(video_path: str, t: float) -> dict | None:
    from backend.creative.thumbnails import grab_frame
    frame = grab_frame(video_path, t)
    if frame is None:
        return None
    h, w = frame.shape[:2]
    if w > 480:
        frame = cv2.resize(frame, (480, int(h * 480 / w)), interpolation=cv2.INTER_AREA)
    return frame_stats(frame)


def match_corrections(stats: dict[str, dict]) -> dict[str, dict]:
    """Per-clip corrections that pull every clip toward the edit's *typical*
    brightness, colour cast and saturation, so the clips look like one video.
    Clips are matched to each other — not to neutral grey — so an intentional
    look (a warm sunset project, a blue night scene) is kept. One clip = no change."""
    valid = {k: s for k, s in stats.items() if s}
    if len(valid) < 2:
        return {k: {"brightness": 0.0, "rm": 0.0, "gm": 0.0, "bm": 0.0, "saturation": 1.0}
                for k in valid}

    def cast(s: dict) -> tuple[float, float, float]:
        mean = (s["r"] + s["g"] + s["b"]) / 3
        return s["r"] - mean, s["g"] - mean, s["b"] - mean
    casts = {k: cast(s) for k, s in valid.items()}
    target_cast = [float(np.median([c[i] for c in casts.values()])) for i in range(3)]
    target_y = float(np.median([s["brightness"] for s in valid.values()]))
    target_sat = float(np.median([s["saturation"] for s in valid.values()]))
    out = {}
    for key, s in valid.items():
        c = casts[key]
        out[key] = {
            "brightness": float(np.clip((target_y - s["brightness"]) * 0.6, -0.1, 0.1)),
            "rm": float(np.clip((target_cast[0] - c[0]) * 0.6, -0.08, 0.08)),
            "gm": float(np.clip((target_cast[1] - c[1]) * 0.6, -0.08, 0.08)),
            "bm": float(np.clip((target_cast[2] - c[2]) * 0.6, -0.08, 0.08)),
            "saturation": float(np.clip(target_sat / s["saturation"], 0.85, 1.25))
            if s["saturation"] > 0.02 else 1.0,
        }
    return out


def correction_filters(c: dict) -> list[str]:
    out = []
    if abs(c.get("rm", 0)) + abs(c.get("gm", 0)) + abs(c.get("bm", 0)) > 0.004:
        out.append(f"colorbalance=rm={_f(c['rm'])}:gm={_f(c['gm'])}:bm={_f(c['bm'])}")
    if abs(c.get("brightness", 0)) > 0.004 or abs(c.get("saturation", 1) - 1) > 0.02:
        out.append(f"eq=brightness={_f(c['brightness'])}:saturation={_f(c['saturation'])}")
    return out


def timeline_stats(timeline) -> dict[str, dict]:
    """Stats per clip id (frame from the middle of each clip)."""
    out = {}
    for clip in timeline.clips:
        if clip.track.startswith("V"):
            out[clip.id] = clip_stats(clip.source_path, (clip.source_start + clip.source_end) / 2)
    return out


# ---- Recommendation -------------------------------------------------------------
MOOD_WORDS = {
    "warm": {"food", "coffee", "travel", "summer", "sun", "sunset", "family", "cozy", "home",
             "cooking", "love", "friends", "beach"},
    "cool": {"tech", "technology", "code", "coding", "software", "ai", "winter", "snow",
             "science", "future", "app", "computer", "startup"},
    "moody": {"sad", "dark", "fear", "night", "lonely", "struggle", "pain", "lost", "mystery",
              "crime", "rain"},
    "vibrant": {"fun", "happy", "party", "dance", "music", "color", "colour", "kids", "game",
                "energy", "wow", "crazy"},
    "teal_orange": {"cinematic", "film", "movie", "epic", "adventure", "journey", "story"},
    "film": {"documentary", "memories", "nostalgia", "retro", "old"},
}

STYLE_LOOKS = {"cinematic": "teal_orange", "documentary": "film", "tech_youtube": "cool",
               "vlog": "warm", "fast_tiktok": "vibrant", "podcast_clip": "natural"}


def closest_look(profile: dict) -> str:
    """Pick the look whose character matches measured colours (e.g. an inspiration)."""
    sat, warm, con, bri = (profile.get("saturation", 0.35), profile.get("warmth", 0),
                           profile.get("contrast", 0.2), profile.get("brightness", 0.5))
    if sat < 0.06:
        return "black_white"
    if sat < 0.2 and bri < 0.38:
        return "moody"
    if sat > 0.5:
        return "vibrant"
    if warm > 0.06 and con > 0.22:
        return "teal_orange"
    if warm > 0.05:
        return "warm"
    if warm < -0.04:
        return "cool"
    if con < 0.15:
        return "film"
    return "natural"


def recommend_grade(stats: dict[str, dict], *, platform: str = "youtube", text: str = "",
                    style: dict | None = None, gemini=None, frames: list[str] | None = None) -> dict:
    """Suggest a grade from the footage, the story, the style and the platform."""
    valid = [s for s in stats.values() if s]
    reasons: list[str] = []
    adjust = {"exposure": 0.0, "contrast": 0.0, "saturation": 0.0, "warmth": 0.0}
    look, source = "natural", "rules"
    if valid:
        bri = float(np.mean([s["brightness"] for s in valid]))
        sat = float(np.mean([s["saturation"] for s in valid]))
        con = float(np.mean([s["contrast"] for s in valid]))
        warm = float(np.mean([s["warmth"] for s in valid]))
        spread = float(np.std([s["brightness"] for s in valid]))
        if bri < 0.35:
            adjust["exposure"] = round(min(0.6, (0.45 - bri) * 3), 2)
            reasons.append(f"Footage is dark (brightness {bri:.2f}) → exposure up.")
        elif bri > 0.68:
            adjust["exposure"] = round(max(-0.5, (0.55 - bri) * 3), 2)
            reasons.append(f"Footage is bright (brightness {bri:.2f}) → exposure down.")
        if con < 0.14:
            adjust["contrast"] = 0.25
            reasons.append("Flat contrast → a little more contrast.")
        if sat < 0.2:
            adjust["saturation"] = 0.2
            reasons.append("Colours are dull → saturation up.")
        if abs(warm) > 0.08:
            adjust["warmth"] = round(float(np.clip(-warm * 2, -0.4, 0.4)), 2)
            reasons.append("Footage has a " + ("warm/orange" if warm > 0 else "blue") +
                           " cast → balanced.")
        if spread > 0.08 or len(valid) > 1:
            reasons.append("Clips are matched to each other (brightness and white balance).")
    words = set(w.lower().strip(".,!?") for w in text.split())
    style_id = (style or {}).get("id", "")
    if style and style.get("color", {}).get("look"):
        look = style["color"]["look"]
        reasons.insert(0, f"Matches the colours of your inspiration \"{style.get('name', '')}\".")
    elif style_id.startswith("preset:") and STYLE_LOOKS.get(style_id.split(":", 1)[1]):
        look = STYLE_LOOKS[style_id.split(":", 1)[1]]
        reasons.insert(0, f"Fits the {style.get('name', 'chosen')} style.")
    else:
        scores = {k: len(words & v) for k, v in MOOD_WORDS.items()}
        best = max(scores, key=scores.get)
        if scores[best]:
            look = best
            reasons.insert(0, f"Your story/brief suggests a {LOOKS[best]['label'].lower()} feel.")
        elif platform in ("tiktok", "instagram_reels", "youtube_shorts"):
            look = "vibrant"
            reasons.insert(0, "Short-form on phones: punchy colours stand out.")
        else:
            reasons.insert(0, "A clean natural grade suits most videos.")
    rec = {"look": look, "intensity": 0.6 if look != "black_white" else 1.0, "match": True,
           "lut": None, **adjust, "reasons": reasons, "source": source}
    if gemini is not None and getattr(gemini, "available", False) and frames:
        try:
            data = gemini.generate_json(
                "You are a colourist. Look at these frames from one video and recommend a grade. "
                f"Context: platform {platform}; story/brief: {text[:500]!r}. "
                f"Choose look from {list(LOOKS)}. Return ONLY JSON: {{\"look\": \"...\", "
                "\"intensity\": 0-1, \"exposure\": -1..1, \"contrast\": -1..1, \"saturation\": -1..1, "
                "\"warmth\": -1..1, \"reason\": \"one or two sentences\"}",
                images=frames[:4], temperature=0.2)
            if isinstance(data, dict) and data.get("look") in LOOKS:
                for k in ("intensity", "exposure", "contrast", "saturation", "warmth"):
                    v = data.get(k)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        rec[k] = float(v)
                rec["look"] = data["look"]
                if isinstance(data.get("reason"), str):
                    rec["reasons"].insert(0, "AI colourist: " + data["reason"])
                rec["source"] = "gemini+rules"
        except Exception as exc:  # noqa: BLE001
            log.warning("gemini colour advice failed", extra={"error": str(exc)})
    clean = normalize_grade(rec)
    clean.update({"reasons": rec["reasons"], "source": rec["source"]})
    return clean


# ---- LUT export -------------------------------------------------------------------
def export_cube(grade: dict | None, out_path: Path, *, lut_path: str | None = None,
                level: int = 6, title: str = "VisionAI") -> Path:
    """Bake a grade (look + adjustments + optional LUT, no per-clip matching) into a
    .cube 3D LUT (size level², e.g. 36) for DaVinci Resolve or CapCut."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg was not found")
    g = dict(normalize_grade(grade), match=False)
    chain = grade_filters(g, lut_path=lut_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    vf = ",".join(["format=rgb24"] + chain + ["format=rgb24"]) if chain else "format=rgb24"
    # Raw RGB straight from ffmpeg's stdout (no temp image file).
    proc = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                           "-i", f"haldclutsrc={level}", "-frames:v", "1", "-vf", vf,
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                          capture_output=True, timeout=120)
    size = level * level
    if proc.returncode != 0 or len(proc.stdout) < size ** 3 * 3:
        raise RuntimeError(f"Could not make the LUT: {proc.stderr.decode('utf-8', 'replace')[-300:]}")
    rgb = np.frombuffer(proc.stdout[: size ** 3 * 3], dtype=np.uint8).reshape(-1, 3).astype(np.float64) / 255.0
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0",
             "DOMAIN_MAX 1.0 1.0 1.0"]
    # Hald order (red fastest, then green, then blue) is the .cube order.
    lines += [f"{r:.6f} {gr:.6f} {b:.6f}" for r, gr, b in rgb[: size ** 3]]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def validate_cube(path: Path) -> int:
    """Check a .cube file; returns its size or raises ValueError."""
    size = 0
    rows = 0
    with Path(path).open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.upper().startswith("LUT_3D_SIZE"):
                size = int(s.split()[1])
            elif s[0].isdigit() or s[0] in "-.":
                parts = s.split()
                if len(parts) != 3:
                    raise ValueError("Bad LUT line")
                try:
                    [float(x) for x in parts]
                except ValueError as exc:
                    raise ValueError("Bad number in LUT") from exc
                rows += 1
    if size < 2 or size > 128 or rows != size ** 3:
        raise ValueError("Not a valid 3D .cube LUT")
    return size


def preview_image(timeline, grade: dict | None, out_path: Path, *, lut_path: str | None = None,
                  max_clips: int = 3) -> Path:
    """Before / after strip for a few clips (uses ffmpeg, so it matches the render)."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg was not found")
    clips = [c for c in timeline.clips_on("V1")][: max_clips] or \
        [c for c in timeline.clips if c.track.startswith("V")][: max_clips]
    if not clips:
        raise RuntimeError("The timeline has no clips to preview.")
    g = normalize_grade(grade)
    stats = {c.id: clip_stats(c.source_path, (c.source_start + c.source_end) / 2) for c in clips}
    corr = match_corrections(stats) if g["match"] else {}
    rows = []
    for i, c in enumerate(clips):
        t = (c.source_start + c.source_end) / 2
        pair = []
        for kind, chain in (("before", []), ("after", grade_filters(g, lut_path=lut_path,
                                                                    correction=corr.get(c.id)))):
            vf = ",".join(["scale=480:-2"] + chain)
            proc = subprocess.run([exe, "-hide_banner", "-loglevel", "error",
                                   "-ss", f"{t:.3f}", "-i", c.source_path, "-frames:v", "1",
                                   "-vf", vf, "-f", "image2pipe", "-c:v", "png", "-"],
                                  capture_output=True, timeout=120)
            img = cv2.imdecode(np.frombuffer(proc.stdout, np.uint8), cv2.IMREAD_COLOR) \
                if proc.returncode == 0 and proc.stdout else None
            if img is None:
                raise RuntimeError("Preview failed: "
                                   + proc.stderr.decode("utf-8", "replace")[-300:])
            cv2.putText(img, kind.upper(), (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, kind.upper(), (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (255, 255, 255), 2, cv2.LINE_AA)
            pair.append(img)
        h = min(pair[0].shape[0], pair[1].shape[0])
        rows.append(np.hstack([p[:h] for p in pair]))
    width = min(r.shape[1] for r in rows)
    sheet = np.vstack([r[:, :width] for r in rows])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not uimwrite(str(out_path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88]):
        raise RuntimeError("Could not save the preview image")
    return out_path


def describe(grade: dict) -> str:
    g = normalize_grade(grade)
    parts = [LOOKS[g["look"]]["label"] + (f" {g['intensity'] * 100:.0f}%" if g["look"] != "none" else "")]
    for k in ("exposure", "contrast", "saturation", "warmth"):
        if g[k]:
            parts.append(f"{k} {g[k]:+.2f}")
    if g["match"]:
        parts.append("clips matched")
    if g["lut"]:
        parts.append(f"LUT {g['lut']}")
    return ", ".join(parts)


def dumps(grade: dict) -> str:
    return json.dumps(normalize_grade(grade))
