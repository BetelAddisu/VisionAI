# VisionAI — Repository Knowledge

## Overview
Local-first AI video assistant (understand footage → story/virality → plan → edit → grade → render → post), with exports to DaVinci Resolve and CapCut. Python/FastAPI backend, SQLite database, vanilla JS frontend (no build step).

## Architecture
- `backend/config/` — Settings (pydantic-settings), YAML config loading
- `backend/core/` — ProjectContext, ProjectManager
- `backend/database/` — Connection, migrations, repository
- `backend/indexing/` — VideoIndexer (scanner, validator, hasher, metadata, thumbnails)
- `backend/pipeline/` — AnalysisPipeline orchestrator + stages (scenes, audio, transcription, frames, quality, visual, embeddings)
- `backend/ai/` — Provider interfaces + implementations: speech (local Whisper, Groq), vision (Gemini, offline CLIP tags), embeddings (MiniLM, hashing), LLM (Gemini, Groq, OpenAI-compatible); `clip_model.py`, `gemini.py`, `http.py`
- `backend/creative/` — virality estimate (story/edit), thumbnails, colour grading (color.py), style templates (inspiration/presets), shorts, publishing kit, clean-up (cleanup.py: bad takes, fillers, repeats, pauses)
- `backend/utils/media_tools.py` — ffmpeg cut/silence/loudness detection
- `backend/publish/` — posting: OAuth (oauth.py), youtube.py, meta.py (Instagram/Facebook), tiktok.py, assisted.py, service.py, results.py (YouTube Analytics retention + benchmarks)
- `backend/launcher.py` + `packaging/` — Windows and Mac apps (PyInstaller), smoke test
- `backend/search/` — SearchEngine (FTS5 keyword + semantic + metadata + ranking)
- `backend/planner/` — AIPlanner (grounded, rule-based + optional LLM refinement)
- `backend/timeline/` — TimelineBuilder, models, validator, subtitles, editing.py (manual edits, layout, reset), words.py (word timings, estimated for old transcripts)
- `backend/export/` — DaVinci XML generator, SRT, MP4 render (incl. half-size preview), captions.py (animated caption styles), CapCut pack, proxy workflow
- `backend/jobs/` — JobQueue, JobHandler, worker, recovery
- `backend/api/` — FastAPI app, routes, deps
- `frontend/static/` — SPA (index.html, css/app.css, js/api.js, js/editor.js, js/app.js)

## Key Commands
- Run server: `python -m uvicorn backend.main:app --host 0.0.0.0 --port 12000`
- Run tests: `python -m pytest tests/ -q`
- UI: served at `/` by the FastAPI app (static files, no separate frontend server)

## Config
- Default config: `config/default.yaml`
- Override via `VISIONAI_CONFIG` env var pointing to a YAML file
- AI providers default to `auto` (cloud when a key is set, else offline); `none` skips cleanly

## Hardware Constraints
Target: Intel Core i3-7020U, 12GB RAM, Intel UHD 620, HDD. Default: 1 heavy AI job at a time, sequential pipeline stages, model unloading between stages, proxy media support.

## Testing
- 161 tests, no network (`tmp_settings` fixture: temp data dir; speech/vision/visual_search/llm = none; stub CLIP; fake platform APIs for posting)
- unit: cloud_providers, creative, embedding_provider, planner_rules, query_parser, ranking, timeline
- integration: analysis_pipeline, color, exports, frontend, indexing, editing, inspiration_and_tools, jobs, planner_timeline_export, prd08_review_fixes, publish, review_fixes, schedule_results, search, visual
- e2e: api_workflow
- Test videos generated via ffmpeg in `tests/conftest.py`
- Windows CI (`.github/workflows/windows-app.yml`): tests on Windows, PyInstaller build, `--self-check`, `packaging/smoke_test.py`; Mac CI (`mac-app.yml`) the same on macOS

## API Surface
All routes under `/api`; full grouped list in `docs/ARCHITECTURE.md` §7. Groups: projects, videos (incl. retry, media),
jobs, search, planner, timelines (export/render/capcut/analyze/publish-kit; edit/reset/cleanup/preview), colour (looks, grade,
recommend/preview/lut, luts), creative (story, thumbnails, inspiration, styles, shorts, music),
exports, posting (`/publish/*` + per-project publish/assisted/history/scheduled/results/benchmarks), settings (app, providers,
keys, per-project), platforms.

## Docs
`docs/README.md` is the index: USER_GUIDE, ARCHITECTURE, TROUBLESHOOTING, POSTING_SETUP, ROADMAP,
MARKET_RESEARCH, PRDs in `docs/prd/`; CHANGELOG.md and PROGRESS.md in the root. Root `00-…13-*.md`
are the original (historical) design docs.
