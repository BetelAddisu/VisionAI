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
    return analyze_edit(Timeline.from_record(record), ctx).to_dict()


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
