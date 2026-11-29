# VisionAI Roadmap

Goal (Betel): a great video analyzer that understands all footage (including B-roll with no
speech), edits, and gives feedback that helps videos perform on YouTube — using **free AI
APIs** instead of heavy local models, and plugged into DaVinci Resolve where possible.

Each milestone gets a short PRD in `docs/prd/`, is approved before building, ships as one PR,
and is tested by Betel before merge.

| # | Milestone | Status |
|---|---|---|
| M0 | First run, bug fixes, README, start scripts | **Done — awaiting Betel's test** |
| M1 | Understand footage without speech (B-roll): free vision AI + visual search | PRD draft: [prd/01-visual-understanding.md](prd/01-visual-understanding.md) |
| M2 | Free cloud speech-to-text (Groq Whisper) + real semantic search | Planned |
| M3 | DaVinci Resolve: verified XML import, markers; in-Resolve script if Studio | Planned |
| M4 | "Hit" feedback: pacing/hook/retention checks, titles, YouTube data | Planned |
| M5 | Windows installer (`.exe`) built automatically on GitHub | Planned |

## M0 — done (29 Nov 2026)
- Fixed: target length like `15s`, `90 seconds`, `1:30` was ignored (always ~5 min).
- Fixed: "no footage found" notes could leak between plans (shared list).
- Fixed: timeline was always 30 fps; now uses the footage's own frame rate.
- XML export: separate V1/V2 tracks, correct 29.97/23.976 flags, each file described once.
- Added README, `start-windows.bat`, `start.sh`. 55 tests pass.

## M2 — free cloud speech + semantic search (outline)
- Speech provider `groq` (Whisper large-v3, free tier; files ≤ 25 MB on free tier, so audio is
  compressed/split into chunks). Local Whisper stays as offline fallback.
- Replace word-hashing embeddings with real semantic embeddings (free API or a small local
  model) so "car" finds "vehicle".

## M3 — DaVinci Resolve (outline)
- Betel imports an exported XML into Resolve and reports what happens (cannot be done in the cloud).
- Add timeline markers (section names, "unresolved" notes) and subtitles.
- **Conflict:** Resolve's scripting / plugin system (Workflow Integrations) is **Studio-only**
  (paid, ~$295), and reports say the free edition removed scripting entirely in v21.1.
  With free Resolve, the integration stays file-based (XML/SRT import). With Studio, a script
  inside Resolve (Workspace → Scripts) could build the timeline and markers directly.

## M4 — "hit" feedback (outline)
- Check the edit against what keeps viewers watching: hook in first seconds, cut rhythm,
  silence/dead air, length per platform. Report with timestamps.
- Free LLM (Gemini/Groq) suggests titles, hooks, thumbnail ideas, chapters.
- YouTube Data API (free daily quota) for metadata of top videos in your niche (titles,
  lengths, views) — metadata only; downloading other creators' videos is against YouTube's terms.
- After publishing: YouTube Analytics API (your own channel, sign-in) for retention curves →
  "viewers left at 0:42, here is what happened at that moment".
- Honest limit: no tool can guarantee a #1 hit; this gives evidence-based suggestions.

## M5 — installer (outline)
- GitHub Actions builds a Windows `.exe` (PyInstaller, ffmpeg bundled) on each release.
- Without a paid code-signing certificate, Windows SmartScreen will show a warning on first run.
