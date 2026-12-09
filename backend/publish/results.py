"""Learn from results: read a posted YouTube video's statistics and audience retention
(YouTube Analytics API, free), match the drops to what was on screen, and keep
personal benchmarks for the virality check.

Needs, in the same Google project as posting: the *YouTube Analytics API* enabled, and
a reconnect so VisionAI gets the read-only analytics permission.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.publish.net import PlatformError, request
from backend.publish.oauth import access_token
from backend.timeline.models import Timeline

API = "https://youtubeanalytics.googleapis.com/v2/reports"
NEEDS = ("To read results, enable the 'YouTube Analytics API' in your Google Cloud project "
         "(APIs & Services → Library) and reconnect YouTube in Settings → Posting accounts "
         "so VisionAI may read your video statistics.")


def _report(video_id: str, start: str, **params) -> dict:
    q = {"ids": "channel==MINE", "startDate": start, "endDate": datetime.now(timezone.utc).date().isoformat(),
         "filters": f"video=={video_id}", **params}
    url = API + "?" + "&".join(f"{k}={v}" for k, v in q.items())
    try:
        resp = request("GET", url, headers={"Authorization": f"Bearer {access_token('youtube')}"},
                       retries=2)
    except PlatformError as exc:
        if exc.status in (401, 403):
            raise PlatformError(f"YouTube refused to share the statistics. {NEEDS}",
                                status=exc.status) from exc
        raise
    return resp.json() or {}


def _rows(rep: dict) -> list[dict]:
    names = [c.get("name") for c in rep.get("columnHeaders") or []]
    return [dict(zip(names, r)) for r in rep.get("rows") or []]


def fetch_youtube(video_id: str, posted_at: str = "") -> dict:
    # YouTube reports days in Pacific time (behind UTC): start a day before the UTC posting
    # date, end on today's UTC date, so the start is never after the end.
    try:
        start = (date.fromisoformat((posted_at or "")[:10]) - timedelta(days=1)).isoformat()
    except ValueError:
        start = "2015-01-01"
    totals = _rows(_report(video_id, start, metrics="views,estimatedMinutesWatched,"
                                                     "averageViewDuration,averageViewPercentage"))
    curve = _rows(_report(video_id, start, dimensions="elapsedVideoTimeRatio",
                          metrics="audienceWatchRatio,relativeRetentionPerformance",
                          sort="elapsedVideoTimeRatio"))
    return {"totals": totals[0] if totals else {},
            "curve": [{"ratio": float(r["elapsedVideoTimeRatio"]),
                       "watch": float(r["audienceWatchRatio"]),
                       "relative": float(r.get("relativeRetentionPerformance") or 0)}
                      for r in curve]}


def _at(curve: list[dict], ratio: float) -> float | None:
    if not curve:
        return None
    pts = sorted(curve, key=lambda p: p["ratio"])
    if ratio <= pts[0]["ratio"]:
        return pts[0]["watch"]
    for a, b in zip(pts, pts[1:]):
        if a["ratio"] <= ratio <= b["ratio"]:
            f = (ratio - a["ratio"]) / max(1e-9, b["ratio"] - a["ratio"])
            return a["watch"] + f * (b["watch"] - a["watch"])
    return pts[-1]["watch"]


def on_screen(timeline: Timeline | None, t: float) -> dict:
    """What the viewer saw and heard at time t of the edit."""
    if timeline is None:
        return {}
    out: dict = {}
    for c in timeline.clips:
        if c.timeline_start <= t < c.timeline_end:
            if c.track == "V1":
                out["main"] = f"{c.filename} ({c.label})" if c.label else c.filename
            elif c.track.startswith("V"):
                out["broll"] = c.filename
    for s in timeline.subtitles:
        if float(s["start"]) <= t < float(s["end"]) + 0.5:
            out["saying"] = s["text"]
            break
    for m in timeline.markers:
        if float(m.get("start", 0)) <= t:
            out["section"] = m.get("name", "")
    return out


def analyze(data: dict, timeline: Timeline | None, duration: float) -> dict:
    curve = sorted(data.get("curve") or [], key=lambda p: p["ratio"])
    totals = data.get("totals") or {}
    dur = duration or (timeline.duration if timeline else 0) or 0
    drops = []
    for a, b in zip(curve, curve[1:]):
        if a["ratio"] < 0.02:
            continue            # the very first second always drops; the hook check covers it
        fall = a["watch"] - b["watch"]
        if fall > 0:
            t = (a["ratio"] + b["ratio"]) / 2 * dur
            drops.append({"time": round(t, 1), "lost": round(fall * 100, 1),
                          "on_screen": on_screen(timeline, t)})
    drops.sort(key=lambda d: d["lost"], reverse=True)
    hook = _at(curve, 3.0 / dur) if dur > 6 else None
    at30 = _at(curve, 30.0 / dur) if dur > 40 else None
    return {
        "views": totals.get("views"), "average_view_seconds": totals.get("averageViewDuration"),
        "average_view_percent": totals.get("averageViewPercentage"),
        "kept_after_3s": round(hook * 100, 1) if hook is not None else None,
        "kept_after_30s": round(at30 * 100, 1) if at30 is not None else None,
        "duration": round(dur, 1), "curve": curve, "biggest_drops": drops[:3],
        "note": "" if curve else ("YouTube shows audience retention once a video has enough "
                                  "views — try again in a few days."),
    }


def render_timeline_for(ctx, file_path: str) -> Timeline | None:
    """The edit a rendered file was made from (snapshot taken at render time)."""
    try:
        rel = Path(file_path).resolve().relative_to(Path(ctx.exports_path).resolve()).as_posix()
    except ValueError:
        return None
    row = ctx.repo.query_one("SELECT * FROM renders WHERE path = ? ORDER BY created_at DESC LIMIT 1;",
                             (rel,))
    if not row:
        return None
    data = json.loads(row["timeline_json"])
    return Timeline.from_record({"id": row["timeline_id"], "name": data.get("name", ""),
                                 "fps": data.get("fps", 30), "timeline": data})


def results_for(ctx, publish_id: str, fetch=fetch_youtube) -> dict:
    row = ctx.repo.query_one("SELECT * FROM publish_history WHERE id = ?;", (publish_id,))
    if not row:
        raise PlatformError("Post not found")
    row = dict(row)
    if row["destination"] not in ("youtube", "youtube_shorts") or not row.get("remote_id"):
        raise PlatformError("Results are available for videos VisionAI uploaded to YouTube.")
    data = fetch(row["remote_id"], row.get("created_at", ""))
    timeline = render_timeline_for(ctx, row["file_path"])
    duration = timeline.duration if timeline else 0
    report = analyze(data, timeline, duration)
    report["matched_edit"] = timeline.name if timeline else ""
    ctx.repo.execute(
        "INSERT INTO video_results (id, publish_id, destination, remote_id, fetched_at, data_json) "
        "VALUES (?,?,?,?,?,?);",
        (uuid.uuid4().hex, publish_id, row["destination"], row["remote_id"],
         datetime.now(timezone.utc).isoformat(), json.dumps(report)))
    return report


def benchmarks(ctx) -> dict | None:
    """Averages over the latest result of each posted video."""
    rows = ctx.repo.query_all(
        "SELECT publish_id, data_json FROM video_results ORDER BY fetched_at DESC;")
    latest: dict[str, dict] = {}
    for r in rows:
        latest.setdefault(r["publish_id"], json.loads(r["data_json"]))
    if not latest:
        return None

    def avg(key):
        vals = [float(v[key]) for v in latest.values() if v.get(key) is not None]
        return round(sum(vals) / len(vals), 1) if vals else None
    return {"videos": len(latest), "average_view_percent": avg("average_view_percent"),
            "kept_after_3s": avg("kept_after_3s"), "kept_after_30s": avg("kept_after_30s")}


def benchmark_notes(b: dict | None) -> list[str]:
    if not b:
        return []
    parts = []
    if b.get("kept_after_3s") is not None:
        parts.append(f"{b['kept_after_3s']}% of your viewers stay past the first 3 seconds")
    if b.get("kept_after_30s") is not None:
        parts.append(f"{b['kept_after_30s']}% are still watching at 30 seconds")
    if b.get("average_view_percent") is not None:
        parts.append(f"they watch {b['average_view_percent']}% of a video on average")
    if not parts:
        return []
    return [f"Your real results ({b['videos']} posted video(s)): " + "; ".join(parts) + ". "
            "Compare this edit's hook and pacing with that."]
