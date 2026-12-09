# VisionAI

An AI assistant for making videos. Point it at a folder of footage and it:

- **understands every clip** — what is said (speech-to-text) *and* what is on screen
  (B-roll without any speech), so you can search your footage by meaning;
- **scores your idea** before you film or edit — hook, curiosity, emotion, clarity, payoff
  and length for the platform — and suggests better hooks, titles and hashtags;
- **plans and builds the edit** from a short brief or from your story, beat by beat, using
  only real clips (talking clips on the main track, B-roll cut-aways on top);
- **exports** a finished MP4 for **TikTok, Instagram Reels, YouTube Shorts or YouTube**,
  a **DaVinci Resolve** timeline, a **CapCut** clip pack and subtitles;
- **makes thumbnails** from your best frames, in the style of an inspiration thumbnail;
- **colour grades** your edit — pick a look (Cinematic, Warm, Film, Moody, Vibrant…), adjust
  exposure/contrast/saturation/warmth, use your own `.cube` LUTs, match clips to each other —
  or let it recommend a grade from your footage, story, style and inspiration; preview
  before/after; export the grade as a LUT for DaVinci Resolve or CapCut;
- **posts for you** to YouTube (long + Shorts), TikTok, Instagram Reels and Facebook Pages with your
  own free developer apps — choose Public/Unlisted/Private/Drafts per post; personal accounts get
  assisted posting (caption copied, upload page opened, file shown) — same file, no extra compression;
- **learns a style from an inspiration video** (a saved TikTok/Reel/Telegram/YouTube video, or
  a YouTube link) — cut rhythm, hook speed, length, captions, structure — and edits like it;
  or use a director preset (Fast TikTok, Cinematic, Documentary, Tech YouTube, Vlog, Podcast clip);
- **cuts Shorts automatically** from long talking videos (the strongest moments), removes
  pauses, follows faces when making vertical videos, highlights key words in captions, adds
  your own background music (quieter under speech) and writes titles, descriptions,
  hashtags and YouTube chapters;
- **lets you watch and fix the edit in the browser** — a player with live captions, trim, reorder,
  delete or swap clips and B-roll, undo, reset to the AI's version, and an exact quick preview;
- **cleans up talking videos** — bad takes (keeps the last), "um/uh", repeated words and long
  pauses, as a tick-list you approve;
- **animated captions** — Classic, Bold, Karaoke (spoken word lights up), Pop, Minimal — inside each
  platform's safe zone;
- **schedules posts** and **learns from your results** — YouTube retention chart with what was on
  screen when viewers left, fed back into the virality check of your next edits.

It runs on your own computer. AI works offline out of the box; free cloud AI (Google Gemini,
Groq) can be switched on with a key for smarter results.

> **Status (9 Dec 2026):** all features above are built and tested automatically (156 tests,
> plus end-to-end tests of the packaged app on Windows and macOS). Still to be checked by a
> person: importing the XML into DaVinci Resolve, real footage on the target laptop, the editor
> with real footage, and posting/results with real accounts. Posting, the editor, clean-up,
> captions, scheduling and results are on the development branch, not yet merged into `main`.
>
> **Docs:** [User guide](docs/USER_GUIDE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) ·
> [Posting setup](docs/POSTING_SETUP.md) · [Changelog](CHANGELOG.md) ·
> [Roadmap](docs/ROADMAP.md) · [How we compare + ideas](docs/MARKET_RESEARCH.md) ·
> [Architecture](docs/ARCHITECTURE.md) · [all docs](docs/README.md)

---

## Install on Windows (no Python needed)

1. Open the repository's **Actions** tab on GitHub → **Windows app** → the newest green run →
   download **VisionAI-windows** under *Artifacts* (you must be signed in to GitHub).
   *(When a version is tagged, it is also attached to a GitHub Release.)*
2. Unzip it (right-click → *Extract All*).
3. Open the `VisionAI` folder and double-click **VisionAI.exe**.
   Windows may warn "Windows protected your PC" because the app is not signed yet →
   **More info → Run anyway**.
4. A black window opens and your browser shows VisionAI. Keep the black window open while
   you work; close it to stop.

The first analysis downloads free offline AI models once (~640 MB: speech ~460 MB,
image ~155 MB, text ~23 MB). Projects, exports and models live in
`%LOCALAPPDATA%\VisionAI` (paste that into the Explorer address bar).

## Mac (test build)

