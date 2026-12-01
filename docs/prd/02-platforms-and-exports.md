# PRD 02 — Platforms and exports

Status: **built (1 Dec 2026)** under Betel's creative-freedom approval.

## Problem
Betel wants edits for YouTube, Instagram Reels and TikTok, editable afterwards, ideally in
DaVinci Resolve and CapCut. The app only exported a basic XML with no sound.

## Decisions
- One platform table (`backend/planner/platform_rules.py`): YouTube, YouTube Shorts,
  Instagram Reels, TikTok — frame size, sweet-spot length, max length, hook seconds,
  shot-change pace, title length, hashtags. Max lengths marked "verify" in code.
- **MP4 render** (`backend/export/render.py`) with ffmpeg only: main clips + their sound,
  B-roll overlays, subtitles drawn as images (no font/escaping problems on Windows),
  1080x1920 or 1920x1080. Long filter graphs go through a file (Windows command-line limit).
- **DaVinci XML**: V1 + V2 + A1 audio, section markers, platform frame size, Windows-safe file
  names, never overwrites (auto version numbers).
- **CapCut**: CapCut officially does not import other editors' project files (CapCut help,
  Jan 2026), so: numbered trimmed clips + `BROLL_at_<time>` files + SRT + how-to; or the MP4.
- Background jobs `render` and `capcut`; worker now serves all projects and starts with the app.

## Acceptance (met)
Tests render real MP4s (TikTok 1080x1920, YouTube 1920x1080, with audio, correct length),
check XML structure, CapCut pack contents, API jobs and download path safety.
Still to verify by Betel: Resolve import.
