# VisionAI architecture

For developers and AI coding sessions. User-facing docs: [USER_GUIDE.md](USER_GUIDE.md).
Short repository map: [AGENTS.md](../AGENTS.md). The original August 2026 design documents
(`00-overview.md` … `13-roadmap.md` in the repository root) describe the first plan; where they
disagree with this file, this file and the code win.

## 1. Shape of the app

```
 Browser (vanilla JS SPA, frontend/static)          VisionAI.exe / uvicorn
        │  fetch /api/...                                   │
        ▼                                                   ▼
 FastAPI app (backend/api) ── TrustedHost + cross-site guard middleware
        │
        ├── routes → ProjectContext (one SQLite DB per project, WAL)
        │
        ├── JobQueue (SQLite table) ◄── Worker: 2 lanes
        │        heavy lane:  index · analyze_video · plan · render · capcut   (1 at a time)
        │        network lane: publish                                        (uploads)
        │
        └── AI providers (backend/ai): "auto" = cloud if a key is set, else offline
               speech: Groq Whisper large-v3 │ faster-whisper (local)
               vision: Gemini                │ CLIP tags (ONNX, local)
               embeddings: MiniLM (ONNX)     │ hashing fallback
               LLM:   Gemini / Groq / OpenAI-compatible │ rules only
```

Everything runs on `127.0.0.1`. There is no cloud backend of our own; the only outbound
calls are to the AI providers (only with the user's keys), Hugging Face (one-time model
download) and the posting platforms (only after the user connects an account).

## 2. Data flow

```
folder of videos
  → indexing/   scan, validate (ffprobe), two-stage hash, metadata, thumbnail
  → pipeline/   scenes → audio → transcription → frames → quality → visual → embeddings
                (each stage records its state; reruns skip finished stages)
  → search/     FTS5 keyword + semantic (MiniLM) + visual (CLIP) + metadata → ranking
  → planner/    brief/story + platform rules + style → grounded EditPlan (only real clips)
  → timeline/   EditPlan → Timeline (V1 main, V2 B-roll, A1, markers, subtitles), validator
  → creative/   virality (story + edit), thumbnails, style learning, shorts, publishing kit, colour
  → export/     Resolve XML (FCP7 xmeml), SRT, MP4 render (ffmpeg), CapCut pack, LUT, proxies
  → publish/    OAuth + uploads to YouTube / TikTok / Instagram / Facebook, or assisted posting
```

## 3. Modules