GitHub → **Actions** → **Mac app** → newest green run → download **VisionAI-mac**. Install ffmpeg
once with `brew install ffmpeg`, unzip, then right-click **VisionAI** → *Open* → *Open* (the app
is not signed). Details in `START_HERE.txt` inside the zip. Data lives in
`~/Library/Application Support/VisionAI`.

### Run from source instead (Windows, macOS, Linux)

Needs Python 3.11+ and ffmpeg (`winget install Gyan.FFmpeg` on Windows,
`brew install ffmpeg` on macOS, `sudo apt install ffmpeg` on Linux).
Download the code (**Code → Download ZIP**), unzip, then double-click
`start-windows.bat` (Windows) or run `./start.sh` (macOS/Linux).

## How to use it

| Step | Page | What happens |
|---|---|---|
| 1 | **Projects** | New project → the folder with your videos. |
| 2 | **Media** | *Index* finds the videos; analysis runs in the background: scenes → audio → speech-to-text → frames → quality → **visual descriptions** → search index. Open a video to see its transcript and "What VisionAI sees". |
| 2b | **Inspiration & Shorts** | Upload a video you like (or paste a YouTube link) → **Learn this style**. The video is deleted after analysis; only the style is kept. **Use in planner** applies it. **Make shorts** cuts your long videos into TikTok/Reels/Shorts edits. |
| 3 | **Story & Virality** | Paste your story/script, pick the platform, **Score my story**. Every weak point comes with a concrete fix. **Plan an edit from this story →** carries it to the planner. |
| 4 | **Search** | e.g. "where I talk about pricing" or "sunset over the city". Results say whether they match what is *spoken* or what is *on screen*. |
| 5 | **AI Planner** | Brief + optional story + platform + length (`30s`, `1:30`, `8 minutes`; blank = platform default) + **Edit style** (your inspirations or presets). With a story, the edit follows it beat by beat. Missing footage is listed, never invented. |
| 6 | **Timeline** | Build the timeline and **edit it**: player with live captions, trim / reorder / delete / replace clips and B-roll, find-a-shot, undo, **Reset to AI edit**, **Clean up** (bad takes, fillers, pauses), **Exact preview**. **Check virality of this edit** (hook speed, pacing, length, captions, variety), **Publishing kit** (titles, description, hashtags, YouTube chapters, pinned comment). |
| 7 | **Export & Render** | **Render MP4** for any platform (1080×1920 vertical or 1920×1080, captions in 5 styles, optional background music), **DaVinci XML**, **CapCut pack**, **Subtitles (.srt)**; download files from "Your files". |
| 7b | **Colour grading** (in Export & Render) | Open *Colour grading* on a timeline: **Suggest a grade**, change look/strength/sliders, add your LUT, **Preview before / after**, **Save grade**, **Download LUT for Resolve / CapCut**. Renders, the XML export and the CapCut pack all use the saved grade. |
| 8 | **Thumbnails** | Title (+ optional inspiration image) → 1-6 thumbnails from your best frames (faces, sharp, well lit), copying the inspiration's layout and colours. |
| 9 | **Post** | Tick platforms; each row picks the matching render, the account and who can see it; title/caption come from the publishing kit. **Post now or schedule.** Connected accounts upload in the background; personal accounts open the upload page for you. **Results** shows YouTube views and the retention chart. Setup: [docs/POSTING_SETUP.md](docs/POSTING_SETUP.md). |
| — | **Settings** | Paste free API keys; connect posting accounts; see which AI engine each feature uses right now. |

**DaVinci Resolve (free or Studio):** *File → Import → Timeline…* → choose the `.xml`.
The timeline has V1 (main), V2 (B-roll), A1 (sound of the main clips), section markers, and
the platform's frame size. Import the `.srt` for subtitles.

**CapCut:** CapCut can't import project files from other editors, so use either the
rendered MP4 (simplest) or the **CapCut pack**: numbered, trimmed clips + `BROLL_at_…`
cut-aways + `subtitles.srt` + `HOW_TO_USE_IN_CAPCUT.txt`.

## AI engines (all free)

| Feature | Offline (default, nothing leaves your PC) | With a free key |
|---|---|---|
| Speech-to-text | Whisper "small" (faster-whisper) | **Groq** Whisper large-v3 (faster, more accurate; falls back to offline) |
| What's on screen | CLIP tags (setting, subject, shot, mood) | **Gemini** descriptions (much richer; falls back to offline) |
| Visual search | CLIP image/text matching | — |
| Meaning-based text search | MiniLM sentence model | — |
| Story review, hooks, titles, hashtags | Rule-based checks | **Gemini** (or Groq) AI review |
| Thumbnail style & frame choice | Colour/face analysis | **Gemini** reads the inspiration, picks frames |

