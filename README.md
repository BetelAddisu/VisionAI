# VisionAI

An AI assistant for video editing. Point it at a folder of footage; it analyzes every clip,
lets you search your footage, plans an edit from a short brief, and exports a timeline that
you open in **DaVinci Resolve** to finish the edit.

> **Status (29 Nov 2026): early / working prototype.** The whole workflow runs end to end,
> but clip search currently only works on **spoken words** (transcripts). Footage without
> speech (B-roll, music, nature shots) is not found yet — that is the next milestone.
> See [docs/ROADMAP.md](docs/ROADMAP.md) and [PROGRESS.md](PROGRESS.md).

---

## What it is (and is not)

- A **standalone program** that runs on your own computer. You use it in your web browser
  at `http://localhost:12000`, but nothing is uploaded anywhere — the "website" is served by
  your own machine.
- **Not** a Resolve plugin (yet). It talks to Resolve by **exporting files** that Resolve
  imports: a timeline (`.xml`) and subtitles (`.srt`). This works in the free version of Resolve.
- No `.exe` installer yet — you start it with a start script (below). A real installer is planned.

## Install and run

You need two free programs first:

| Program | Windows | macOS | Linux |
|---|---|---|---|
| Python 3.11 or newer | [python.org/downloads](https://www.python.org/downloads/) — tick **"Add python.exe to PATH"** | [python.org/downloads](https://www.python.org/downloads/) | `sudo apt install python3 python3-venv` |
| ffmpeg (reads video) | in PowerShell: `winget install Gyan.FFmpeg` | `brew install ffmpeg` | `sudo apt install ffmpeg` |

Then get the code: on the GitHub page click **Code → Download ZIP**, and unzip it
(or `git clone` it if you use git).

**Start it:**
- **Windows:** double-click `start-windows.bat`.
- **macOS / Linux:** in a terminal in the folder, run `./start.sh`.

The first start sets everything up (a few minutes, needs internet). After that it starts in
seconds and opens `http://localhost:12000` in your browser. Close the window (or press
Ctrl+C) to stop it.

The first time a video is analyzed with speech recognition on, the speech model
(Whisper "small", about 0.5 GB) is downloaded once.

## How to use it

1. **New project** → give it a name and the path of a folder with your videos.
2. **Index** → VisionAI finds the videos, reads their details and makes thumbnails.
3. **Analyze** (runs in the background, one video at a time):
   scene detection → silence/loudness → speech-to-text → frame sampling → quality scores →
   search index.
4. **Search** your footage by text (e.g. "explaining the budget").
5. **Plan** → write a brief, platform (YouTube, TikTok…) and length (e.g. `15s`, `8 minutes`,
   `1:30`). VisionAI builds a story structure (hook, setup, problem, development,
   resolution, conclusion, call to action) and fills each part with real clips from your
   library. It never invents footage: parts with no matching clip are listed as "unresolved".
6. **Timeline** → build it from the plan, then **Export**.
7. In DaVinci Resolve: **File → Import → Timeline…** and choose the exported `.xml`.
   Import the `.srt` for subtitles. Exports are in
   `data/projects/<project-id>/exports/`.

## Configuration

Settings live in [`config/default.yaml`](config/default.yaml). To use your own settings,
copy it, edit it, and set the environment variable `VISIONAI_CONFIG` to its path.

| Feature | Setting | Options today |
|---|---|---|
| Speech-to-text | `models.speech.provider` | `local` (Whisper on your computer), `none` |
| Image understanding | `models.vision.provider` | `none` only (not built yet) |
| Search embeddings | `models.embeddings.provider` | `local` (simple word hashing), `none` |
| AI text (planner refinement) | `models.llm.provider` | `none`, `openai-compatible` (any OpenAI-style API) |

Free cloud AI providers (Gemini, Groq) are planned — see the roadmap.

## Project layout

```
backend/            Python server (FastAPI)
  indexing/         find videos, metadata, hashes, thumbnails
  pipeline/stages/  analysis steps (scenes, audio, transcription, frames, quality, embeddings)
  ai/               swappable AI providers (speech, vision, embeddings, LLM)
  search/           keyword + "semantic" search and ranking
  planner/          turns a brief into an edit plan using real clips
  timeline/         turns a plan into a timeline
  export/           DaVinci XML, SRT, proxies
  jobs/             background job queue
  api/              web API (all routes under /api)
frontend/static/    browser interface (plain HTML/CSS/JS, no build step)
config/             default settings
tests/              automated tests
docs/               roadmap and plans (PRDs)
00-…13-*.md         original design documents
```

## For developers

```bash
pip install -e ".[dev]"
python -m pytest tests/ -q          # 55 tests
python -m uvicorn backend.main:app --host 127.0.0.1 --port 12000
```

Data is stored per project in a SQLite database under `data/` (never committed).
Rules for AI coding sessions: [CLAUDE.md](CLAUDE.md). History: [PROGRESS.md](PROGRESS.md).

## Known limitations

- Search finds only spoken words; no image understanding yet.
- "Semantic" search is word matching for now ("car" does not find "vehicle").
- The DaVinci XML has been checked by tests but **not yet imported into a real copy of Resolve**.
- Windows start script is untested on a real Windows PC.
