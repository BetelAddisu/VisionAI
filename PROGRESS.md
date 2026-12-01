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

## 2026-12-01 — M1–M5 built (Betel approved PRD 01 + creative freedom)

Betel (stated): on Windows; will install free DaVinci Resolve; OK to send frames to Gemini;
wants an offline option too; platforms YouTube, Instagram, TikTok (not Telegram); CapCut if
possible; inspiration thumbnail -> own thumbnail; story -> edit + virality measure; a `.exe`.

### Environment
- Created personal cloud environment **VisionAI** (Betel approved) allowing Hugging Face hosts
  (`huggingface.co`, `us.aws.cdn.hf.co`, xet hosts) so offline models can be tested here.

### Built (see docs/prd/01–04 for details)
- **M1 visual understanding**: `visual` stage, Gemini / offline CLIP providers, vision cache,
  cloud->offline fallback, visual search, B-roll planning, story-beat planning, filler B-roll.
- **M2**: Groq Whisper provider (chunked, fallback), MiniLM meaning-based text search,
  auto re-embedding on model change.
- **M3**: platform table (YouTube/Shorts/Reels/TikTok); MP4 render with burned subtitles and
  B-roll overlays; Resolve XML with A1 audio, markers, frame size; CapCut pack; render/capcut
  background jobs; exports list + safe download.
- **M4**: story and edit virality estimates (rules + optional AI review, blended); thumbnails
  from inspiration (offline style + optional Gemini), face-aware crops.
- **UI**: Story & Virality, Thumbnails, Export & Render pages; keys + engine status in
  Settings; search shows spoken/on-screen + keyframes; video page shows "What VisionAI sees".
- **M5**: `backend/launcher.py`, `packaging/visionai.spec`, `packaging/smoke_test.py`,
  `.github/workflows/windows-app.yml` (Windows tests, build, self-check, smoke test, zip).

### Bugs found and fixed along the way (verified)
- Local Whisper transcription crashed with new PyAV (`open() got an unexpected keyword argument
  'metadata_errors'`) and the failure was hidden as "skipped" → audio passed as samples; real
  failures now surface.
- "Semantic" score mapped unrelated text to 50% → every transcript line matched weakly.
- Background worker only served the first project it started for; jobs queued after a restart
  never ran → one worker for all projects, started with the app.
- pip installs OpenCV 5, which removed the face detector → pinned `opencv-python-headless<5`.
- Server allowed any website to call it (CORS `*`) → removed (UI is same-origin).
- Tests wrote into the repo's `data/` folder → test settings now isolate `data_dir`.
- Export file names could contain characters invalid on Windows; exports overwrote `v1`.

### Verified here (Linux cloud session)
- 78 tests pass (`python -m pytest tests/ -q`).
- Real run: espeak voice clip transcribed correctly by Whisper; B-roll made from real photos
  found by CLIP search; story-driven plan → timeline → TikTok + YouTube MP4 renders checked
  visually (B-roll overlay + burned subtitles); CapCut pack; XML; thumbnails checked visually.
- UI driven in Chromium (Playwright): all new pages, no JavaScript errors.
- PyInstaller build on Linux passes `--self-check` and the full smoke test from a clean data
  folder (models downloaded fresh).

### Decisions made by Claude (Betel asked to be told)
1. Offline-first `auto` mode: cloud AI only when a key is set; every cloud feature falls back
   to an offline model on quota/network errors.
2. Default Gemini model alias `gemini-flash-latest` (configurable) — to verify with a real key.
3. CapCut via rendered MP4 + "CapCut pack" (CapCut does not import other editors' projects).
4. Subtitles drawn as images (Pillow) instead of ffmpeg's subtitle filter — avoids font and
   path-escaping problems on Windows.
5. Vertical renders centre-crop for now (smart reframing proposed next).
6. Virality = explainable rule checks + optional AI review; no dataset needed yet.
7. Windows app is one folder (not a single huge .exe): starts faster, fewer antivirus issues.
   Data in `%LOCALAPPDATA%\VisionAI`.
8. ffmpeg for Windows from gyan.dev "release essentials" (linked from ffmpeg.org).

### Still unknown / needs Betel
- DaVinci Resolve import of the XML (media linking, audio, markers, vertical frame size).
- Real footage on the i3 laptop: analysis speed, Whisper "small" speed.
- Gemini/Groq with real keys (model name, quotas). Free-tier limits change; verify at signup.
