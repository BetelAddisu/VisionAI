"""Word timings for transcript segments.

New analyses store real word times (Whisper / Groq). Older ones don't: then the
words are spread over the sentence by their length — fine for captions, rough
for cutting (re-analyse a video for exact word times).
"""
from __future__ import annotations

import json
import re


def estimate_words(text: str, start: float, end: float) -> list[dict]:
    tokens = [t for t in re.split(r"\s+", (text or "").strip()) if t]
    if not tokens or end <= start:
        return []
    weights = [len(t) + 2 for t in tokens]
    total = float(sum(weights))
    out, t = [], start
    for tok, wgt in zip(tokens, weights):
        d = (end - start) * wgt / total
        out.append({"w": tok, "s": round(t, 3), "e": round(t + d, 3), "est": True})
        t += d
    return out


def segment_words(row: dict) -> list[dict]:
    """Words of one transcript_segments row: stored ones, else estimated."""
    raw = row.get("words") if hasattr(row, "get") else None
    if raw:
        try:
            words = json.loads(raw) if isinstance(raw, str) else list(raw)
            if words:
                return words
        except (ValueError, TypeError):
            pass
    return estimate_words(row.get("text", ""), float(row["start_time"]), float(row["end_time"]))


def words_between(repo, video_id: str, start: float, end: float) -> list[dict]:
    """All words of a video whose middle lies in [start, end], in order."""
    rows = repo.query_all(
        """SELECT start_time, end_time, text, words FROM transcript_segments
           WHERE video_id = ? AND start_time < ? AND end_time > ? ORDER BY start_time;""",
        (video_id, end, start))
    out = []
    for r in rows:
        for w in segment_words(dict(r)):
            mid = (w["s"] + w["e"]) / 2
            if start <= mid <= end:
                out.append(w)
    return out


def is_estimated(words: list[dict]) -> bool:
    return any(w.get("est") for w in words)