Get keys: Gemini → <https://aistudio.google.com/apikey> · Groq → <https://console.groq.com/keys>.
Paste them in **Settings** (stored only in `data/secrets.json` on your computer, never shown
again) — never in a chat. Free tiers have limits; VisionAI waits and retries, caches every
answer so nothing is sent twice, and falls back to offline models when a limit is reached.
With Gemini/Groq, frames/audio you analyze are sent to Google/Groq.

## Configuration

Defaults: [`config/default.yaml`](config/default.yaml). Override with your own YAML via the
`VISIONAI_CONFIG` environment variable (the Windows app also reads
`%LOCALAPPDATA%\VisionAI\config.yaml`). Main switches under `models:` — `speech`, `vision`,
`visual_search`, `embeddings`, `llm` — each `auto` by default (cloud when a key is set,
otherwise offline).

## Project layout

```
backend/
  indexing/          find videos, metadata, hashes, thumbnails
  pipeline/stages/   scenes, audio, transcription, frames, quality, visual, embeddings
  ai/                providers: speech (Whisper/Groq), vision (Gemini/CLIP), embeddings
                     (MiniLM), LLM (Gemini/Groq/OpenAI-compatible), clip_model, http
  search/            spoken + on-screen search, ranking
  planner/           brief/story -> edit plan; platform_rules (YouTube/Shorts/Reels/TikTok)
  timeline/          plan -> timeline (V1/V2, markers, subtitles), editing, word timings
  export/            DaVinci XML, SRT, MP4 render, animated captions, CapCut pack, fonts
  creative/          virality estimate, thumbnails, style learning, shorts, publishing kit, colour,
                     clean-up (bad takes, fillers, pauses)
  publish/           posting: OAuth, YouTube, TikTok, Instagram/Facebook, assisted posting,
                     results (YouTube Analytics)
  jobs/ jobs_handlers/ background jobs (index, analyze, plan, render, capcut, publish)
  api/               web API (all routes under /api)
  launcher.py        what VisionAI.exe runs
frontend/static/     browser UI (plain HTML/CSS/JS, no build step)
packaging/           PyInstaller recipe, end-to-end smoke test, START_HERE(_MAC).txt
.github/workflows/   Windows and Mac builds + tests
docs/                user guide, architecture, troubleshooting, posting setup, roadmap,
                     market research, PRDs (index: docs/README.md)
00-…13-*.md          original design documents (August 2026, historical)
```

## For developers

```bash
pip install -e ".[dev]"
python -m pytest tests/ -q
python -m uvicorn backend.main:app --host 127.0.0.1 --port 12000
```

Build the desktop app: `pip install pyinstaller && pyinstaller packaging/visionai.spec`,
put ffmpeg/ffprobe in `dist/VisionAI/ffmpeg/`, then
`python packaging/smoke_test.py dist/VisionAI/VisionAI(.exe)`.
Rules for AI coding sessions: [CLAUDE.md](CLAUDE.md).

## Known limitations

- The DaVinci XML has not yet been imported into a real copy of Resolve (needs a person).
- Posting has been tested against simulated platforms only; real-account sign-in is still to be
  tested. More fixes: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).
- The editor's player plays the original files; formats browsers can't play (e.g. HEVC, ProRes)
  need **Exact preview**. Editing is clip-level (trim, order, B-roll), not frame-by-frame.
- Scheduled posts (except YouTube Public) need VisionAI running at that time.
- Results come from YouTube only (TikTok/Instagram analytics need audited apps).
- A true Resolve *plugin* needs paid Resolve Studio; the free version imports the XML.
- Vertical renders follow the biggest face; shots without a detectable face are centre-cropped.
- TikTok/Instagram/Telegram links can't be read directly (their terms forbid outside
  downloaders) — save the video and upload the file. YouTube links need a Gemini key.
- Offline visual tags are basic; Gemini descriptions are much better.
- The virality score is an estimate from known retention patterns, not a prediction.
- The Windows and Mac apps are not code-signed (warning on first run). The Mac test build needs
  `brew install ffmpeg` and has not been tried by a person yet.
