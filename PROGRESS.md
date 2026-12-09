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
- 78 tests passed at this point (85 after the review fixes below).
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

### Windows build (GitHub Actions) — verified
- Run on commit e2c39b3: Windows tests 78/78, PyInstaller build, `--self-check`, and the
  end-to-end smoke test against the real VisionAI.exe all passed (bundled ffmpeg 9.1, gyan.dev).
  Artifact `VisionAI-windows` ≈ 233 MB. First run failed (ffmpeg URL 404, then one
  Windows-only path bug in the XML file URL) — both fixed.

### Fresh-context review (separate agent, read only the diff) — 12 findings, all fixed
1. Short sections kept the 3 s search padding and cut off the matched words → trims to the
   real speech (`match_start/match_end` on search results).
2. Neighbouring padded transcript hits overlapped → the same speech could play twice →
   planner tracks used time ranges per video.
3. Two heavy jobs could run at once / one job claimed twice → atomic claim, single job lock,
   "Run analysis jobs" button now only wakes the background worker.
4. Windows: deleting a project failed while the worker held its database open → close
   connections from all threads; worker skips projects being deleted; deleting during a
   running job returns a clear message.
5. Jobs left "running" after closing the app stayed stuck → requeued on start.
6. Burned subtitles silently dropped above 120 cues → all subtitles are now one image track.
7. ffmpeg option detection failed for git/nightly builds → detected more robustly.
8. Whole WAV loaded into memory for local Whisper → 15-minute chunks.
9. DNS-rebinding protection → server only answers requests for 127.0.0.1/localhost
   (extra hosts via `VISIONAI_ALLOWED_HOSTS`).
10. Gemini answers numbered from 0 would shift descriptions → handled.
11. After a free-tier quota error every video waited through retries → 15-min cooldown, then
    offline models are used straight away.
12. Very wide inspiration images crashed → clamped; image errors return a clear message.
- 85 tests pass; real Whisper transcription re-verified with the chunked reader.

## 2026-12-01 — M6 (PRD 05): video inspiration + ideas from the original plan

Betel (stated): wants inspiration from videos (TikTok, Instagram, Telegram, YouTube) like the
thumbnail inspiration; asked whether original videos are changed (answer, verified in code:
no — VisionAI only reads the folder; everything it makes goes to its own data folder); asked
to bring in good ideas from the original step-by-step design documents.

### Built
- **Video inspiration** (`backend/creative/style.py`): measured offline from a file — length,
  vertical/horizontal, cuts (ffmpeg scene detection on full colour), average/min/max shot,
  first cut, cuts per 10 s, sound/speech share, loudness, burned-in captions; with Gemini:
  hook technique, structure with times, caption style, mood, techniques, how to recreate.
  YouTube links go to Gemini as `file_data` (official API; needs a key — to verify with a
  real key). Other platforms' links are refused with "save the video and upload the file".
  Uploaded inspiration videos are deleted right after analysis; only the style is stored.
- **Director presets**: Fast TikTok, Cinematic, Documentary, Tech YouTube, Vlog, Podcast clip.
- Planner follows a template: length, shot pacing, structure from the inspiration, B-roll
  ratio, silence removal and caption hints (stored on plan + timeline `hints`).
- From the original docs: **automatic Shorts** (07/13 roadmap), **silence removal / jump cuts**
  (07/08), **key-word subtitle highlight** (08), **background music with ducking** (08),
  **publishing kit** with YouTube chapters (00/07). Plus **face-following vertical crop**.
- UI: new "Inspiration & Shorts" page; planner "Edit style"; music in Export; publishing kit
  on the timeline.

### Verified
- 93 tests pass. Real runs: a ~50 s spoken video → Shorts picked the two strongest moments
  ("Nobody tells you why your coffee tastes bitter…", "the biggest mistake…") and skipped the
  weak intro/milk parts; render with music + key-word subtitle checked visually; inspiration
  analysis of a rendered TikTok detected vertical, captions on, cut rhythm; browser test of
  the new page with no JavaScript errors; PyInstaller build + extended smoke test passed.
- Found and fixed: ffmpeg scene detection compares brightness only, so cuts between
  different colours of equal brightness were missed → detection now uses full colour.

### Decisions (Claude)
- Skipped for now from the old plan: colour/LUT assistant, multi-camera, speaker ID, voice
  cloning, learning from clicks, keyboard shortcuts (lower value now or heavy for the laptop).
- Background music volume default 25%, ducked under speech; music files stay in the project.

### Second fresh-context review (PRD 05 diff) — 10 findings, all fixed
1. **"Generate plan" button crashed** (UI read the removed Audience field) → fixed; plan +
   timeline flow re-checked in a real browser.
