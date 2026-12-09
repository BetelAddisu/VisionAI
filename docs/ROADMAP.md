# VisionAI Roadmap

Goal (Betel): a great video analyzer that understands all footage (including B-roll with no
speech), edits from a story, measures virality, makes thumbnails, and exports for YouTube,
YouTube Shorts, Instagram Reels and TikTok — plus DaVinci Resolve and CapCut — using **free AI**
(free APIs or offline models), packaged as a Windows `.exe`.

Each milestone has a PRD in `docs/prd/`. Betel approved PRD 01 and the overall direction on
1 Dec 2026 and gave creative freedom for the rest ("let me know your decisions").

| # | Milestone | PRD | Status |
|---|---|---|---|
| M0 | First run, bug fixes, README, start scripts | — | Done (29 Nov) |
| M1 | Understand footage without speech (B-roll) | [01](prd/01-visual-understanding.md) | Done (1 Dec) |
| M2 | Free cloud speech (Groq) + meaning-based search | [01](prd/01-visual-understanding.md) §M2 | Done (1 Dec) |
| M3 | Platforms + exports: MP4 render, Resolve XML (audio/markers), CapCut pack | [02](prd/02-platforms-and-exports.md) | Done (1 Dec) |
| M4 | Story/edit virality estimate + thumbnails from inspiration | [03](prd/03-virality-and-thumbnails.md) | Done (1 Dec) |
| M5 | Windows `.exe` built and tested on GitHub | [04](prd/04-windows-app.md) | Done — see PROGRESS for the latest build |
| M8 | Post directly to YouTube, Shorts, TikTok, Instagram Reels, Facebook | [07](prd/07-direct-posting.md) | Done (9 Dec) — waiting for Betel's real-account test |
| M7 | Colour grading: looks, adjustments, user LUTs, clip matching, recommendation, preview, LUT export | [06](prd/06-color-grading.md) | Done (1 Dec) |
| M6 | Video inspiration + director presets, auto Shorts, silence removal, face-following crop, key-word captions, music ducking, publishing kit | [05](prd/05-inspiration-and-creative-tools.md) | Done (1 Dec) |

## Needs Betel (cannot be done from a cloud session)
1. Run the Windows app on your PC with real footage; report anything odd.
2. DaVinci Resolve (free): *File → Import → Timeline* with an exported XML — does it link the
   media, sound and markers?
3. Paste free Gemini + Groq keys in Settings and press *Test*.
4. Try a real TikTok/Reels render and a CapCut pack.

## Next (proposed, not started)
- **Beat sync**: cut on the beat of the chosen music track.
- **Animated word-by-word captions** and on-screen hook text.
- Per-clip manual grades and masks/qualifiers; multi-camera sync, speaker identification.
- **Learning from results**: after publishing, read your own YouTube retention data
  (YouTube Analytics API, free, sign-in) and show "viewers left at 0:42 — here is what was on
  screen". Optional: calibrate the virality score with a public YouTube trending dataset
  (< 500 MB) — Betel offered to provide one.
- **Resolve Studio script** (only if Betel gets Studio): build the timeline inside Resolve.
- Code signing for the `.exe` (costs money — after the grant).
