"""Caption styles for burned-in subtitles.

Every style turns subtitle cues into a list of timed caption *events*; each
event is drawn as one transparent PNG by Pillow (no libass needed, so it works
with any ffmpeg build). Positions keep clear of the platforms' buttons.

Styles: classic (sentence + highlighted key word), bold (2-4 words, current word
coloured), karaoke (line lights up as spoken), pop (one big word at a time),
minimal (small, clean, low).
"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path

from backend.export.fonts import load_font
from backend.timeline.words import estimate_words

STYLES = {
    "classic": "Classic — the sentence, key word highlighted on vertical videos",
    "bold": "Bold — 2-4 words at a time, the spoken word coloured (TikTok style)",
    "karaoke": "Karaoke — the line lights up word by word",
    "pop": "Pop — one big word at a time",
    "minimal": "Minimal — small and clean, low in the frame",
}
WHITE = (255, 255, 255, 255)
ACCENT = (255, 214, 0, 255)
BLACK = (0, 0, 0, 255)

# Where the caption band sits (fraction of frame height) — clear of TikTok/Reels/Shorts
# buttons (right side, bottom ~20 %) on vertical, and of the player bar on horizontal.
POSITION = {
    True: {"classic": 0.60, "bold": 0.60, "karaoke": 0.60, "pop": 0.44, "minimal": 0.70},
    False: {"classic": 0.78, "bold": 0.76, "karaoke": 0.78, "pop": 0.70, "minimal": 0.84},
}


def normalize_style(style: str | None) -> str:
    return style if style in STYLES else "classic"


def band(style: str, width: int, height: int) -> tuple[int, int]:
    """(band height, y position) for a style."""
    vertical = height > width
    h = int(height * (0.22 if vertical else 0.2))
    y = int(height * POSITION[vertical][normalize_style(style)])
    return h, min(y, height - h)


def cue_words(cue: dict) -> list[dict]:
    words = cue.get("words") or []
    if not words:
        words = estimate_words(cue.get("text", ""), float(cue["start"]), float(cue["end"]))
    return [w for w in words if (w.get("w") or "").strip()]


def _chunks(words: list[dict], size: int) -> list[list[dict]]:
    """Groups of up to ``size`` words, ending at punctuation; one extra word is allowed
    so a phrase doesn't leave a single word behind ("so the plan | is,")."""
    punct = re.compile(r"[.!?,;:]$")
    out, cur = [], []
    for k, w in enumerate(words):
        cur.append(w)
        nxt = words[k + 1]["w"] if k + 1 < len(words) else ""
        if punct.search(w["w"]) or len(cur) >= size + 1 or \
                (len(cur) >= size and not punct.search(nxt)):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def events(subs: list[dict], style: str, vertical: bool) -> list[dict]:
    """Timed events: {"start", "end", "kind", "text", "tokens": [(word, colour)], "scale"}."""
    style = normalize_style(style)
    out: list[dict] = []
    for cue in sorted(subs, key=lambda c: float(c["start"])):
        start, end = float(cue["start"]), float(cue["end"])
        if end - start < 0.05:
            continue
        words = cue_words(cue)
        if style in ("classic", "minimal"):
            limit = 7 if vertical else 12
            if len(words) <= limit or not cue.get("words"):
                out.append({"start": start, "end": end, "kind": style, "text": cue["text"]})
            else:
                # Long sentences (Whisper often gives 10+ s) are shown a phrase at a time.
                groups = _chunks(words, limit)
                for g, group in enumerate(groups):
                    s = start if g == 0 else group[0]["s"]
                    e = groups[g + 1][0]["s"] if g + 1 < len(groups) else end
                    out.append({"start": s, "end": e, "kind": style,
                                "text": " ".join(w["w"] for w in group)})
            continue
        if not words:
            out.append({"start": start, "end": end, "kind": "classic", "text": cue["text"]})
            continue
        if style == "bold":
            for group in _chunks(words, 3 if vertical else 5):
                g_end = min(end, group[-1]["e"] + 0.15)
                for i, w in enumerate(group):
                    s = max(start, w["s"]) if i else max(start, group[0]["s"])
                    e = group[i + 1]["s"] if i + 1 < len(group) else g_end
                    out.append({"start": s, "end": e, "kind": "bold",
                                "tokens": [(x["w"].upper(), ACCENT if x is w else WHITE)
                                           for x in group]})
        elif style == "karaoke":
            # long sentences are shown a line-group at a time, so the lit word stays on screen
            groups = _chunks(words, 8 if vertical else 14)
            for gi, group in enumerate(groups):
                nxt = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else end
                for i, w in enumerate(group):
                    s = start if (gi == 0 and i == 0) else w["s"]
                    e = group[i + 1]["s"] if i + 1 < len(group) else nxt
                    out.append({"start": s, "end": e, "kind": "karaoke",
                                "tokens": [(x["w"], ACCENT if k <= i else WHITE)
                                           for k, x in enumerate(group)]})
        elif style == "pop":
            for i, w in enumerate(words):
                s = max(start, w["s"])
                e = words[i + 1]["s"] if i + 1 < len(words) else min(end, w["e"] + 0.3)
                word = w["w"].strip(",;:").upper()
                pop = min(0.08, (e - s) / 2)
                out.append({"start": s, "end": s + pop, "kind": "pop",
                            "tokens": [(word, ACCENT)], "scale": 1.18})
                out.append({"start": s + pop, "end": e, "kind": "pop",
                            "tokens": [(word, WHITE)], "scale": 1.0})
    # No overlaps, in order (a later event wins).
    clean: list[dict] = []
    for ev in sorted(out, key=lambda e: e["start"]):
        if clean and ev["start"] < clean[-1]["end"]:
            clean[-1]["end"] = ev["start"]
            if clean[-1]["end"] - clean[-1]["start"] < 0.02:
                clean.pop()
        if ev["end"] - ev["start"] >= 0.02:
            clean.append(ev)
    return clean


