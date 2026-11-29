# Project: VisionAI
Purpose: Local AI assistant that indexes a folder of videos, finds clips, plans an edit and exports a timeline (XML + SRT) for DaVinci Resolve.
Stack (verified): Python 3.11+ / FastAPI / SQLite (FTS5) / ffmpeg + OpenCV / faster-whisper; vanilla JS UI, no build step. Standalone app, not a plugin.
Run: `python -m uvicorn backend.main:app --host 0.0.0.0 --port 12000` → open http://localhost:12000
Install: `pip install -e ".[dev]"` (needs ffmpeg/ffprobe on PATH)
Test: `python -m pytest tests/ -q`
Config: `config/default.yaml`; override with `VISIONAI_CONFIG=<yaml>`.
Deploy: none (runs locally on the user's computer). Architecture details: AGENTS.md.

Rules:
- Never invent facts about the code. Read it first.
- Show a plan (PRD in docs/prd/) and wait for approval before big changes.
- Update PROGRESS.md after every task. Maximum 3 attempts at one problem, then ask.
- No paid services before the grant. Never paste secrets in chat.
- Cloud sessions cannot run DaVinci Resolve or reach Hugging Face; Resolve import must be tested on Betel's PC.

Secrets (names only): none required by default. Optional LLM via `openai-compatible` provider in config.
Current status (2026-11-29): M0 done (bug fixes, README, start scripts; 55 tests pass). Next: M1 visual understanding (docs/prd/01), awaiting approval. Search still transcript-only; XML untested in Resolve. Roadmap: docs/ROADMAP.md.
