"""Creative routes: story/edit virality estimate and thumbnail generation."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from backend.api.deps import get_project_context
from backend.config import get_settings
from backend.core import ProjectContext

router = APIRouter()


def gemini_client():
    """A Gemini client when a key is saved, else None."""
    from backend.ai.gemini import GeminiClient
    from backend.config.secrets import get_secret
    settings = get_settings()
    key = get_secret("gemini", settings)
    if not key:
        return None
    model = settings.models.llm.model if settings.models.llm.model.startswith("gemini") else ""
    return GeminiClient(key, model)


class StoryRequest(BaseModel):
    story: str = ""
    brief: str = ""
    platform: str = "tiktok"


@router.post("/projects/{project_id}/story/analyze")
def analyze_story_route(payload: StoryRequest,
                        ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.ai import get_llm_provider
    from backend.creative.virality import analyze_story
    if not (payload.story.strip() or payload.brief.strip()):
        raise HTTPException(status_code=400, detail="Write a story or a brief first.")
    report = analyze_story(payload.story, brief=payload.brief, platform=payload.platform,
                           llm=get_llm_provider(get_settings()))
    return report.to_dict()


@router.post("/projects/{project_id}/timelines/{timeline_id}/analyze")
def analyze_edit_route(timeline_id: str,
                       ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.creative.virality import analyze_edit
    from backend.timeline.models import Timeline
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise HTTPException(status_code=404, detail="Timeline not found")
    report = analyze_edit(Timeline.from_record(record), ctx).to_dict()
    # Your own posted videos' real results, next to the estimate.
    from backend.publish.results import benchmark_notes, benchmarks
    b = benchmarks(ctx)
    report["personal"] = b
    report["notes"] = list(report.get("notes") or []) + benchmark_notes(b)
    return report


ALLOWED_IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


@router.post("/projects/{project_id}/thumbnails")
def make_thumbnails(title: str = Form(""), text: str = Form(""), platform: str = Form("youtube"),
                    count: int = Form(3), inspo: UploadFile | None = File(None),
                    ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.creative.thumbnails import generate_thumbnails
    inspo_path = None
    if inspo is not None and inspo.filename:
        ext = Path(inspo.filename).suffix.lower()
        if ext not in ALLOWED_IMAGE:
            raise HTTPException(status_code=400, detail="Inspiration must be an image (jpg/png/webp).")
        folder = Path(ctx.cache_path) / "inspo"
        folder.mkdir(parents=True, exist_ok=True)
        inspo_path = folder / f"{uuid.uuid4().hex}{ext}"
        with inspo_path.open("wb") as f:
            shutil.copyfileobj(inspo.file, f)
    try:
        result = generate_thumbnails(ctx, title=title, text=text, platform=platform,
                                     inspo_path=str(inspo_path) if inspo_path else None,
                                     count=max(1, min(count, 6)), gemini=gemini_client())
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - e.g. OpenCV errors on odd images
        raise HTTPException(status_code=400, detail=f"Could not use that image: {exc}") from exc
    root = Path(ctx.exports_path)
    for t in result["thumbnails"]:
        t["export_path"] = Path(t["path"]).relative_to(root).as_posix()
    return result


# ---- Video inspiration / style templates ----------------------------------
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
MAX_INSPIRATION_BYTES = 1024 * 1024 * 1024   # 1 GB
MAX_MUSIC_BYTES = 100 * 1024 * 1024           # 100 MB
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                 "youtu.be", "www.youtu.be"}


def _save_upload(upload: UploadFile, dest: Path, limit: int) -> None:
    """Copy an upload to disk, refusing files over ``limit`` bytes."""
    written = 0
    try:
        with dest.open("wb") as f:
            while chunk := upload.file.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    raise HTTPException(status_code=400, detail=(
                        f"File too large (max {limit // (1024 * 1024)} MB)."))
                f.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def _is_youtube(url: str) -> bool:
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in YOUTUBE_HOSTS


@router.get("/projects/{project_id}/styles")
def list_styles(ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.creative.style import preset_templates
    return {"presets": preset_templates(), "inspirations": ctx.repo.list_style_templates()}


@router.post("/projects/{project_id}/inspiration")
def add_inspiration(name: str = Form(""), youtube_url: str = Form(""),
                    video: UploadFile | None = File(None),
                    ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.creative.style import analyze_inspiration
    url = youtube_url.strip()
    if url and not _is_youtube(url):
        raise HTTPException(status_code=400, detail=(
            "Only YouTube links can be read directly (through Google's Gemini). For TikTok, "
            "Instagram or Telegram, save the video first and upload the file."))
    path = None
    folder = Path(ctx.cache_path) / "inspiration"
    if video is not None and video.filename:
        ext = Path(video.filename).suffix.lower()
        if ext not in VIDEO_EXT:
            raise HTTPException(status_code=400, detail="Inspiration must be a video file (mp4, mov, webm…).")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uuid.uuid4().hex}{ext}"
        _save_upload(video, path, MAX_INSPIRATION_BYTES)
    if not path and not url:
        raise HTTPException(status_code=400, detail="Upload a video or paste a YouTube link.")
    try:
        tpl = analyze_inspiration(video_path=str(path) if path else None, youtube_url=url or None,
                                  name=name.strip() or (video.filename if path else "YouTube inspiration"),
                                  gemini=gemini_client())
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - timeouts, unreadable files, OpenCV errors
        raise HTTPException(status_code=400, detail=f"Could not analyze that video: {exc}") from exc
    finally:
        if path and path.exists():
            path.unlink()  # only the style is kept, never the other creator's video
    tpl["youtube_url"] = url or None
    ctx.repo.save_style_template(tpl)
    return tpl


@router.delete("/projects/{project_id}/styles/{style_id}")
def delete_style(style_id: str, ctx: ProjectContext = Depends(get_project_context)) -> dict:
    ctx.repo.delete_style_template(style_id)
    return {"deleted": True}


# ---- Automatic Shorts, publishing kit, background music --------------------
class ShortsRequest(BaseModel):
    count: int = 3
    platform: str = "tiktok"
    length: float = 30
    video_id: str | None = None


@router.post("/projects/{project_id}/shorts")
def make_shorts(payload: ShortsRequest,
                ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.ai import get_llm_provider
    from backend.creative.shorts import generate_shorts
    try:
        shorts = generate_shorts(ctx, count=max(1, min(payload.count, 10)),
                                 platform=payload.platform, length=max(8.0, payload.length),
                                 video_id=payload.video_id, llm=get_llm_provider(get_settings()))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"shorts": shorts}


@router.post("/projects/{project_id}/timelines/{timeline_id}/publish-kit")
def publish_kit(timeline_id: str,
                ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.ai import get_llm_provider
    from backend.creative.publish import build_publish_kit
    from backend.timeline.models import Timeline
    record = ctx.repo.get_timeline(timeline_id)
    if not record:
        raise HTTPException(status_code=404, detail="Timeline not found")
    return build_publish_kit(ctx, Timeline.from_record(record), llm=get_llm_provider(get_settings()))


AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


def music_dir(ctx) -> Path:
    d = Path(ctx.cache_path) / "music"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.get("/projects/{project_id}/music")
def list_music(ctx: ProjectContext = Depends(get_project_context)) -> list[str]:
    return sorted(p.name for p in music_dir(ctx).iterdir() if p.suffix.lower() in AUDIO_EXT)


@router.post("/projects/{project_id}/music")
def upload_music(music: UploadFile = File(...),
                 ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    from backend.export.davinci import safe_name
    ext = Path(music.filename or "").suffix.lower()
    if ext not in AUDIO_EXT:
        raise HTTPException(status_code=400, detail="Music must be an audio file (mp3, wav, m4a…).")
    name = safe_name(Path(music.filename).stem, 50) + ext
    _save_upload(music, music_dir(ctx) / name, MAX_MUSIC_BYTES)
    return {"name": name}
