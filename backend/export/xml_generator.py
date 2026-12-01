"""DaVinci Resolve / Final Cut Pro 7 XML generator.

Produces an xmeml document that DaVinci Resolve can import via
File > Import Timeline. Preserves source media path, source in/out points,
timeline position and track structure. Paths are encoded as file URLs.
"""
from __future__ import annotations

from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from backend.logging import get_logger
from backend.timeline.models import Timeline
from backend.utils.video import format_timestamp

log = get_logger("xml_export")


def _file_url(path: str) -> str:
    # DaVinci accepts file:// URLs and also plain OS paths in <pathurl>.
    p = Path(path)
    if not p.is_absolute():
        # e.g. "/media/x.mp4" on Windows has no drive letter: anchor it.
        p = p.resolve()
    return p.as_uri()


def _tc(seconds: float, fps: float) -> str:
    """Convert seconds to a timecode string HH:MM:SS:FF (frame-based)."""
    if fps <= 0:
        fps = 30.0
    total_frames = int(round(seconds * fps))
    frames_per_hour = int(round(fps * 3600))
    frames_per_minute = int(round(fps * 60))
    hours = total_frames // frames_per_hour
    remaining = total_frames % frames_per_hour
    minutes = remaining // frames_per_minute
    remaining %= frames_per_minute
    secs = remaining // int(round(fps))
    frames = remaining % int(round(fps))
    return f"{hours:02d}:{minutes:02d}:{secs:02d}:{frames:02d}"


def _rate(parent: Element, fps: float) -> None:
    """Write an FCP7 <rate>. 29.97/23.976/59.94 use timebase 30/24/60 + NTSC."""
    rate = SubElement(parent, "rate")
    timebase = int(round(fps))
    SubElement(rate, "timebase").text = str(timebase)
    SubElement(rate, "ntsc").text = "TRUE" if abs(fps - timebase) > 0.01 else "FALSE"


def generate_davinci_xml(timeline: Timeline, output_path: str | Path,
                         media_info: dict[str, dict] | None = None) -> Path:
    """Write the timeline as Final Cut Pro 7 XML (xmeml), which DaVinci Resolve
    (free and Studio) imports via File > Import > Timeline.

    Includes: V1 main + V2 B-roll tracks, A1 audio for main clips (so the
    edit has sound), section markers, and a sequence frame size that matches
    the target platform (1920x1080 or 1080x1920 for Shorts/Reels/TikTok).
    ``media_info`` maps video_id -> {width, height, has_audio, duration}.
    """
    from backend.planner.platform_rules import profile_for
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fps = timeline.fps or 30.0
    media_info = media_info or {}
    profile = profile_for(getattr(timeline, "platform", "youtube") or "youtube")

    xmeml = Element("xmeml", version="5")
    sequence = SubElement(xmeml, "sequence", id="sequence-1")
    SubElement(sequence, "name").text = timeline.name or "AI Edit"
    SubElement(sequence, "duration").text = str(_frames(timeline.duration, fps))
    _rate(sequence, fps)

    media = SubElement(sequence, "media")
    video = SubElement(media, "video")
    fmt = SubElement(video, "format")
    sample = SubElement(fmt, "samplecharacteristics")
    _rate(sample, fps)
    SubElement(sample, "width").text = str(profile["width"])
    SubElement(sample, "height").text = str(profile["height"])
    SubElement(sample, "pixelaspectratio").text = "square"
    audio = SubElement(media, "audio")

    defined_files: set[str] = set()
    video_tracks = sorted({c.track for c in timeline.clips if c.track.startswith("V")}) or ["V1"]
    for name in video_tracks:
        track_el = SubElement(video, "track")
        for clip in timeline.clips_on(name):
            _add_clipitem(track_el, clip, fps, kind="video", defined_files=defined_files,
                          info=media_info.get(clip.video_id, {}))

    # Audio: the main track's own sound (B-roll audio is left out on purpose).
    audio_track = SubElement(audio, "track")
    for clip in timeline.clips_on("V1"):
        info = media_info.get(clip.video_id, {})
        if info.get("has_audio", True):
            _add_clipitem(audio_track, clip, fps, kind="audio", defined_files=defined_files,
                          info=info)

    for marker in getattr(timeline, "markers", []) or []:
        m = SubElement(sequence, "marker")
        SubElement(m, "name").text = str(marker.get("name", ""))
        SubElement(m, "comment").text = str(marker.get("note", ""))
        SubElement(m, "in").text = str(_frames(float(marker.get("start", 0)), fps))
        SubElement(m, "out").text = "-1"

    xml_bytes = (b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n'
                 + tostring(xmeml, encoding="utf-8"))
    output_path.write_bytes(xml_bytes)
    log.info("davinci xml exported", extra={
        "action": "export_xml", "status": "done",
        "timeline_id": timeline.id, "path": str(output_path),
        "clips": len(timeline.clips)})
    return output_path


def _frames(seconds: float, fps: float) -> int:
    return int(round(seconds * fps))


def _add_clipitem(parent: Element, clip, fps: float, *, kind: str,
                  defined_files: set[str], info: dict | None = None) -> None:
    info = info or {}
    suffix = "" if kind == "video" else "-a"
    clipitem = SubElement(parent, "clipitem", id=f"clip-{clip.id}{suffix}")
    SubElement(clipitem, "name").text = clip.filename or clip.label
    SubElement(clipitem, "enabled").text = "TRUE"
    SubElement(clipitem, "duration").text = str(_frames(clip.timeline_end - clip.timeline_start, fps))
    _rate(clipitem, fps)
    SubElement(clipitem, "start").text = str(_frames(clip.timeline_start, fps))
    SubElement(clipitem, "end").text = str(_frames(clip.timeline_end, fps))
    SubElement(clipitem, "in").text = str(_frames(clip.source_start, fps))
    SubElement(clipitem, "out").text = str(_frames(clip.source_end, fps))
    file_id = f"file-{clip.video_id}"
    file_el = SubElement(clipitem, "file", id=file_id)
    # FCP7 XML: describe a file fully once, then reference it by id only.
    if file_id not in defined_files:
        defined_files.add(file_id)
        SubElement(file_el, "name").text = clip.filename
        SubElement(file_el, "pathurl").text = _file_url(clip.source_path)
        _rate(file_el, fps)
        if info.get("duration"):
            SubElement(file_el, "duration").text = str(_frames(float(info["duration"]), fps))
        fmedia = SubElement(file_el, "media")
        fvideo = SubElement(SubElement(fmedia, "video"), "samplecharacteristics")
        if info.get("width") and info.get("height"):
            SubElement(fvideo, "width").text = str(int(info["width"]))
            SubElement(fvideo, "height").text = str(int(info["height"]))
        if info.get("has_audio", True):
            faudio = SubElement(fmedia, "audio")
            asc = SubElement(faudio, "samplecharacteristics")
            SubElement(asc, "depth").text = "16"
            SubElement(asc, "samplerate").text = "48000"
            SubElement(faudio, "channelcount").text = "2"
    if kind == "audio":
        src = SubElement(clipitem, "sourcetrack")
        SubElement(src, "mediatype").text = "audio"
        SubElement(src, "trackindex").text = "1"
    SubElement(clipitem, "itemtype").text = kind
