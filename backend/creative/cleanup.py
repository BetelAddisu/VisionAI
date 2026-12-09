"""Clean-up for talking videos: bad takes, filler words, repeated words, long pauses.

``find_cuts`` proposes cuts (shown to the user, each can be unticked);
``apply_cuts`` removes the chosen ones from the main track. Your files are never
changed — only the edit.
"""
from __future__ import annotations

import difflib
import re

from backend.timeline.editing import MIN_CLIP, layout, map_time_through_cuts, split_timeline
from backend.timeline.models import Timeline
from backend.timeline.words import segment_words

FILLERS = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "ah", "ahh", "hmm", "hm", "mm",
           "mhm", "euh", "äh", "ähm", "ehm", "eh"}
STRONG_FILLERS = {"like", "basically", "actually", "literally"}
STRONG_PHRASES = [("you", "know"), ("i", "mean"), ("kind", "of"), ("sort", "of")]
KEEP_GAP = 0.15        # natural pause left after shortening a long one
EDGE = 0.04            # keep a sliver around cuts so words are not clipped


def norm(word: str) -> str:
    return re.sub(r"[^\w']+", "", (word or "").lower())


def _sentences(ctx, clip) -> list[dict]:
    """Sentences inside a clip. With real word timings a transcript segment is split
    at sentence ends (. ! ?) and at long gaps, because Whisper often puts a retake
    and the take that follows into one segment."""
    rows = ctx.repo.query_all(
        """SELECT start_time, end_time, text, words FROM transcript_segments
           WHERE video_id = ? AND start_time < ? AND end_time > ? ORDER BY start_time;""",
        (clip.video_id, clip.source_end, clip.source_start))
    out = []
    for r in rows:
        r = dict(r)
        words = [w for w in segment_words(r)
                 if clip.source_start <= (w["s"] + w["e"]) / 2 <= clip.source_end]
        estimated = any(w.get("est") for w in words) or not words
        if estimated:
            out.append({"start": max(r["start_time"], clip.source_start),
                        "end": min(r["end_time"], clip.source_end),
                        "text": r["text"], "words": words, "estimated": True})
            continue
        cur: list[dict] = []
        for k, w in enumerate(words):
            cur.append(w)
            gap = words[k + 1]["s"] - w["e"] if k + 1 < len(words) else 0
            if re.search(r"[.!?]+[\"')]*$", w["w"]) or gap > 0.9 or k + 1 == len(words):
                out.append({"start": cur[0]["s"], "end": cur[-1]["e"],
                            "text": " ".join(x["w"] for x in cur), "words": cur,
                            "estimated": False})
                cur = []
    return out


def _bad_takes(sents: list[dict]) -> list[tuple[int, int]]:
    """(i, j): sentence i is an earlier take of sentence j (keep j, the last one)."""
    pairs = []
    for i, a in enumerate(sents):
        aw = [norm(w) for w in a["text"].split()][:6]
        if len(aw) < 3:
            continue
        for j in range(i + 1, len(sents)):
            b = sents[j]
            if b["start"] - a["end"] > 25:
                break
            bw = [norm(w) for w in b["text"].split()][:6]
            if len(bw) < 3:
                continue
            n = min(len(aw), len(bw), 4)
            same_start = sum(1 for x, y in zip(aw[:n], bw[:n]) if x == y) >= max(3, n - 1)
            ratio = difflib.SequenceMatcher(None, aw, bw).ratio()
            if same_start or ratio >= 0.8:
                pairs.append((i, j))
                break
    return pairs