| Folder | Responsibility | Key files |
|---|---|---|
| `backend/config/` | Settings (pydantic-settings) from `config/default.yaml` + `VISIONAI_CONFIG`; per-user data dir on Windows (`%LOCALAPPDATA%\VisionAI`) | `settings.py` |
| `backend/core/` | Projects: create/list/delete, `ProjectContext` | `project_manager.py` |
| `backend/database/` | SQLite connection (WAL, `transaction(immediate=True)`), migrations `0001`–`0005` (0005: word timings, `jobs.run_after`, `renders`, `video_results`), repository | `connection.py`, `repository.py`, `migrations/` |
| `backend/indexing/` | Find videos, metadata, hashes, thumbnails; enqueue analysis for new/changed files | `indexer.py` |
| `backend/pipeline/` | Analysis orchestrator and stages | `stages/{scenes,audio,audio_analysis,transcription,frames,quality,visual,embeddings}.py` |
| `backend/ai/` | Provider interfaces and implementations; Gemini client; ONNX CLIP; HTTP helper with quota cooldown | `speech/`, `vision/`, `embedding/`, `planner/`, `gemini.py`, `clip_model.py`, `http.py` |
| `backend/search/` | Query parsing, keyword/semantic/visual search, ranking | `engine.py`, `query_parser.py`, `ranking.py` |
| `backend/planner/` | Grounded edit planning, platform rules (lengths, aspect), editing rules | `planner.py`, `platform_rules.py`, `editing_rules.py` |
| `backend/timeline/` | Timeline model, builder, validator, subtitles; manual editing (layout, save/reset keeping the AI original, subtitles rebuilt from word timings); word timings (real or estimated) | `builder.py`, `models.py`, `validator.py`, `subtitles.py`, `editing.py`, `words.py` |
| `backend/creative/` | Virality estimate, thumbnails, style templates, shorts, publishing kit, colour grading, clean-up (bad takes, fillers, repeats, pauses) | `virality.py`, `thumbnails.py`, `style.py`, `shorts.py`, `publish.py`, `color.py`, `cleanup.py` |
| `backend/export/` | Resolve XML, SRT, MP4 render (one- or two-pass, `preview` quality = half size), animated captions (Pillow PNG per caption event, 5 styles, safe zones), fonts, proxies | `xml_generator.py`, `davinci.py`, `render.py`, `captions.py`, `srt.py` |
| `backend/publish/` | OAuth (PKCE where supported), token store, platform uploaders, assisted posting, service | `oauth.py`, `store.py`, `youtube.py`, `meta.py`, `tiktok.py`, `assisted.py`, `service.py`, `net.py`, `results.py` (YouTube Analytics: totals, retention, what was on screen, personal benchmarks) |
| `backend/jobs/` + `jobs_handlers/` | Job queue (atomic claim), worker lanes, recovery of interrupted jobs | `queue.py`, `worker.py`, `handlers.py` |
| `backend/api/` | FastAPI app, middleware, routes | `app.py`, `routes/*.py` |
| `backend/utils/` | ffmpeg helpers (cuts, silence, loudness), Unicode-safe image IO, Windows short paths | `media_tools.py`, `imageio.py`, `video.py` |
| `backend/launcher.py` | What `VisionAI.exe` / the Mac app runs: free port 12000–12049, bundled ffmpeg (Windows) or Homebrew ffmpeg (macOS), opens browser, `--self-check` | |
| `frontend/static/` | Single-page UI, no build step | `index.html`, `js/app.js`, `js/api.js`, `js/editor.js` (timeline editor + player), `css/app.css` |
| `packaging/` | PyInstaller spec, launcher entry, end-to-end smoke test, `START_HERE.txt`, `START_HERE_MAC.txt` | |

## 4. Background jobs

- Jobs live in each project's SQLite DB (`jobs` table). Types: `index`, `analyze_video`,
  `plan`, `render`, `capcut`, `publish`.
- A job with `run_after` (scheduled post) is not claimed before that time. Only jobs that
  haven't started can be cancelled.
- A finished (non-preview) render is recorded in `renders` with a copy of its timeline, so a
  posted file can be traced back to what was on screen when fetching results.
- The worker claims jobs atomically. The **heavy lane** runs one job at a time (target laptop:
  i3, 12 GB RAM); the **network lane** runs uploads so a long upload does not block analysis.
- On start, interrupted jobs are put back in the queue — **except `publish`**, which is marked
  failed so a post is never sent twice. Platform calls that create or publish a post are never
  retried automatically (`retries=0`).

## 5. Security and privacy

- Server binds to `127.0.0.1`. `TrustedHostMiddleware` accepts `127.0.0.1`, `localhost`,
  `testserver` (+ `VISIONAI_ALLOWED_HOSTS`). No CORS. A middleware refuses cross-site
  non-GET requests (`Sec-Fetch-Site` / `Origin`), so a web page can't drive the local API.
- API keys: `data/secrets.json`, write-only through the API (never returned). Posting tokens:
  `data/connections.json`. Neither is logged.
- The user's footage is only read; outputs go to the project's `exports` folder.
- Inspiration videos are deleted after the style is learned.

## 6. Storage layout

```
<data dir>/                         %LOCALAPPDATA%\VisionAI\data on the Windows app, ./data from source
  projects/<project id>/database.sqlite   per-project DB (videos, scenes, transcript, visual,
                                          embeddings, word timings, plans, timelines, jobs, styles,
                                          publish history, renders, video results)
  projects/<project id>/cache/            thumbnails, audio, frames, analysis cache, previews/
  projects/<project id>/exports/          renders, XML, SRT, CapCut packs, LUTs, thumbnails
  cache/  models/  logs/application.log
  secrets.json  connections.json
```

