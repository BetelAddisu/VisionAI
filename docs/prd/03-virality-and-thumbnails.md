# PRD 03 — Virality estimate and thumbnails

Status: **built (1 Dec 2026)** under Betel's creative-freedom approval.

## Virality
- **Story** (before filming): rule checks for hook (first line), curiosity, emotion, clarity,
  specific details, payoff/CTA, length for the platform — each with a finding and a fix.
  With a Gemini/Groq key, an AI review scores the same rubric (+ originality, shareability)
  and adds better hooks, titles/captions, hashtags, thumbnail text, B-roll ideas.
  Final = rules, or 50/50 rules + AI. Labelled as an estimate.
- **Edit** (after building a timeline): measured hook speed, pacing vs platform, length,
  caption coverage, visual variety, ending.
- No dataset needed now. Optional later: calibrate with a public trending dataset (< 500 MB).

## Thumbnails
- Inspiration image -> offline style (palette, accent colour, brightness/saturation,
  face side -> layout) + optional Gemini style description.
- Frames scored for sharpness, light, colour and faces (OpenCV); optional Gemini pick.
- Pillow composition: face-aware crop, colour boost, darkened text side, 2-4 big outlined
  words with one accent word; 1280x720 or 1080x1920. Only real frames are used.