def draw(event: dict, path: Path, width: int, band_h: int, vertical: bool) -> Path:
    """One caption event as a transparent PNG of size width x band_h."""
    if event["kind"] == "classic" or "tokens" not in event:
        from backend.export.render import subtitle_image
        if event["kind"] == "minimal":
            return _draw_tokens([(w, WHITE) for w in event["text"].split()], path, width,
                                band_h, size_frac=0.045 if vertical else 0.03, chars=30 if vertical else 55,
                                stroke_frac=0.08)
        return subtitle_image(event["text"], path, width, vertical, band_h)
    kind = event["kind"]
    if kind == "pop":
        return _draw_tokens(event["tokens"], path, width, band_h,
                            size_frac=(0.11 if vertical else 0.065) * event.get("scale", 1.0),
                            chars=12, stroke_frac=0.1)
    if kind == "bold":
        return _draw_tokens(event["tokens"], path, width, band_h,
                            size_frac=0.075 if vertical else 0.045, chars=16 if vertical else 36,
                            stroke_frac=0.11)
    return _draw_tokens(event["tokens"], path, width, band_h,
                        size_frac=0.06 if vertical else 0.036, chars=24 if vertical else 46,
                        stroke_frac=0.09)


def _draw_tokens(tokens: list[tuple[str, tuple]], path: Path, width: int, band_h: int, *,
                 size_frac: float, chars: int, stroke_frac: float) -> Path:
    from PIL import Image, ImageDraw
    size = max(12, int(width * size_frac))
    font = load_font(size)
    stroke = max(2, int(size * stroke_frac))
    text = " ".join(t for t, _ in tokens)
    lines_txt = textwrap.wrap(text, width=chars)[:3] or [" "]
    # Re-attach colours to the wrapped words (in order).
    colours = iter([c for t, c in tokens for _ in t.split()])
    lines = [[(w, next(colours, WHITE)) for w in ln.split()] for ln in lines_txt]
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    space = probe.textbbox((0, 0), " ", font=font)[2]
    line_h = int(size * 1.25)
    img = Image.new("RGBA", (width, band_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = max(0, (band_h - line_h * len(lines)) // 2)
    for ln in lines:
        widths = [d.textbbox((0, 0), w, font=font, stroke_width=stroke)[2] - stroke for w, _ in ln]
        x = (width - (sum(widths) + space * (len(ln) - 1))) // 2
        for (w, colour), wd in zip(ln, widths):
            d.text((x, y), w, font=font, fill=colour, stroke_width=stroke, stroke_fill=BLACK)
            x += wd + space
        y += line_h
    img.save(path)
    return path