2. Silence removal showed a sentence twice when it spanned a removed pause → each sentence
   belongs to the piece holding most of it (subtitles, SRT, XML, publishing text).
3. Long edits with many cuts could exceed the Windows command-line limit → edits with more
   than 40 main clips render in two passes (clips cut one by one, then joined).
4. AI answers are type-checked (e.g. `"captions": "false"` no longer means true).
5. Upload limits (inspiration 1 GB, music 100 MB) and friendly errors for unreadable videos.
6–7. Music file must be a real audio file; music volume 0 now means silent.
8. A short word right before a long pause is no longer dropped.
9. YouTube links checked by host name.
10. Temp folders cleaned on errors; planner job path honours styles; silence cache
    refreshed when a video is re-analyzed.
- Decision: YouTube (16:9) renders default to subtitles OFF (use the SRT on YouTube);
  vertical platforms default to ON. The checkbox can always change it.
- 98 tests pass.

## 2026-12-01 — M7 (PRD 06): colour grading

Betel (stated): colour grading is integral — Betel chooses, and VisionAI recommends; then test
everything thoroughly (Betel can't test now) and merge.

### Built
`backend/creative/color.py`, `backend/api/routes/color.py`, render/XML/CapCut integration,
planner default grade, inspiration colour profile, UI "Colour grading" panel (Export & Render).

### Verified (here)
- All 10 looks produce valid ffmpeg filters at extreme slider values; contact sheet checked
  visually; warm/cool/black-and-white measured in the right direction.
- `.cube` export: identity LUT reproduces input within rounding (max error 0.0034); warm LUT
  shifts grey warmer. Uploaded LUTs validated; a non-LUT file is rejected.
- End to end via API: plan recommended "Warm" from "cozy coffee" brief → timeline default →
  preview image → LUT upload → saved grade → render (measured warmer/darker) → CapCut pack
  contains the LUT → XML export writes the LUT → LUT download.
- Browser: colour panel loads, Suggest, choose Cinematic, Preview, Save, Render — no errors.
- Found and fixed: (1) clip matching pulled everything to neutral grey (would wash out an
  intended look) → now matches clips to each other; (2) LUT paths with an apostrophe
  (e.g. a Windows user folder "Betel's") broke ffmpeg → proper two-level escaping, tested
  with spaces, apostrophes, colons, brackets, commas, both inline and in filter scripts.
- PyInstaller build + smoke test (now includes LUT upload, grade, preview, LUT export,
  graded render) passed; Windows CI run below.
- 115 tests pass.

### Fresh-context review of colour grading — 9 findings, all fixed
1. Preview could delete the image it had just made (~1 in 6 after 5 previews) → cleanup by date, never the new file.
2. A render could use a newer/older grade than the one it was queued with → grade saved first and carried in the job.
3. **Non-ASCII Windows folders** (e.g. `C:\Users\Bété`): OpenCV can't read/write such paths → all image reads/writes now go through Unicode-safe helpers (`backend/utils/imageio.py`), video opening uses the Windows short path, LUT export/preview no longer use temp image files, and a LUT failure can no longer fail the XML export or CapCut pack. The Windows smoke test now runs from folders named "Bété" / "vidéos à monter".
4. A bad re-upload with the same name no longer deletes the good LUT; renders warn if a LUT is missing.
5–6. The colour panel can't overwrite the saved/recommended grade before it has loaded; XML/CapCut/LUT downloads use the panel's grade; "Suggest a grade" now also considers the chosen style/inspiration.
7. Timeline hint updates are atomic (no lost keys under concurrent saves).
8. Bad values (text, lists, NaN) never crash; LUT numbers are validated.
9. Shot matching is measured once per render and reused by both render passes.
- 119 tests pass.

## 2026-12-01 — Betel's first test on Windows (feedback)

- **Video not listed** (Betel: project "test" on `C:\Users\betel\Videos\New folder` with `my first stream.mp4`):
  creating a project did not start indexing (the user had to click "Index footage", which wasn't
  obvious; dashboard showed 0 jobs), and the Media page never refreshed while indexing ran when it
  was still empty. Fixed: creating or opening a project starts indexing automatically, the app
  goes to Media, which shows live progress ("Finding videos…", "Analyzing 0 of 1…", first-run model
  download note) and refreshes until done; clear messages when a folder has no videos or indexing
  fails. Paths pasted with quotes (Explorer "Copy path") are accepted. Verified in a browser with a
  fresh install and the same folder/file names; 120 tests pass.
- **Multiple videos:** every video in the folder and its subfolders is included automatically.
- **API keys:** there are exactly two key fields (Gemini, Groq), both in Settings; other pages only
  mention keys in help text. Asked Betel for a screenshot if a third key field was seen.

## 2026-12-09 — Direct posting requested (PRD 07 draft)
Betel asked to post the finished versions directly from VisionAI without quality loss. Research
(official TikTok/Meta/Google docs + guides, 9 Dec 2026): YouTube and TikTok restrict unreviewed apps
to private posts (TikTok's "send to drafts" path avoids that); Instagram needs a professional
account linked to a Facebook Page; Facebook allows Pages only. Plan + questions in
docs/prd/07-direct-posting.md; building starts after Betel's answers.

## 2026-12-09 — M8 (PRD 07): direct posting — built
Betel: personal and professional accounts; private/drafts first; a public/private choice per post.
Built per docs/prd/07-direct-posting.md "What was built". Decisions: personal Instagram/Facebook
profiles have no posting API, so assisted posting (caption copied + upload page + file shown);
safe defaults (YouTube Private, TikTok Drafts, Facebook Draft); clear messages when a platform
keeps a post private because the app isn't audited yet. 131 tests pass; packaged smoke test
includes posting status + a polite failure for a not-connected account.
- Fresh-context review of posting: 10 findings, all fixed (details in PRD 07 "What was built").
  Most important: an interrupted upload is never repeated automatically (it could post twice);
  wording corrected — YouTube *locks* uploads from unaudited projects to Private. 137 tests pass.
- Windows CI caught a real race: simultaneous timeline saves could fail with "database is locked"
  (SQLite WAL: a read-then-write transaction can't upgrade after another write). Fixed with
  BEGIN IMMEDIATE for read-modify-write; stress test 160 concurrent saves + 90 writes: 0 errors.

## 2026-12-09 — Documentation pass + market research
Betel asked for documentation work while they find time to test, plus research on the market and
ideas to improve the product.
- New docs: docs/USER_GUIDE.md (every page step by step), docs/TROUBLESHOOTING.md,
  docs/ARCHITECTURE.md (modules, jobs, security, storage, full API list, tests),
  docs/MARKET_RESEARCH.md, docs/README.md (index; root 00–13 marked historical), CHANGELOG.md.
- Fixed outdated docs: AGENTS.md test list and API surface; README status, links, layout,
  limitations; ROADMAP "Needs Betel" (posting test, merge decision) and "Next".
- Market research (public pages, prices approximate): Opus Clip/Vizard/Klap/Submagic (Shorts
  clippers, ~$12–29/month, free tiers watermarked), Eddie AI/Jumper/Cutback (assistant editors;
  Jumper's Resolve link needs Studio), Gling/FireCut/AutoPod/Descript (clean-up), Resolve/Premiere/
  CapCut, YouTube Test & Compare/1of10/vidIQ, Buffer/Metricool. VisionAI's niche: free, local, the
  whole chain incl. B-roll understanding, story scoring, grading and posting, with free Resolve.
- Top ideas (ranked in ROADMAP): preview player + timeline editor; bad-take/filler clean-up;
  animated captions; learning from real YouTube results. Each needs a PRD + approval.
- Found while checking docs against code: no retry button for a failed video analysis (re-index
  only re-analyses changed files) — listed as a small fix in ROADMAP, not changed.

## 2026-12-09 — M9 (PRD 08): closing the gaps — built
Betel: "You can build the parts that you found as that you were behind on." Plan in
docs/prd/08-closing-the-gaps.md; details in its "What was built".
- Word timings + kept fillers in speech-to-text; timeline editor with live player (trim, reorder,
  delete, replace, find-a-shot, undo, save, reset to AI edit, exact preview); Clean up (bad takes,
  fillers, repeats, pauses); 5 animated caption styles with safe zones; scheduled posts (YouTube
  publishAt / VisionAI queue) with cancel; YouTube results (retention, drops matched to what was on
  screen, personal benchmarks in the edit check); Retry for failed analysis; unsigned Mac test build.
- Verified: 156 tests; real faster-whisper end-to-end clean-up; Playwright runs of the editor and
  the Post page (no console errors except the expected "YouTube not connected").
- Fixes found while testing: subtitles of a sentence split by a removed pause; marker names after
  editing; retry with force on an already-pending job; two takes inside one Whisper segment;
  "dirty" state after undoing everything; wall-of-text captions; cancel of a running upload.
- Decisions: results only for YouTube (TikTok/Instagram analytics need audited apps); scheduled
  YouTube Public uses YouTube's own timer so the PC can be off; Mac build doesn't bundle ffmpeg
  (Homebrew) and isn't signed (signing costs money).
- Needs Betel: reconnect YouTube (+ enable YouTube Analytics API) for results; try the editor and
  Clean up on real footage; one scheduled post; optional Mac test; merge decision.
- Fresh-context review of PRD 08: 9 findings, all fixed (list in PRD 08 "What was built");
  5 regression tests → 161 tests pass; editor browser test re-run, no errors.