## 7. API surface

All routes are under `/api` (see `backend/api/routes/`). Grouped:

- **Projects:** `GET/POST /projects`, `GET/DELETE /projects/{id}`, `POST /projects/{id}/index`
- **Videos:** `GET /projects/{id}/videos`, `GET …/videos/{vid}`, `POST …/videos/{vid}/analyze`,
  `POST …/videos/{vid}/retry?force=`, `GET …/videos/{vid}/media` (Range),
  `GET …/videos/{vid}/{transcript,scenes,visual}`, `GET …/visual/{segment}/keyframe`
- **Jobs:** `GET …/jobs`, `GET …/jobs/{job}`, `POST …/jobs/{job}/cancel`, `POST …/jobs/run`
- **Search:** `POST …/search`
- **Planner:** `POST …/plan`, `GET …/plans`, `GET …/plans/{session}`
- **Timelines:** `GET/POST …/timelines`, `GET …/timelines/{tid}`, `POST …/timelines/{tid}/{analyze,export,export-srt,render,capcut,publish-kit}`
- **Editing:** `PUT …/timelines/{tid}/edit`, `POST …/timelines/{tid}/reset`,
  `POST …/timelines/{tid}/cleanup`, `POST …/timelines/{tid}/cleanup/apply`,
  `POST …/timelines/{tid}/preview`, `GET …/timelines/{tid}/preview-file`, `GET /caption-styles`
- **Colour:** `GET /color/looks`, `GET/PUT …/timelines/{tid}/grade`,
  `POST …/timelines/{tid}/color/{recommend,preview,lut}`, `GET/POST …/luts`
- **Creative:** `POST …/story/analyze`, `POST …/thumbnails`, `POST …/inspiration`,
  `GET …/styles`, `DELETE …/styles/{style}`, `POST …/shorts`, `GET/POST …/music`
- **Exports:** `GET …/exports`, `GET …/exports/download`
- **Posting:** `GET /publish/status`, `GET /publish/connect/{platform}`,
  `GET /publish/oauth/{platform}/callback`, `POST /publish/disconnect/{platform}`,
  `POST …/publish` (optional `schedule_at`), `POST …/publish/assisted`, `GET …/publish/history`,
  `GET …/publish/scheduled`, `POST …/publish/{publish_id}/results`, `GET …/results/benchmarks`
- **Settings:** `GET /settings/app`, `GET /settings/providers`, `GET/PUT /settings/keys`,
  `POST /settings/keys/{name}/test`, `GET/PUT …/settings` (per project), `GET /platforms`

(`…` = `/projects/{id}`.)

## 8. Testing

`python -m pytest tests/ -q` — 161 tests, no network: `tmp_settings` isolates data in a temp
folder and sets speech/vision/visual search/LLM to `none`; visual tests use a stub CLIP;
posting tests use fake platform servers. Test videos are generated with ffmpeg in
`tests/conftest.py`.

| Folder | Files |
|---|---|
| `tests/unit/` | cloud_providers, creative, embedding_provider, planner_rules, query_parser, ranking, timeline |
| `tests/integration/` | analysis_pipeline, color, exports, frontend, indexing, editing, inspiration_and_tools, jobs, planner_timeline_export, prd08_review_fixes, publish, review_fixes, schedule_results, search, visual |
| `tests/e2e/` | api_workflow |

The Windows workflow (`.github/workflows/windows-app.yml`) runs the tests on Windows, builds
the app with PyInstaller, runs `VisionAI.exe --self-check`, and runs `packaging/smoke_test.py`
end to end from folders with accented names. The Mac workflow (`.github/workflows/mac-app.yml`)
does the same on macOS with Homebrew ffmpeg and uploads an unsigned `VisionAI-mac` zip.

## 9. Not testable from a cloud session

DaVinci Resolve import, real posting sign-ins, real footage on the target laptop, real
Gemini/Groq keys. These are listed in [ROADMAP.md](ROADMAP.md#needs-betel-cannot-be-done-from-a-cloud-session).
