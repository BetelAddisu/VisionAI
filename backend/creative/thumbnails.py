"""Thumbnail generator: inspired by a reference thumbnail, built from your footage.

1. Read the inspiration thumbnail's style — offline (main colours, brightness,
   saturation, where the face/subject sits) and, if a Gemini key is set, an AI
   description of its layout, text style and mood.
2. Pick the best frames from the project: sharp, well lit, colourful, faces
   preferred (OpenCV face detector, offline). Gemini can choose among them.
3. Compose 1280x720 (YouTube) or 1080x1920 (Shorts/Reels/TikTok covers):
   colour boost, a darkened side for text, 2-4 big words with an outline and
   one accent-coloured word, laid out like the inspiration.

Only real frames from your videos are used — no generated faces or scenes.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from backend.export.fonts import load_font
from backend.logging import get_logger
from backend.planner.platform_rules import normalize_platform, profile_for
from backend.utils.imageio import cv_path, uimread, uimwrite  # noqa: F401

log = get_logger("thumbnails")

DEFAULT_STYLE = {
    "text_color": "#FFFFFF", "outline_color": "#000000", "accent_color": "#FFD400",
    "layout": "auto", "text_case": "upper", "saturation": 1.25, "contrast": 1.15,
    "darken_text_side": True, "mood": "bold",
}


def _hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*[int(max(0, min(255, c))) for c in rgb])


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        return (255, 255, 255)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


_face_cascade = None


def detect_faces(img_bgr) -> list[tuple[int, int, int, int]]:
    global _face_cascade
    if _face_cascade is None:
        try:
            path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            _face_cascade = cv2.CascadeClassifier(str(path))
        except AttributeError:  # OpenCV builds without the classic detector
            _face_cascade = False
    if not _face_cascade or _face_cascade.empty():
        return []
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    min_side = max(24, min(gray.shape) // 12)
    faces = _face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=6,
                                           minSize=(min_side, min_side))
    return [tuple(int(v) for v in f) for f in faces]


def analyze_inspo(path: str | Path, gemini=None) -> dict:
    """Describe the style of an inspiration thumbnail."""
    img = uimread(str(path))
    if img is None:
        raise ValueError("Could not read the inspiration image")
    small = cv2.resize(img, (160, max(8, int(160 * img.shape[0] / img.shape[1]))))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    pixels = small.reshape(-1, 3).astype(np.float32)
    k = 4
    _, labels, centers = cv2.kmeans(pixels, k, None,
                                    (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0),
                                    3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    palette = [_hex(centers[i][::-1]) for i in order]
    # Accent: the most saturated palette colour.
    sat = [cv2.cvtColor(np.uint8([[centers[i]]]), cv2.COLOR_BGR2HSV)[0, 0, 1] for i in order]
    accent = palette[int(np.argmax(sat))]
    faces = detect_faces(img)
    if faces:
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        cx = (x + w / 2) / img.shape[1]
        subject = "left" if cx < 0.4 else ("right" if cx > 0.6 else "center")
    else:
        subject = "unknown"
    style = dict(DEFAULT_STYLE)
    style.update({
        "palette": palette, "accent_color": accent,
        "brightness": round(float(hsv[..., 2].mean() / 255), 2),
        "saturation_level": round(float(hsv[..., 1].mean() / 255), 2),
        "subject_position": subject, "faces": len(faces),
        "layout": {"left": "text_right", "right": "text_left"}.get(subject, "auto"),
        "source": "offline",
    })
    # Match the inspiration's punchiness.
    style["saturation"] = 1.1 + 0.6 * min(1.0, style["saturation_level"] / 0.6)
    if gemini is not None and getattr(gemini, "available", False):
        try:
            data = gemini.generate_json(
                "Describe the design of this YouTube/TikTok thumbnail so it can be imitated. "
                "Return ONLY JSON: {\"layout\": \"text_left|text_right|text_top|text_bottom\", "
                "\"text_color\": \"#RRGGBB\", \"outline_color\": \"#RRGGBB\", "
                "\"accent_color\": \"#RRGGBB\", \"text_case\": \"upper|title\", "
                "\"words_on_thumbnail\": n, \"mood\": \"...\", \"subject\": \"...\", "
                "\"why_it_works\": \"one sentence\"}", images=[str(path)], temperature=0.2)
            if isinstance(data, dict):
                for key in ("layout", "text_color", "outline_color", "accent_color",
                            "text_case", "mood", "why_it_works", "words_on_thumbnail"):
                    if data.get(key):
                        style[key] = data[key]
                style["source"] = "offline+gemini"
        except Exception as exc:  # noqa: BLE001
            log.warning("gemini inspo analysis failed", extra={"error": str(exc)})
    return style


@dataclass
class Candidate:
    video_id: str
    video_path: str
    filename: str
    time: float
    keyframe: str
    score: float
    faces: int


def candidate_frames(ctx, limit: int = 12) -> list[Candidate]:
    rows = ctx.repo.query_all(
        """SELECT vs.video_id, vs.start_time, vs.end_time, vs.keyframe_path, vs.sharpness,
                  v.path, v.filename
           FROM visual_segments vs JOIN videos v ON v.id = vs.video_id
           WHERE v.project_id = ? AND v.available = 1 AND vs.keyframe_path IS NOT NULL;""",
        (ctx.project_id,))
    if not rows:  # fall back to sampled frames from analysis
        rows = ctx.repo.query_all(
            """SELECT f.video_id, f.timestamp AS start_time, f.timestamp AS end_time,
                      f.image_path AS keyframe_path, 0.5 AS sharpness, v.path, v.filename
               FROM frames f JOIN videos v ON v.id = f.video_id
               WHERE v.project_id = ? AND v.available = 1;""", (ctx.project_id,))
    cands: list[Candidate] = []
    for r in rows:
        img = uimread(r["keyframe_path"]) if r["keyframe_path"] else None
        if img is None:
            continue
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        brightness = hsv[..., 2].mean() / 255
        colorful = hsv[..., 1].mean() / 255
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        sharp = min(1.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 500.0)
        faces = detect_faces(img)
        face_bonus = 0.0
        if faces:
            area = max(w * h for _, _, w, h in faces) / (img.shape[0] * img.shape[1])
            face_bonus = 0.6 + min(0.6, area * 4)
        score = (sharp * 1.0 + (1 - abs(brightness - 0.55) * 2) * 0.8 + colorful * 0.6
                 + face_bonus)
        cands.append(Candidate(r["video_id"], r["path"], r["filename"],
                               (r["start_time"] + r["end_time"]) / 2, r["keyframe_path"],
                               float(score), len(faces)))
    cands.sort(key=lambda c: c.score, reverse=True)
    # Prefer variety: at most two candidates per video in the top list.
    picked, per_video = [], {}
    for c in cands:
        if per_video.get(c.video_id, 0) < 2:
            picked.append(c)
            per_video[c.video_id] = per_video.get(c.video_id, 0) + 1
        if len(picked) >= limit:
            break
    return picked


def grab_frame(video_path: str, t: float):
    cap = cv2.VideoCapture(cv_path(video_path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        return frame if ok else None
    finally:
        cap.release()


def compose(frame_bgr, text: str, style: dict, size: tuple[int, int], layout: str = "auto"):
    """Return a PIL image: cropped/boosted frame with big outlined text."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
    W, H = size
    h, w = frame_bgr.shape[:2]
    faces = detect_faces(frame_bgr)
    scale = max(W / w, H / h)
    nw, nh = int(w * scale + 0.5), int(h * scale + 0.5)
    img = cv2.resize(frame_bgr, (nw, nh), interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    # Crop so the main face stays in frame (on the side opposite the text).
    cx, cy = nw / 2, nh / 2
    face_side = "center"
    if faces:
        x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
        cx = (x + fw / 2) * scale
        cy = (y + fh / 2) * scale
    if layout == "auto":
        layout = style.get("layout", "auto")
    vertical = H > W
    if layout in ("auto", None, ""):
        layout = "text_bottom" if vertical else "text_left"
    if not vertical and faces:
        target = W * (0.68 if layout == "text_left" else 0.32 if layout == "text_right" else 0.5)
        face_side = "right" if layout == "text_left" else "left"
    else:
        target = W / 2
    left = int(min(max(0, cx - target), nw - W))
    # Keep a face in the upper part of the frame (never cut off the head).
    top = int(min(max(0, cy - H * 0.38), nh - H)) if faces else int(max(0, (nh - H) / 2))
    img = img[top:top + H, left:left + W]
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    pil = ImageEnhance.Color(pil).enhance(float(style.get("saturation", 1.25)))
    pil = ImageEnhance.Contrast(pil).enhance(float(style.get("contrast", 1.15)))
    pil = pil.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=3))

    # Darken the text side so words pop.
    if style.get("darken_text_side", True):
        grad = Image.new("L", (W, H), 0)
        gd = ImageDraw.Draw(grad)
        steps = 60
        for i in range(steps):
            a = int(170 * (1 - i / steps))
            if layout == "text_left":
                gd.rectangle([i * W * 0.6 / steps, 0, (i + 1) * W * 0.6 / steps, H], fill=a)
            elif layout == "text_right":
                gd.rectangle([W - (i + 1) * W * 0.6 / steps, 0, W - i * W * 0.6 / steps, H], fill=a)
            elif layout == "text_top":
                gd.rectangle([0, i * H * 0.45 / steps, W, (i + 1) * H * 0.45 / steps], fill=a)
            else:
                gd.rectangle([0, H - (i + 1) * H * 0.45 / steps, W, H - i * H * 0.45 / steps], fill=a)
        pil = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), pil, grad)

    words = (text or "").strip()
    if str(style.get("text_case", "upper")).lower() == "upper":
        words = words.upper()
    tokens = words.split()[:5]
    if tokens:
        draw = ImageDraw.Draw(pil)
        # Two lines max; size text to fill ~55% width (horizontal) or ~88% (vertical).
        mid = (len(tokens) + 1) // 2
        lines = [" ".join(tokens[:mid]), " ".join(tokens[mid:])] if len(tokens) > 2 else [" ".join(tokens)]
        lines = [ln for ln in lines if ln]
        max_w = W * (0.88 if vertical or layout in ("text_top", "text_bottom") else 0.55)
        size_px = int(H * (0.11 if vertical else 0.2))
        accent_word = max(tokens, key=len)
        while size_px > 20:
            font = load_font(size_px, "impact")
            stroke = max(3, size_px // 10)
            widths = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke)[2] for ln in lines]
            if max(widths) <= max_w:
                break
            size_px -= 4
        line_h = int(size_px * 1.08)
        block_h = line_h * len(lines)
        if layout == "text_top":
            y = int(H * 0.06)
        elif layout == "text_bottom":
            y = int(H * (0.62 if vertical else 0.94) - block_h)
        else:
            y = int((H - block_h) / 2)
        color = _rgb(style.get("text_color", "#FFFFFF"))
        accent = _rgb(style.get("accent_color", "#FFD400"))
        outline = _rgb(style.get("outline_color", "#000000"))
        for ln, lw in zip(lines, widths):
            if layout == "text_left":
                x = int(W * 0.05)
            elif layout == "text_right":
                x = int(W * 0.95 - lw)
            else:
                x = int((W - lw) / 2)
            for word in ln.split(" "):
                fill = accent if word == accent_word else color
                draw.text((x, y), word, font=font, fill=fill, stroke_width=stroke,
                          stroke_fill=outline)
                x += draw.textbbox((0, 0), word + " ", font=font, stroke_width=stroke)[2] - stroke
            y += line_h
    return pil, {"layout": layout, "faces": len(faces), "face_side": face_side}


