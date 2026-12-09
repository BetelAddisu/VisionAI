"""Render a timeline to a finished MP4 (and a CapCut-ready clip pack).

* ``render_mp4`` — the full edit at the platform's frame size (1080x1920 for
  TikTok / Reels / Shorts, 1920x1080 for YouTube): main clips cut together
  with their sound, B-roll laid over, optional burned-in subtitles.
* ``export_capcut_pack`` — CapCut cannot import project files from other
  editors, so this writes exactly trimmed, numbered clips + subtitles + a
  how-to, ready to drag onto CapCut's timeline in order.

Uses only ffmpeg (bundled with the Windows app) and Pillow.
"""
from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

from backend.export import captions
from backend.export.fonts import load_font
from backend.logging import get_logger
from backend.planner.platform_rules import profile_for
from backend.timeline.models import Timeline

log = get_logger("render")

def ffmpeg_bin() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg was not found. Install it (see README) and try again.")
    return exe


_FILTER_FILE_OPT: dict[str, list[str]] = {}


def filter_file_option(exe: str) -> list[str]:
    """How this ffmpeg reads a filter graph from a file: ``-/filter_complex``
    (ffmpeg 7+) or ``-filter_complex_script`` (older). Detected from the
    version number, or from ``ffmpeg -h full`` for git/nightly builds."""
    if exe in _FILTER_FILE_OPT:
        return _FILTER_FILE_OPT[exe]
    option = ["-/filter_complex"]
    try:
        out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=20).stdout
        version = (out.split() + ["", "", ""])[2].lstrip("n")
        major = version.split(".")[0]
        if major.isdigit() and len(major) <= 2:
            option = ["-/filter_complex"] if int(major) >= 7 else ["-filter_complex_script"]
        else:
            help_text = subprocess.run([exe, "-hide_banner", "-h", "full"], capture_output=True,
                                       text=True, timeout=30).stdout
            # Prefer the modern syntax unless only the old option exists.
            if "filter_complex_script" in help_text and "-/" not in help_text:
                option = ["-filter_complex_script"]
    except Exception:  # noqa: BLE001
        pass
    _FILTER_FILE_OPT[exe] = option
    return option


def _fit(w: int, h: int, focus_x: float | None = None) -> str:
    """Scale to cover the frame, then crop. ``focus_x`` (0-1) keeps that part
    of a wide shot in a vertical frame (e.g. the speaker's face)."""
    if focus_x is None:
        return (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
                f"setsar=1,format=yuv420p")
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}:'min(max(iw*{focus_x:.3f}-{w}/2,0),iw-{w})':'(ih-{h})/2',"
            f"setsar=1,format=yuv420p")


def face_focus(video_path: str, t: float) -> float | None:
    """Horizontal position (0-1) of the biggest face at time t, or None."""
    try:
        import cv2

        from backend.creative.thumbnails import detect_faces, grab_frame
        frame = grab_frame(video_path, t)
        if frame is None:
            return None
        faces = detect_faces(frame)
        if not faces:
            return None
        x, _, fw, _ = max(faces, key=lambda f: f[2] * f[3])
        return (x + fw / 2) / frame.shape[1]
    except Exception:  # noqa: BLE001 - reframing is a nice-to-have
        return None


_STOP = {"the", "and", "you", "your", "that", "this", "with", "for", "are", "was", "have",
         "but", "not", "from", "they", "what", "when", "just", "like", "will", "then"}


def emphasis_word(text: str) -> str:
    """The word to highlight: the longest meaningful word (numbers win)."""
    words = [w.strip(".,!?;:\"'()") for w in text.split()]
    nums = [w for w in words if any(c.isdigit() for c in w)]
    if nums:
        return nums[0]
    cands = [w for w in words if len(w) >= 4 and w.lower() not in _STOP]
    return max(cands, key=len) if cands else ""


