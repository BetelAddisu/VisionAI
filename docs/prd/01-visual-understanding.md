# PRD 01 — Understand footage without speech (B-roll)

Status: **draft, awaiting Betel's approval**

## Problem
Search and the planner only use transcripts. Footage with no speech is never found, so plans
and timelines come out empty for B-roll-heavy projects (verified 29 Nov 2026, PROGRESS.md).

## Goal
Every scene gets a visual description and tags, and search/planner use them, so a query like
"sunset over the city" or "hands typing on laptop" finds matching B-roll.

## Approach
1. **Vision provider "gemini"** (Google Gemini API, free tier, key from aistudio.google.com).
   - Send **one or a few keyframes per detected scene** (not whole videos) to stay inside
     free-tier limits and keep uploads small. Ask for: short description, objects/people,
     setting, shot type (wide/close-up), motion, mood, and B-roll suitability, as JSON.
   - Results cached in the database by file hash → a video is never sent twice.
   - Rate-limit aware: waits and retries when the free quota is hit; analysis resumes later.
2. **Local fallback "clip"** (optional, free, offline): a small open-source image model
   (CLIP ViT-B/32) on the CPU for visual search without internet. Slower on the target laptop;
   off by default.
3. **Store** scene descriptions in a new table + the full-text index + embeddings.
4. **Search** merges transcript hits and scene hits; results say why they matched.
5. **Planner** fills B-roll slots from visual results and places them on track V2.
6. **UI**: API key field in Settings (stored only on Betel's computer, in a local file that is
   never committed), scene descriptions shown in the video view.

## Out of scope (later milestones)
Cloud speech, semantic embeddings (M2), Resolve markers (M3), YouTube feedback (M4).

## Privacy note (decision needed)
With "gemini", keyframes leave the computer and go to Google. Google's free tier terms may
allow using submitted content to improve their products (to verify in the current terms).
Local "clip" keeps everything on the computer.

## Acceptance checks
- Automated tests with a stub vision provider (no internet needed): scenes get descriptions,
  search finds a no-speech clip by its description, planner fills a B-roll slot.
- Betel runs it with a real Gemini key on real B-roll and confirms the search results make sense.
- All existing tests still pass.
