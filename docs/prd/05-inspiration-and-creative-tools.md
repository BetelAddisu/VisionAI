# PRD 05 — Video inspiration, style presets and creative tools

Status: **approved by Betel (1 Dec 2026): "implement that… bring ideas from the old plan"**.

## 1. Video inspiration (main request)
Give VisionAI an example video; it learns the *style*, and your edit follows it.

- **Input:** a video file Betel saved (TikTok "Save video", Telegram, Instagram, screen
  recording…), or a **YouTube link** (read by Gemini through Google's official API; needs a
  Gemini key). VisionAI never downloads TikTok/Instagram/Telegram links itself — their terms
  forbid outside downloaders.
- **Measured offline (files):** length, aspect (vertical/horizontal), cut times (ffmpeg scene
  detection), average/shortest/longest shot, time to first cut (hook speed), cuts per 10 s,
  how much of it has sound/speech (silence detection), loudness/energy, whether captions are
  burned in (bright text in the lower part of frames).
- **With Gemini:** keyframes (files) or the YouTube link → hook technique, structure (hook /
  setup / payoff / CTA with times), caption style, mood, editing techniques, why it works.
- **Result:** a saved *style template* (per project). Only style is learned — no clips or
  audio from the other creator are ever used.
- **Use:** planner "Edit style" picks a template → shot length, hook length, target length,
  B-roll amount, silence removal and caption choice follow it.

## 2. Director presets (from old roadmap "AI Director Mode")
Built-in templates: Fast TikTok, Cinematic, Documentary, Tech YouTube, Vlog, Podcast clip.

## 3. From the original design documents
| Idea (doc) | What we build |
|---|---|
| Automatic short-form generator (13-roadmap Phase 7) | **Shorts**: a long video → N vertical edits from its strongest moments (hook words, emotion, energy; AI ranking with a key), each a normal timeline to render. |
| Automatic cut suggestions / silence rules (07, 08) | **Remove silences**: jump cuts inside talking clips (ffmpeg silence detection), on by default for short-form. |
| Subtitle emphasis (08) | Burned subtitles highlight the key word in yellow. |
| Music placement + audio ducking (08) | Optional **background music** (your own file) mixed under the edit and ducked while someone speaks. |
| Automatic chapter generation (00) + thumbnail/title suggestions (07) | **Publishing kit**: YouTube chapters, titles, description, hashtags. |
| — (our roadmap "next") | **Smart vertical crop**: 16:9 → 9:16 follows the face instead of the centre. |

Not now (lower value or too heavy for the laptop): colour/LUT assistant, multi-camera sync,
speaker identification, voice cloning, feedback-learning search, keyboard shortcuts.

## Acceptance
Automated tests for each part (offline, stub AI); end-to-end smoke test still passes on
Windows; Betel tests with a real saved TikTok/Reel and a YouTube link.
