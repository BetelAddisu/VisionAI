# PRD 06 — Colour grading

Status: **requested and approved by Betel (1 Dec 2026): "colour grading is very integral… through
my recommendation, and it can also recommend me the colour grade"** — built.

## What Betel controls
- **Looks:** Natural, Warm, Cool, Cinematic (teal & orange), Film, Moody, Vibrant,
  Black & white, Vintage (or none) — each with a **strength** slider.
- **Adjustments:** exposure, contrast, saturation, warmth (blue ↔ orange).
- **Own LUTs:** upload any `.cube` 3D LUT (validated, max 20 MB); applied after the look.
- **Match clips:** evens out brightness, colour cast and saturation between clips — matched to
  the edit's *typical* look (not to neutral grey), so an intended warm/blue look is kept.

## What VisionAI recommends
Rules (offline, explained in plain words): footage brightness/contrast/saturation/colour cast,
the story/brief mood words, the chosen director preset, the **colours of the inspiration
video** (measured and mapped to the closest look), and the platform. With a Gemini key an
"AI colourist" looks at frames and refines it. The planner applies the recommendation as the
default grade; Betel can change it before rendering.

## Where the grade goes
- **Render MP4:** applied per clip (including B-roll; long edits too).
- **DaVinci Resolve:** a `.cube` LUT of the grade is written next to the exported XML
  (apply it to the timeline/clips in the Color page).
- **CapCut:** the CapCut pack includes the `.cube` (Adjust → LUT) and a note in the how-to.
- **Download LUT** button for any grade.
- **Before/after preview** rendered by the same ffmpeg filters as the final video.

## Technical notes
ffmpeg filters only (eq, colorbalance, curves, hue, lut3d) — same result on Windows. LUT
paths are escaped for both ffmpeg levels (drive colons, spaces, apostrophes, brackets).
`.cube` export bakes the grade through a `haldclutsrc` image (size 36). Grade is stored on the
timeline (`hints.grade`). Not included: secondary/qualifier grading, masks, per-clip manual
grades (planned "next" if needed).