def subtitle_image(text: str, path: Path, width: int, vertical: bool,
                   height: int | None = None) -> Path:
    """Draw one subtitle as a transparent PNG: bold white text, black outline.
    With ``height`` every image has the same size (needed for one subtitle track)."""
    from PIL import Image, ImageDraw
    size = int(width * (0.065 if vertical else 0.038))
    font = load_font(size)
    chars = 22 if vertical else 42
    lines = textwrap.wrap(text.strip(), width=chars)[:3] or [" "]
    stroke = max(2, size // 12)
    draw_probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    boxes = [draw_probe.textbbox((0, 0), ln, font=font, stroke_width=stroke) for ln in lines]
    line_h = max(b[3] - b[1] for b in boxes) + size // 5
    text_h = line_h * len(lines)
    img_h = height or (text_h + size // 2)
    img = Image.new("RGBA", (width, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    y = max(0, (img_h - text_h) // 2) if height else size // 4
    accent = emphasis_word(text) if vertical else ""   # TikTok-style key word
    space = draw.textbbox((0, 0), " ", font=font)[2]
    for ln, box in zip(lines, boxes):
        x = (width - (box[2] - box[0])) // 2
        for word in ln.split(" "):
            colour = (255, 214, 0, 255) if accent and word.strip(".,!?;:\"'()") == accent \
                else (255, 255, 255, 255)
            draw.text((x, y), word, font=font, fill=colour, stroke_width=stroke,
                      stroke_fill=(0, 0, 0, 255))
            x += draw.textbbox((0, 0), word, font=font, stroke_width=stroke)[2] - stroke + space
        y += line_h
    img.save(path)
    return path


def _quality_args(quality: str) -> list[str]:
    """'master' = best file to upload to a platform (they re-compress anyway);
    'preview' = small and fast, to check the edit."""
    if quality == "preview":
        return ["-preset", "ultrafast", "-crf", "30"]
    if quality == "master":
        return ["-preset", "medium", "-crf", "17", "-profile:v", "high", "-pix_fmt", "yuv420p"]
    return ["-preset", "veryfast", "-crf", "21"]


def _grade_for_clips(timeline: Timeline, grade: dict | None, lut_path: str | None,
                     corrections: dict | None = None):
    """Returns clip -> ',filter,filter' (colour grade incl. per-clip shot matching)."""
    from backend.creative.color import (grade_filters, is_identity, match_corrections,
                                        normalize_grade, timeline_stats)
    if grade is None and not lut_path:
        return lambda clip: ""
    g = normalize_grade(grade)
    if is_identity(g, lut_path):
        return lambda clip: ""
    if corrections is None:
        corrections = match_corrections(timeline_stats(timeline)) if g["match"] else {}

    def chain(clip) -> str:
        filters = grade_filters(g, lut_path=lut_path, correction=corrections.get(clip.id))
        return ("," + ",".join(filters)) if filters else ""
    return chain


def _focus_for(clip, media_info: dict[str, dict], vertical: bool) -> float | None:
    """Follow the face only when a wide shot goes into a vertical frame."""
    info = media_info.get(clip.video_id, {})
    if not vertical or not info.get("width") or not info.get("height"):
        return None
    if info["width"] <= info["height"]:
        return None
    return face_focus(clip.source_path, (clip.source_start + clip.source_end) / 2)


def build_render_command(timeline: Timeline, output: Path, *, media_info: dict[str, dict],
                         work_dir: Path, burn_subtitles: bool = True,
                         platform: str | None = None, music_path: str | None = None,
                         music_volume: float = 0.25, grade: dict | None = None,
                         lut_path: str | None = None, skip_main_grade: bool = False,
                         corrections: dict | None = None, quality: str = "standard",
                         caption_style: str | None = None) -> list[str]:
    profile = profile_for(platform or timeline.platform)
    w, h = profile["width"], profile["height"]
    if quality == "preview":          # half size: quick to make, enough to judge the edit
        w, h = (w // 4) * 2, (h // 4) * 2
    vertical = h > w
    fps = timeline.fps or 30.0
    exe = ffmpeg_bin()
    main = timeline.clips_on("V1")
    if not main:
        raise ValueError("The timeline has no clips on the main track to render.")
    color = _grade_for_clips(timeline, grade, lut_path, corrections)
    overlays = [c for c in timeline.clips if c.track != "V1" and c.track.startswith("V")]

    args: list[str] = [exe, "-y", "-hide_banner", "-loglevel", "error"]
    filters: list[str] = []
    idx = 0
    concat_inputs = []
    for clip in main:
        dur = max(0.04, clip.source_end - clip.source_start)
        args += ["-ss", f"{clip.source_start:.3f}", "-t", f"{dur:.3f}", "-i", clip.source_path]
        v = idx
        idx += 1
        focus = _focus_for(clip, media_info, vertical)
        filters.append(f"[{v}:v]{_fit(w, h, focus)}{'' if skip_main_grade else color(clip)},fps={fps},trim=duration={dur:.3f},setpts=PTS-STARTPTS[v{v}]")
        if media_info.get(clip.video_id, {}).get("has_audio", True):
            filters.append(f"[{v}:a]aresample=48000,aformat=channel_layouts=stereo,"
                           f"atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a{v}]")
        else:
            args += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            filters.append(f"[{idx}:a]anull[a{v}]")
            idx += 1
        concat_inputs.append(f"[v{v}][a{v}]")
    filters.append("".join(concat_inputs) + f"concat=n={len(main)}:v=1:a=1[base0][aout]")

    layer = "base0"
    n = 0
    for clip in overlays:
        dur = max(0.04, clip.source_end - clip.source_start)
        args += ["-ss", f"{clip.source_start:.3f}", "-t", f"{dur:.3f}", "-i", clip.source_path]
        filters.append(f"[{idx}:v]{_fit(w, h, _focus_for(clip, media_info, vertical))}{color(clip)},fps={fps},trim=duration={dur:.3f},"
                       f"setpts=PTS-STARTPTS+{clip.timeline_start:.3f}/TB[o{n}]")
        end = clip.timeline_start + dur
        filters.append(f"[{layer}][o{n}]overlay=0:0:enable='between(t,{clip.timeline_start:.3f},"
                       f"{end:.3f})':eof_action=pass[l{n}]")
        layer = f"l{n}"
        idx += 1
        n += 1

    subs = timeline.subtitles if burn_subtitles else []
    style = caption_style or timeline.hints.get("caption_style") or "classic"
    evs = captions.events(subs, style, vertical) if subs else []
    if evs:
        # All captions become ONE transparent image track (ffmpeg concat list),
        # so any number of cues/words works and the command stays small.
        from PIL import Image
        band_h, y = captions.band(style, w, h)
        blank = work_dir / "sub_blank.png"
        Image.new("RGBA", (w, band_h), (0, 0, 0, 0)).save(blank)
        lines = ["ffconcat version 1.0"]
        t = 0.0
        for i, ev in enumerate(evs):
            start = max(ev["start"], t)
            end = min(ev["end"], timeline.duration)
            if end - start < 0.02:
                continue
            if start - t > 0.005:
                lines += ["file 'sub_blank.png'", f"duration {start - t:.3f}"]
            png = captions.draw(ev, work_dir / f"sub_{i:05d}.png", w, band_h, vertical)
            lines += [f"file '{png.name}'", f"duration {end - start:.3f}"]
            t = end
        tail = max(0.1, timeline.duration - t)
        # The concat demuxer needs the last file listed twice for its duration to count.
        lines += ["file 'sub_blank.png'", f"duration {tail:.3f}", "file 'sub_blank.png'"]
        concat = work_dir / "subtitles.ffconcat"
        concat.write_text("\n".join(lines) + "\n", encoding="utf-8")
        args += ["-f", "concat", "-safe", "0", "-i", str(concat)]
        filters.append(f"[{idx}:v]format=rgba,fps={fps}[subs]")
        filters.append(f"[{layer}][subs]overlay=0:{y}:eof_action=pass[subbed]")
        layer = "subbed"
        idx += 1

    audio_out = "aout"
    if music_path and Path(music_path).exists():
        # Your own music under the edit, automatically quieter while someone talks.
        args += ["-stream_loop", "-1", "-i", str(music_path)]
        filters.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"atrim=duration={timeline.duration:.3f},volume={music_volume:.2f}[mus]")
        filters.append("[aout]asplit=2[voice][key]")
        filters.append("[mus][key]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[ducked]")
        filters.append("[voice][ducked]amix=inputs=2:duration=first:normalize=0[amixed]")
        audio_out = "amixed"
        idx += 1

    graph = ";\n".join(filters)
    script = work_dir / "filtergraph.txt"
    script.write_text(graph, encoding="utf-8")
    # Long edits make very long commands (Windows limit ~32k chars): use a file.
    args += filter_file_option(exe) + [str(script)]
    args += ["-map", f"[{layer}]", "-map", f"[{audio_out}]",
             "-c:v", "libx264", *_quality_args(quality), "-r", f"{fps}",
             "-c:a", "aac", "-b:a", {"master": "320k", "preview": "96k"}.get(quality, "160k"),
             "-ar", "48000", "-movflags", "+faststart",
             "-t", f"{timeline.duration:.3f}", str(output)]
    return args


TWO_PASS_CLIPS = 40


def _main_track_two_pass(timeline: Timeline, *, media_info: dict[str, dict], work_dir: Path,
                         platform: str | None, timeout: int, grade: dict | None = None,
                         lut_path: str | None = None,
                         corrections: dict | None = None,
                         quality: str = "standard") -> tuple[Timeline, dict[str, dict]]:
    """Long edits: cut every main clip to its own small file (one ffmpeg run each),
    join them, and return a timeline whose main track is that single file. Keeps
    the final command short (Windows limit) and never opens hundreds of inputs."""
    import copy
    exe = ffmpeg_bin()
    profile = profile_for(platform or timeline.platform)
    w, h = profile["width"], profile["height"]
    if quality == "preview":
        w, h = (w // 4) * 2, (h // 4) * 2
    fps = timeline.fps or 30.0
    vertical = h > w
    color = _grade_for_clips(timeline, grade, lut_path, corrections)
    parts = work_dir / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    names = []
    for n, clip in enumerate(timeline.clips_on("V1")):
        dur = max(0.04, clip.source_end - clip.source_start)
        out = parts / f"p{n:05d}.mp4"
        cmd = [exe, "-y", "-hide_banner", "-loglevel", "error",
               "-ss", f"{clip.source_start:.3f}", "-t", f"{dur:.3f}", "-i", clip.source_path]
        has_audio = media_info.get(clip.video_id, {}).get("has_audio", True)
        if not has_audio:
            cmd += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        cmd += ["-vf", f"{_fit(w, h, _focus_for(clip, media_info, vertical))}{color(clip)},fps={fps}",
                "-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0",
                "-t", f"{dur:.3f}", "-c:v", "libx264",
                *(["-preset", "ultrafast", "-crf", "26"] if quality == "preview"
                  else ["-preset", "veryfast", "-crf", "18"]),
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", str(out)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed on clip {n + 1} ({clip.filename}): {proc.stderr[-400:]}")
        names.append(out.name)
    listing = parts / "list.ffconcat"
    listing.write_text("ffconcat version 1.0\n" + "".join(f"file '{n}'\n" for n in names),
                       encoding="utf-8")
    base = work_dir / "main_track.mp4"
    proc = subprocess.run([exe, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat",
                           "-safe", "0", "-i", str(listing), "-c", "copy", str(base)],
                          capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg could not join the clips: {proc.stderr[-400:]}")
    simple = copy.copy(timeline)
    from backend.timeline.models import TimelineClip
    main = TimelineClip(id="main", video_id="__main__", filename="main", source_path=str(base),
                        track="V1", source_start=0.0, source_end=timeline.duration,
                        timeline_start=0.0, timeline_end=timeline.duration)
    simple.clips = [main] + [c for c in timeline.clips if c.track != "V1"]
    info = dict(media_info)
    info["__main__"] = {"has_audio": True, "width": w, "height": h}
    return simple, info


def render_mp4(timeline: Timeline, output: Path, *, media_info: dict[str, dict],
               work_dir: Path, burn_subtitles: bool = True, platform: str | None = None,
               music_path: str | None = None, music_volume: float = 0.25,
               grade: dict | None = None, lut_path: str | None = None,
               quality: str = "standard", timeout: int = 4 * 3600,
               caption_style: str | None = None) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    corrections = None
    if grade is not None or lut_path:
        from backend.creative.color import match_corrections, normalize_grade, timeline_stats
        # Shot matching measured once on the real clips (reused by both passes).
        corrections = match_corrections(timeline_stats(timeline)) \
            if normalize_grade(grade)["match"] else {}
    if len(timeline.clips_on("V1")) > TWO_PASS_CLIPS:
        timeline, media_info = _main_track_two_pass(timeline, media_info=media_info,
                                                    work_dir=work_dir, platform=platform,
                                                    timeout=timeout, grade=grade,
                                                    lut_path=lut_path, corrections=corrections,
                                                    quality=quality)
        # The main track is graded already; B-roll overlays still get the grade.
        main_done = True
    else:
        main_done = False
    cmd = build_render_command(timeline, output, media_info=media_info, work_dir=work_dir,
                               burn_subtitles=burn_subtitles, platform=platform,
                               music_path=music_path, music_volume=music_volume,
                               grade=grade, lut_path=lut_path, skip_main_grade=main_done,
                               corrections=corrections, quality=quality,
                               caption_style=caption_style)
    log.info("render start", extra={"action": "render", "status": "start",
                                    "timeline_id": timeline.id, "path": str(output)})
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0 or not output.exists():
        raise RuntimeError(f"ffmpeg render failed: {proc.stderr.strip()[-800:]}")
    shutil.rmtree(work_dir, ignore_errors=True)
    log.info("render done", extra={"action": "render", "status": "done", "path": str(output)})
    return output


CAPCUT_HOWTO = """How to use this folder in CapCut
================================

1. Open CapCut and start a new project ({aspect}).
2. Import every file in this folder (drag the folder onto CapCut's media panel).
3. Drag the MAIN clips onto the timeline in number order:
   01_..., 02_..., 03_...  (they are already trimmed, so just place them end to end).
4. B-roll files start with "BROLL_at_<time>". Put each one on the track ABOVE
   the main clips, starting at that time, and mute it.
5. Subtitles: Text > Local captions > import "subtitles.srt"
   (or use CapCut's auto captions).

Made by VisionAI - "{name}", {duration:.1f} s, for {platform}.
Easier option: the rendered MP4 (Export > Render MP4) can be imported into
CapCut as one clip, ready to post or to add effects and music.
"""


def export_capcut_pack(timeline: Timeline, out_dir: Path, *, srt_text: str | None = None,
                       timeout: int = 3600) -> Path:
    exe = ffmpeg_bin()
    out_dir.mkdir(parents=True, exist_ok=True)

    def cut(clip, dest: Path, with_audio: bool) -> None:
        dur = max(0.04, clip.source_end - clip.source_start)
        cmd = [exe, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{clip.source_start:.3f}",
               "-i", clip.source_path, "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset",
               "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
        cmd += ["-c:a", "aac", "-b:a", "160k"] if with_audio else ["-an"]
        cmd.append(str(dest))
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg cut failed for {clip.filename}: {proc.stderr[-400:]}")

    from backend.export.davinci import safe_name
    for n, clip in enumerate(timeline.clips_on("V1"), start=1):
        cut(clip, out_dir / f"{n:02d}_{safe_name(clip.label, 20)}_{safe_name(Path(clip.filename).stem, 30)}.mp4", True)
    for clip in [c for c in timeline.clips if c.track != "V1" and c.track.startswith("V")]:
        t = clip.timeline_start
        cut(clip, out_dir / f"BROLL_at_{int(t // 60)}m{t % 60:04.1f}s_{safe_name(Path(clip.filename).stem, 30)}.mp4", False)
    if srt_text:
        (out_dir / "subtitles.srt").write_text(srt_text, encoding="utf-8")
    profile = profile_for(timeline.platform)
    (out_dir / "HOW_TO_USE_IN_CAPCUT.txt").write_text(CAPCUT_HOWTO.format(
        aspect=profile["aspect"], name=timeline.name, duration=timeline.duration,
        platform=profile["label"]), encoding="utf-8")
    return out_dir
