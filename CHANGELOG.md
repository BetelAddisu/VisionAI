# Changelog

What changed, in plain words. Full detail: [PROGRESS.md](PROGRESS.md).
"Branch" = on `claude/affectionate-johnson-kyptbn`, not merged into `main` yet.

## Unreleased (branch, waiting for Betel's test)
- **Timeline editor** in the browser: player with B-roll and live captions, trim / reorder /
  delete / replace clips and B-roll, find-a-shot, undo, save, **Reset to AI edit**, **Exact
  preview** (quick half-size render).
- **Clean up** talking videos: bad takes (keeps the last), "um/uh", repeated words, long pauses —
  a tick-list you approve. Speech-to-text now keeps each word's time and the filler words.
- **Animated captions**: Classic, Bold, Karaoke, Pop, Minimal, inside each platform's safe zone.
- **Scheduled posts** (YouTube Public uses YouTube's own timer) with cancel; cancel no longer
  touches a post that is already uploading.
- **Results**: YouTube views, watch time and retention chart; the biggest drops show what was on
  screen; your averages feed the virality check of new edits. Needs the YouTube Analytics API
  and reconnecting YouTube once.
- **Retry** button for a failed video analysis, and *Analyze again from scratch*.
- **Mac test build** (unsigned, needs `brew install ffmpeg`).
- **Docs:** user guide, architecture, troubleshooting, market research and ideas, this changelog,
  docs index.
- **Direct posting** to YouTube (long + Shorts), TikTok (drafts or direct), Instagram Reels and
  Facebook Pages with your own free developer apps; Public/Unlisted/Private/Draft per post;
  assisted posting for personal accounts; uploads stream the same file (no re-compression).
- Posting safety: an interrupted post is never repeated automatically; create/publish calls
  are never resent; YouTube uploads resume; cross-site requests to the local app are refused.
- Fixed "database is locked" when two timeline saves happen at the same moment (found by the
  Windows test run).
- **Test feedback (1 Dec):** a new or never-indexed project now finds its videos by itself;
  live progress on *Media*; quoted Windows paths (`"C:\…"`) accepted.

## 1 Dec 2026 — merged into `main` (PR #1)
- Colour grading: 10 looks with strength, manual sliders, your own `.cube` LUTs, clip matching,
  recommendation, before/after preview, LUT export for Resolve/CapCut.
- Video inspiration (file or YouTube link) and director presets; automatic Shorts; pause removal;
  face-following vertical crop; key-word captions; music under speech; publishing kit.
- Windows app (`VisionAI.exe`) built and tested on GitHub Actions.
- Story and edit virality estimate; thumbnails from an inspiration image.
- Platforms: YouTube, Shorts, Reels, TikTok; MP4 render; Resolve XML with audio, markers and
  frame size; CapCut pack.
- Understanding footage without speech (B-roll) — Gemini or offline CLIP; Groq speech;
  meaning-based search.
- Three rounds of code review fixes (general, creative tools, colour).

## 29 Nov 2026
- First run and status review; fixed target length, planner leak, timeline fps and XML export;
  README, start scripts, roadmap.

## 8 Aug 2026
- Original design documents and first implementation (indexing, analysis, search, planner,
  timeline, export, UI).