def generate_thumbnails(ctx, *, title: str, platform: str = "youtube", text: str = "",
                        inspo_path: str | None = None, count: int = 3, gemini=None,
                        out_dir: Path | None = None) -> dict:
    from backend.creative.virality import thumbnail_words
    from backend.export.davinci import safe_name
    platform = normalize_platform(platform)
    profile = profile_for(platform)
    vertical = profile["aspect"] == "9:16"
    size = (1080, 1920) if vertical else (1280, 720)
    style = analyze_inspo(inspo_path, gemini) if inspo_path else dict(DEFAULT_STYLE, source="default")
    text = (text or "").strip() or thumbnail_words(title)
    cands = candidate_frames(ctx, limit=max(8, count * 3))
    if not cands:
        raise RuntimeError("No analyzed footage yet — analyze your videos first.")
    chosen = cands[:count]
    reason = "best sharpness / light / colour / faces"
    if gemini is not None and getattr(gemini, "available", False) and len(cands) > count:
        try:
            pool = cands[:8]
            data = gemini.generate_json(
                f"These are frames from a creator's footage. Pick the {count} that would make "
                f"the most clickable {profile['label']} thumbnail for the title \"{title}\""
                + (f" in the style: {json.dumps({k: style.get(k) for k in ('layout', 'mood', 'subject')})}" if inspo_path else "")
                + ". Prefer clear faces with emotion, strong subjects and contrast. "
                  "Return ONLY JSON: {\"picks\": [image numbers], \"why\": \"one sentence\"}",
                images=[c.keyframe for c in pool], temperature=0.2)
            picks = [int(i) - 1 for i in (data or {}).get("picks", []) if str(i).isdigit()]
            picks = [p for p in picks if 0 <= p < len(pool)]
            if picks:
                chosen = [pool[p] for p in dict.fromkeys(picks)][:count]
                reason = data.get("why") or "picked by Gemini"
        except Exception as exc:  # noqa: BLE001
            log.warning("gemini frame pick failed", extra={"error": str(exc)})

    out_dir = out_dir or Path(ctx.exports_path) / "thumbnails"
    out_dir.mkdir(parents=True, exist_ok=True)
    layouts = ([style["layout"]] if style.get("layout") not in (None, "", "auto") else []) + \
        (["text_bottom", "text_top", "text_bottom"] if vertical else ["text_left", "text_right", "text_top"])
    results = []
    stem = safe_name(title or text, 40)
    for i, cand in enumerate(chosen):
        frame = grab_frame(cand.video_path, cand.time)
        if frame is None:
            frame = uimread(cand.keyframe)
        if frame is None:
            continue
        img, meta = compose(frame, text, style, size, layouts[i % len(layouts)])
        n = 1
        path = out_dir / f"{stem}_{platform}_{i + 1}.jpg"
        while path.exists():
            n += 1
            path = out_dir / f"{stem}_{platform}_{i + 1}_{n}.jpg"
        img.save(path, quality=92)
        results.append({"path": str(path), "name": path.name, "source": cand.filename,
                        "time": round(cand.time, 2), **meta})
    return {"thumbnails": results, "text": text, "style": style, "why": reason,
            "size": list(size)}
