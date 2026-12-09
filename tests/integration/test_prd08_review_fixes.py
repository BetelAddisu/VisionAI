"""Regression tests for the fresh-context review of PRD 08."""
from backend.timeline.models import Timeline, TimelineClip


def _w(text, start, step=0.3, gaps=None):
    out, t = [], start
    for i, w in enumerate(text.split()):
        out.append({"w": w, "s": round(t, 3), "e": round(t + step - 0.05, 3)})
        t += step + ((gaps or {}).get(i, 0))
    return out


def _clip(cid, v, s, e, at, track="V1"):
    return TimelineClip(id=cid, video_id=v["id"], filename=v["filename"], source_path=v["path"],
                        track=track, source_start=s, source_end=e, timeline_start=at,
                        timeline_end=at + e - s, clip_type="broll" if track == "V2" else "main")


def _videos(ctx):
    return sorted(ctx.repo.list_videos(ctx.project_id), key=lambda v: v["filename"])


def test_no_subtitle_over_silence_or_reordered_piece(indexed_project):
    from backend.timeline.editing import rebuild_subtitles
    ctx = indexed_project
    v, other = _videos(ctx)[:2]
    ctx.repo.add_transcript_segment(video_id=v["id"], start_time=0, end_time=2.0,
                                    text="hello there my friends", words=_w("hello there my friends", 0.0))
    # words end at 1.15; the piece 1.3-2.5 holds only silence of that sentence
    tl = Timeline(id="t", name="x", clips=[_clip("a", v, 0, 1.2, 0), _clip("b", other, 0, 1, 1.2),
                                          _clip("c", v, 1.3, 2.5, 2.2)])
    subs = rebuild_subtitles(ctx, tl)
    assert len(subs) == 1 and subs[0]["start"] < 1.2
    # a later part placed before an earlier part is not merged into one cue
    tl = Timeline(id="t", name="x", clips=[_clip("a", v, 0.6, 1.2, 0), _clip("b", v, 0, 0.6, 0.6)])
    texts = [s["text"] for s in rebuild_subtitles(ctx, tl)]
    assert texts == ["my friends", "hello there"]


def test_dropped_short_piece_moves_broll_too(indexed_project):
    from backend.creative.cleanup import apply_cuts
    ctx = indexed_project
    v, other = _videos(ctx)[:2]
    tl = Timeline(id="t", name="x", clips=[_clip("k0", v, 0, 2.5, 0), _clip("b", other, 0, 0.6, 1.6, "V2")])
    cuts = [{"clip_id": "k0", "start": 0.5, "end": 1.0}, {"clip_id": "k0", "start": 1.15, "end": 1.5}]
    new = apply_cuts(ctx, tl, cuts)
    broll = [c for c in new.clips if c.track == "V2"]
    assert broll and abs(broll[0].timeline_start - 0.6) < 0.01


def test_karaoke_long_sentence_is_grouped():
    from backend.export.captions import ACCENT, events
    words = _w(" ".join(f"word{i}" for i in range(26)), 0.0)
    cue = {"start": 0.0, "end": words[-1]["e"], "text": " ".join(w["w"] for w in words), "words": words}
    ev = events([cue], "karaoke", vertical=True)
    assert len(ev) == 26
    assert max(len(e["tokens"]) for e in ev) <= 9
    # the lit word is always part of what is drawn
    assert all(any(c == ACCENT for _, c in e["tokens"]) for e in ev)


def test_groq_words_go_to_exactly_one_segment():
    from backend.ai.speech.provider import assign_words
    words = [{"w": "a", "s": 4.9, "e": 5.16}, {"w": "gap", "s": 5.5, "e": 5.7}, {"w": "b", "s": 6.2, "e": 6.4}]
    out = assign_words([(0.0, 5.0), (5.0, 5.4), (6.0, 7.0)], words)
    flat = [w["w"] for seg in out for w in seg]
    assert sorted(flat) == ["a", "b", "gap"]
    assert [w["w"] for w in out[1]] == ["a", "gap"]


def test_results_dates_never_reversed(monkeypatch):
    from backend.publish import results
    seen = []
    monkeypatch.setattr(results, "_report", lambda vid, start, **p: seen.append(start) or {})
    results.fetch_youtube("abc", "2099-12-10T01:00:00+00:00")
    assert seen and all(s == "2099-12-09" for s in seen)
