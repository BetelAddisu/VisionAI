"""Settings routes: project + app configuration."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.api.deps import get_project_context
from backend.config import get_settings
from backend.core import ProjectContext

router = APIRouter()


class SettingUpdate(BaseModel):
    key: str
    value: str


@router.get("/projects/{project_id}/settings")
def list_settings(ctx: ProjectContext = Depends(get_project_context)) -> dict[str, Any]:
    return ctx.repo.get_all_settings()


@router.put("/projects/{project_id}/settings")
def set_setting(payload: SettingUpdate,
                ctx: ProjectContext = Depends(get_project_context)) -> dict:
    ctx.repo.set_setting(payload.key, payload.value)
    return {"ok": True, "key": payload.key}


@router.get("/settings/app")
def app_settings() -> dict[str, Any]:
    settings = get_settings()
    return {
        "app": settings.app.model_dump(),
        "indexing": settings.indexing.model_dump(),
        "pipeline": settings.pipeline.model_dump(),
        "proxy": settings.proxy.model_dump(),
        # Never send key values to the browser.
        "models": {name: {k: v for k, v in cfg.items() if k != "api_key"}
                   for name, cfg in settings.models.model_dump().items()},
        "search": settings.search.model_dump(),
    }


# ---- Free AI service keys (stored only on this computer) -----------------
class KeyUpdate(BaseModel):
    name: str
    value: str = ""


@router.get("/settings/keys")
def key_status() -> dict[str, Any]:
    from backend.config.secrets import secret_status
    return secret_status()


@router.put("/settings/keys")
def set_key(payload: KeyUpdate) -> dict[str, Any]:
    from fastapi import HTTPException

    from backend.config.secrets import KNOWN_KEYS, secret_status, set_secret
    if payload.name not in KNOWN_KEYS:
        raise HTTPException(status_code=400, detail=f"Unknown key '{payload.name}'")
    set_secret(payload.name, payload.value)
    return secret_status()


@router.post("/settings/keys/{name}/test")
def test_key(name: str) -> dict[str, Any]:
    """Make one tiny request to check that a saved key works."""
    from backend.config.secrets import get_secret
    key = get_secret(name)
    if not key:
        return {"ok": False, "message": "No key saved yet."}
    try:
        if name == "gemini":
            from backend.ai.gemini import GeminiClient
            settings = get_settings()
            model = settings.models.llm.model if settings.models.llm.model.startswith("gemini") else ""
            reply = GeminiClient(key, model, timeout=30).generate(
                "Reply with the single word: ok", max_tokens=10)
            return {"ok": True, "message": f"Gemini works (replied: {reply.strip()[:20]})"}
        if name == "groq":
            import urllib.request
            req = urllib.request.Request("https://api.groq.com/openai/v1/models",
                                         headers={"Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                ok = resp.status == 200
            return {"ok": ok, "message": "Groq works" if ok else "Groq did not accept the key"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"Key test failed: {str(exc)[:300]}"}
    return {"ok": False, "message": f"Unknown key '{name}'"}


@router.get("/settings/providers")
def provider_status() -> dict[str, Any]:
    """Which AI engine each feature will use right now (cloud or offline)."""
    from backend.ai import get_embedding_provider, get_llm_provider, get_speech_provider
    from backend.ai.vision.provider import get_vision_provider
    settings = get_settings()

    def info(provider) -> dict[str, Any]:
        try:
            return {"engine": provider.model_version, "available": bool(provider.available)}
        except Exception as exc:  # noqa: BLE001
            return {"engine": "error", "available": False, "error": str(exc)}

    clip_cfg = settings.models.visual_search.provider
    return {
        "speech": info(get_speech_provider(settings)),
        "vision": info(get_vision_provider(settings)),
        "visual_search": {"engine": "clip-vit-b32 (offline)" if clip_cfg == "clip" else "off",
                          "available": clip_cfg == "clip"},
        "text_search": info(get_embedding_provider(settings)),
        "assistant": info(get_llm_provider(settings)),
    }


@router.get("/platforms")
def platforms() -> list[dict[str, Any]]:
    from backend.planner.platform_rules import public_platforms
    return public_platforms()
