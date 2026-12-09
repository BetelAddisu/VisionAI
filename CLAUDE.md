# Project: VisionAI
Purpose: AI video assistant: understands footage (speech + B-roll), scores story virality, plans/builds edits, renders for YouTube/Shorts/Reels/TikTok, exports to DaVinci Resolve + CapCut, makes thumbnails.
Stack (verified): Python 3.11+ / FastAPI / SQLite (FTS5) / ffmpeg + OpenCV 4 / faster-whisper / ONNX (CLIP, MiniLM) / Pillow; vanilla JS UI, no build step. Standalone app + Windows .exe (PyInstaller), not a plugin.
Run: `python -m uvicorn backend.main:app --host 0.0.0.0 --port 12000` → open http://localhost:12000
Install: `pip install -e ".[dev]"` (needs ffmpeg/ffprobe on PATH)
Test: `python -m pytest tests/ -q`
Config: `config/default.yaml`; override with `VISIONAI_CONFIG=<yaml>`.
Deploy: runs locally. Windows app built by .github/workflows/windows-app.yml (artifact VisionAI-windows). Architecture: AGENTS.md; plan: docs/ROADMAP.md.

Rules:
- Never invent facts about the code. Read it first.
- Show a plan (PRD in docs/prd/) and wait for approval before big changes.
- Update PROGRESS.md after every task. Maximum 3 attempts at one problem, then ask.
- No paid services before the grant. Never paste secrets in chat.
- Cloud sessions cannot run DaVinci Resolve; Resolve import must be tested on Betel's PC. The 'VisionAI' cloud environment allows Hugging Face (offline model downloads).

Secrets (names only): GEMINI_API_KEY, GROQ_API_KEY, YOUTUBE_CLIENT_ID/SECRET, META_APP_ID/SECRET, TIKTOK_CLIENT_KEY/SECRET — optional, entered in the app's Settings (stored in data/secrets.json on the user's PC). Never ask for them in chat.
Current status (2026-12-09): M0–M9 built (PRD 01–08: … colour grading, direct posting, timeline editor, clean-up, animated captions, scheduling, results, Mac test build), 161 tests pass. PR #1 merged; everything since (auto-index fix, posting, docs, PRD 08) on branch, not merged yet. Waiting for Betel: real-account posting/results test, editor with real footage, Resolve import, merge decision. Docs index: docs/README.md. See PROGRESS.md.