def find_cuts(ctx, timeline: Timeline, *, pause: float = 0.6, strong: bool = False) -> dict:
    cuts: list[dict] = []
    estimated = False

    def add(clip, start, end, kind, text):
        start, end = max(start, clip.source_start), min(end, clip.source_end)
        if end - start < 0.08:
            return
        cuts.append({"id": f"c{len(cuts) + 1}", "clip_id": clip.id, "video_id": clip.video_id,
                     "start": round(start, 3), "end": round(end, 3), "kind": kind,
                     "text": text.strip(),
                     "timeline_start": round(clip.timeline_start + start - clip.source_start, 3)})

    for clip in timeline.clips_on("V1"):
        sents = _sentences(ctx, clip)
        # 1. Bad takes (works with sentence times, also for older analyses).
        retaken = set()
        for i, j in _bad_takes(sents):
            a = sents[i]
            nxt = sents[i + 1]["start"] if i + 1 < len(sents) else a["end"]
            add(clip, a["start"] - 0.05, min(nxt, sents[j]["start"]) - EDGE, "bad_take",
                f"{a['text']}  →  said again: “{sents[j]['text']}”")
            retaken.add(i)
        # Word-level cuts need real word timings.
        words: list[dict] = []
        for k, s in enumerate(sents):
            if k in retaken:
                continue
            if s["estimated"]:
                estimated = estimated or bool(s["text"].strip())
                continue
            words.extend(s["words"])
        words.sort(key=lambda w: w["s"])
        n = [norm(w["w"]) for w in words]
        used = set()
        # 2. Filler words.
        for k, w in enumerate(words):
            if n[k] in FILLERS or (strong and n[k] in STRONG_FILLERS):
                end = words[k + 1]["s"] - EDGE if k + 1 < len(words) else w["e"]
                add(clip, w["s"] - EDGE / 2, min(end, w["e"] + 0.25), "filler", w["w"])
                used.add(k)
            elif strong and k + 1 < len(words) and (n[k], n[k + 1]) in STRONG_PHRASES:
                add(clip, w["s"] - EDGE / 2, words[k + 1]["e"], "filler",
                    f"{w['w']} {words[k + 1]['w']}")
                used.update({k, k + 1})
        # 3. Repeated words / false starts ("I think I think we") — keep the last one.
        k = 0
        while k < len(words):
            hit = False
            for size in (3, 2, 1):
                if k + 2 * size <= len(words) and all(n[k + t] for t in range(size)) and \
                        n[k:k + size] == n[k + size:k + 2 * size] and not used & set(range(k, k + size)):
                    if size == 1 and len(n[k]) < 2 and n[k] not in ("i", "a"):
                        continue
                    add(clip, words[k]["s"] - EDGE / 2, words[k + size]["s"] - EDGE, "repeat",
                        " ".join(w["w"] for w in words[k:k + size]))
                    used.update(range(k, k + size))
                    k += size
                    hit = True
                    break
            if not hit:
                k += 1
        # 4. Long pauses between words.
        for a, b in zip(words, words[1:]):
            gap = b["s"] - a["e"]
            if gap > pause:
                add(clip, a["e"] + KEEP_GAP, b["s"] - 0.08, "pause", f"{gap:.1f} s pause")
    cuts.sort(key=lambda c: c["timeline_start"])
    saved = sum(c["end"] - c["start"] for c in _merge(cuts))
    summary = {k: sum(1 for c in cuts if c["kind"] == k)
               for k in ("bad_take", "filler", "repeat", "pause")}
    return {"cuts": cuts, "summary": summary, "seconds_saved": round(saved, 1),
            "estimated_words": estimated,
            "note": ("Some videos were analysed before word timings existed: only bad takes "
                     "were checked there. Re-analyse them for filler-word and pause clean-up.")
            if estimated else ""}


def _merge(cuts: list[dict]) -> list[dict]:
    out: list[dict] = []
    for c in sorted(cuts, key=lambda c: (c["clip_id"], c["start"])):
        if out and out[-1]["clip_id"] == c["clip_id"] and c["start"] <= out[-1]["end"] + 0.01:
            out[-1] = {**out[-1], "end": max(out[-1]["end"], c["end"])}
        else:
            out.append(dict(c))
    return out


def apply_cuts(ctx, timeline: Timeline, cuts: list[dict]) -> Timeline:
    """Remove the given cuts (source ranges inside main clips); B-roll moves with them."""
    by_clip: dict[str, list[dict]] = {}
    for c in _merge(cuts):
        by_clip.setdefault(c["clip_id"], []).append(c)
    main, overlays = split_timeline(timeline)
    new_main: list[dict] = []
    removed: list[tuple[float, float]] = []
    for clip in main:
        pos = clip["source_start"]
        pieces = []
        for c in sorted(by_clip.get(clip["id"], []), key=lambda c: c["start"]):
            s, e = max(c["start"], clip["source_start"]), min(c["end"], clip["source_end"])
            if e <= s:
                continue
            pieces.append((pos, s))
            removed.append((clip["timeline_start"] + s - clip["source_start"],
                            clip["timeline_start"] + e - clip["source_start"]))
            pos = e
        pieces.append((pos, clip["source_end"]))
        first = True
        for s, e in pieces:
            if e - s >= MIN_CLIP:
                new_main.append({**clip, "id": clip["id"] if first else None,
                                 "source_start": s, "source_end": e})
                first = False
            elif e > s:
                # too short to keep: it goes too, so B-roll must move by it as well
                removed.append((clip["timeline_start"] + s - clip["source_start"],
                                clip["timeline_start"] + e - clip["source_start"]))
    f = map_time_through_cuts(removed)
    moved = [{**o, "timeline_start": f(o["timeline_start"])} for o in overlays]
    return layout(ctx, timeline, new_main, moved)
