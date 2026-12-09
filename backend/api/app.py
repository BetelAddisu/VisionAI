"""FastAPI application factory."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import router
from backend.config import get_settings
from backend.logging import configure_logging, get_logger

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "static"


def create_app(container=None) -> FastAPI:
    settings = get_settings()
    configure_logging(level=settings.logging.level, fmt=settings.logging.format,
                      log_dir=str(settings.logs_path))
    log = get_logger("api")

    app = FastAPI(
        title=settings.app.name,
        version=settings.app.version,
        description="Local-first AI video post-production assistant.",
    )
    # Only answer requests addressed to this computer by name (blocks "DNS
    # rebinding" pages that pretend to be localhost). Add hosts (e.g. a LAN IP)
    # with VISIONAI_ALLOWED_HOSTS=host1,host2.
    import os

    from starlette.middleware.trustedhost import TrustedHostMiddleware
    extra = [h.strip() for h in os.environ.get("VISIONAI_ALLOWED_HOSTS", "").split(",") if h.strip()]
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=["127.0.0.1", "localhost", "testserver", *extra])
    # Refuse state-changing requests sent by other websites (cross-site form posts):
    # browsers mark them with Sec-Fetch-Site / Origin.
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse

    async def same_site_only(request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            site = request.headers.get("sec-fetch-site", "")
            origin = request.headers.get("origin", "")
            host = request.headers.get("host", "")
            if site == "cross-site" or (origin and origin.split("://", 1)[-1] != host):
                return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
        return await call_next(request)
    app.add_middleware(BaseHTTPMiddleware, dispatch=same_site_only)
    # No CORS: the UI is served from this same server. Allowing other origins
    # would let any website you visit read your files/keys via localhost.

    if container is None:
        from backend.app_container import AppContainer
        container = AppContainer()

    app.state.container = container

    @app.on_event("startup")
    def _start_worker() -> None:
        # Pending jobs (e.g. queued before a restart) run without user action.
        worker = getattr(container, "worker", None)
        if worker is not None and getattr(container, "autostart_worker", True):
            worker.start_background()
    app.include_router(router, prefix="/api")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "app": settings.app.name,
                "version": settings.app.version}

    @app.get("/api/projects/{project_id}/videos/{video_id}/thumbnail")
    def video_thumbnail(project_id: str, video_id: str):
        ctx = container.project_manager.open_project(project_id)
        video = ctx.repo.get_video(video_id)
        if not video or not video.get("thumbnail_path"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Thumbnail not found")
        thumb = Path(video["thumbnail_path"])
        if not thumb.exists():
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Thumbnail file missing")
        return FileResponse(thumb)

    # Serve the frontend SPA (static files, no build step).
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/")
        def index():
            return FileResponse(STATIC_DIR / "index.html")

        @app.get("/app/{full_path:path}")
        def spa(full_path: str):
            # Client-side routing fallback.
            return FileResponse(STATIC_DIR / "index.html")

    log.info("application created", extra={"action": "startup", "status": "done"})
    return app
