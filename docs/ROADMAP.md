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
| M9 | Closing the gaps: timeline editor + player, clean-up, animated captions, results, scheduling, retry, Mac test build | [08](prd/08-closing-the-gaps.md) | Done (9 Dec) — waiting for Betel's test |
| M6 | Video inspiration + director presets, auto Shorts, silence removal, face-following crop, key-word captions, music ducking, publishing kit | [05](prd/05-inspiration-and-creative-tools.md) | Done (1 Dec) |

## Needs Betel (cannot be done from a cloud session)
1. Run the Windows app on your PC with real footage; report anything odd.
2. DaVinci Resolve (free): *File → Import → Timeline* with an exported XML — does it link the
   media, sound and markers?
3. Paste free Gemini + Groq keys in Settings and press *Test*.
4. Try a real TikTok/Reels render and a CapCut pack.
5. Posting: create the free developer apps ([POSTING_SETUP.md](POSTING_SETUP.md)), connect, post
   one video as Private/Draft to each platform.
6. Try the timeline editor, **Clean up** and caption styles on a real talking video.
7. For results: enable the YouTube Analytics API and reconnect YouTube; press **Results** on a
   posted video after a day or two. Try one scheduled post.
8. Optional: try the Mac test build on a Mac.
9. Say whether to merge the branch (auto-index fix + posting + docs + PRD 08) into `main`.

## Next (proposed)

Ranked after the market research of 9 Dec 2026 — reasons, competitors and sources in
[MARKET_RESEARCH.md](MARKET_RESEARCH.md). Each needs a PRD and Betel's approval first.
Items marked **Done** were built in [PRD 08](prd/08-closing-the-gaps.md) (9 Dec).

1. **Done** — **Preview player + simple timeline editor** in the browser (watch the edit, reorder, trim,
   swap a B-roll clip). Biggest gap vs. every competitor.
2. **Done** — **Clean-up button for talking videos**: bad takes (repeated sentences → keep the last),
   filler words ("um", "uh"), long pauses — speech-to-text now keeps word timings and fillers.
3. **Done** — **Animated word-by-word captions** with a few templates and platform safe zones.
   (Still open: on-screen hook text.)
4. **Done (YouTube)** — **Learning from results**: after publishing, read your own YouTube retention data
   (YouTube Analytics API, free, sign-in) and show "viewers left at 0:42 — here is what was on
   screen"; feed it back into the virality score. Optional: calibrate with a public YouTube
   trending dataset (< 500 MB) — Betel offered to provide one (still open).
5. **Shorts clip gallery**: each suggested Short as a playable card with score, approve/reject.
6. **Done** — **Scheduling**: post at a chosen time (YouTube Public uses YouTube's own timer;
   others need the app running). (Still open: a calendar view.)
7. **Beat sync**: cut on the beat of the chosen music track.
8. **Free-AI fallback chain** (other free providers with your own keys before going offline).
9. **Thumbnail/title A/B pack** ready for YouTube Test & Compare.
10. **Idea research**: outlier videos from channels you like → story ideas to score.
11. Per-clip manual grades and masks/qualifiers; multi-camera sync, speaker identification.
12. Smart vertical reframe that follows objects (not only faces); free stock B-roll suggestions
    for missing shots. (Mac test build: **Done**, unsigned.)
13. **Resolve Studio script** (only if Betel gets Studio): build the timeline inside Resolve.
14. **Done** — Retry button for a failed video analysis.
15. Code signing for the `.exe` (costs money — after the grant).
