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


def generate_davinci_xml(timeline: Timeline, output_path: str | Path) -> Path:
    """Write the timeline as Final Cut Pro 7 XML (xmeml)."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fps = timeline.fps or 30.0

    xmeml = Element("xmeml", version="5")
    sequence = SubElement(xmeml, "sequence")
    SubElement(sequence, "name").text = timeline.name or "AI Edit"
    SubElement(sequence, "duration").text = str(int(round(timeline.duration * fps)))
    _rate(sequence, fps)

    media = SubElement(sequence, "media")
    video = SubElement(media, "video")
    fmt = SubElement(video, "format")
    sample = SubElement(fmt, "samplecharacteristics")
    _rate(sample, fps)
    audio = SubElement(media, "audio")

    # One <track> per timeline track (V1 main, V2 b-roll, A1...), in order.
    defined_files: set[str] = set()
    for kind, parent, prefix in (("video", video, "V"), ("audio", audio, "A")):
        track_names = sorted({c.track for c in timeline.clips if c.track.startswith(prefix)})
        if not track_names:
            SubElement(parent, "track")
        for name in track_names:
            track_el = SubElement(parent, "track")
            for clip in sorted((c for c in timeline.clips if c.track == name),
                               key=lambda c: c.timeline_start):
                _add_clipitem(track_el, clip, fps, kind=kind, defined_files=defined_files)

    xml_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + tostring(xmeml, encoding="utf-8")
    output_path.write_bytes(xml_bytes)
    log.info("davinci xml exported", extra={
        "action": "export_xml", "status": "done",
        "timeline_id": timeline.id, "path": str(output_path),
        "clips": len(timeline.clips)})
    return output_path


def _add_clipitem(parent: Element, clip, fps: float, *, kind: str,
                  defined_files: set[str]) -> None:
    clipitem = SubElement(parent, "clipitem", id=f"clip-{clip.id}")
    SubElement(clipitem, "name").text = clip.filename or clip.label
    SubElement(clipitem, "enabled").text = "TRUE"
    SubElement(clipitem, "duration").text = str(int(round((clip.timeline_end - clip.timeline_start) * fps)))
    _rate(clipitem, fps)
    SubElement(clipitem, "start").text = str(int(round(clip.timeline_start * fps)))
    SubElement(clipitem, "end").text = str(int(round(clip.timeline_end * fps)))
    SubElement(clipitem, "in").text = str(int(round(clip.source_start * fps)))
    SubElement(clipitem, "out").text = str(int(round(clip.source_end * fps)))
    file_id = f"file-{clip.video_id}"
    file_el = SubElement(clipitem, "file", id=file_id)
    # FCP7 XML: describe a file fully once, then reference it by id only.
    if file_id not in defined_files:
        defined_files.add(file_id)
        SubElement(file_el, "name").text = clip.filename
        SubElement(file_el, "pathurl").text = _file_url(clip.source_path)
        _rate(file_el, fps)
    SubElement(clipitem, "itemtype").text = kind
