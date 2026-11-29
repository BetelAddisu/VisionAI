# VisionAI — Progress Log

## 2026-11-29 — Phase 0: first run and status check (no code changes)

### What VisionAI is (verified from code)
- **Standalone local app**, not an editor plugin/extension. A Python FastAPI server
  (`backend/`) with a browser UI (`frontend/static/`, vanilla JS) served at `/`.
- It talks to DaVinci Resolve only by **exporting files**: an FCP7 XML timeline
  (`backend/export/xml_generator.py`) and `.srt` subtitles. There is no live
  connection to Resolve (no Resolve scripting API), and no Premiere/other editor support.
- Data: one SQLite database per project, under `data/projects/<id>/`.
- One commit of code (`feeeef4`) on top of 14 design documents (`00-…13-*.md`).

### Workflow the app implements
1. Create project → point at a folder of videos.
2. Index: scan, validate, hash, read metadata (ffprobe), thumbnails.
3. Analyze each video (background job): audio extract → scene detection →
   audio analysis (silence/loudness) → transcription (Whisper) → frame sampling →
   quality scores → text embeddings.
4. Search clips by text (POST `/search`).
5. Planner: brief → story sections (hook, setup, …, CTA) filled with clips found by search.
6. Build timeline from plan → export DaVinci XML + SRT.

### Verified results
- Installed deps in a venv (Python 3.13); ffmpeg present.
- `python -m pytest tests/ -q` → **51 passed** (12 s).
- Ran the real server (`uvicorn backend.main:app`) with 3 generated test clips:
  create project, index, analyze, scenes, search, plan, timeline, XML/SRT export
  all **returned without crashing**; all jobs `completed`.
- **But the output was empty**: search returned 0 results, plan had 0 clips,
  timeline duration 0, exported XML contained no clips.

### Findings (cause verified in code)
1. **Search only uses transcripts (spoken words).** `backend/search/engine.py` queries
   transcript FTS + transcript embeddings only. No speech → nothing is ever found →
   empty plans/timelines. Footage without dialogue (B-roll, music videos) is unusable.
2. **Vision is not implemented.** `backend/ai/vision/provider.py` always returns the
   "none" provider; the app never "sees" what is in a frame.
3. **"Semantic" search is not semantic.** Embeddings are a word-hashing trick
   (`hashing-v1`), so "car" will not match "vehicle".
4. **Target length ignored unless written in minutes.** `_target_seconds` in
   `backend/planner/planner.py` only parses "min"/short/medium/long; "15s" → 5-minute plan.
5. **Planner bug:** `_unresolved_buffer` is a class-level list shared by all planner
   instances (`planner.py:166`) — unresolved notes can leak between plans/threads.
6. **XML export is minimal and untested in Resolve:** fps hardcoded to 30 (source clips
   may be 25/24/60), empty `<format>`, `<file>` has no duration/rate/media info, all
   clips on one video track. **To verify** by importing into DaVinci Resolve on Betel's PC.
7. Speech model could not be tested in the cloud session: Hugging Face is blocked by
   this session's network, so Whisper could not download. Tests also skip it
   (`speech.provider: none`). Transcription is therefore **unverified end-to-end**.

### Still unknown (To verify)
- Does the XML import cleanly into DaVinci Resolve and link the media?
- Real transcription speed/quality on the target laptop (i3-7020U, 12 GB RAM).
- Betel's intended scope: standalone vs plugin, which editors.

## 2026-11-29 — M0: fixes, README, start scripts

Betel's direction (stated): must work on B-roll / no-speech footage; goal is a strong
analyzer + editor with feedback for YouTube success; prefer free AI APIs over local models;
Resolve plugin if possible; wants an easy way to install (asked about .exe) and a README.

### Changed
- `backend/planner/planner.py`: target length now parses `15s`, `90 seconds`, `2 min 30 s`,
  `1:30`, bare seconds (finding 4). `_unresolved_buffer` is now per instance (finding 5).
- `backend/timeline/builder.py`: timeline fps = most common source fps (was fixed 30).
- `backend/export/xml_generator.py`: one `<track>` per timeline track (V1/V2), NTSC flag for
  29.97/23.976/59.94, `<samplecharacteristics>` rate, each `<file>` fully defined once then
  referenced by id (FCP7 convention), DOCTYPE added.
- Added tests: target length parsing, NTSC rate flags, buffer isolation, source fps + single
  file definition. **55 passed.**
- Added `README.md`, `start-windows.bat`, `start.sh`, `.gitattributes`, `docs/ROADMAP.md`,
  `docs/prd/01-visual-understanding.md`.

### Verified
- `start.sh` from a clean copy: venv created, deps installed (~3 min), server answered 200.
- `start-windows.bat`: **not tested** (no Windows here). Betel to test.
- XML still **not tested in Resolve** (needs Betel's PC).

### Research (web, 29 Nov 2026 — limits change, verify at signup)
- Resolve scripting/Workflow Integration plugins are Studio-only; reports (Puget Systems,
  CineD) say free Resolve 21.1 removed scripting entirely → a true Resolve plugin needs Studio.
- Gemini API has a free tier with video/image understanding; exact free limits not confirmed.
- Groq free tier offers Whisper large-v3; 25 MB file limit confirmed in Groq docs.
