# VisionAI user guide

A walk-through from "folder of footage" to "posted video". For installing, see the
[README](../README.md#install-on-windows-no-python-needed). If something goes wrong, see
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Before you start

- **Keep the black window open** while you work — it is the VisionAI engine. Closing it stops
  the app. Your browser shows the app at `http://localhost:12000` (or the next free port).
- **Your files are never changed.** VisionAI only reads your videos. Everything it makes
  (renders, XML, clip packs, thumbnails, LUTs) goes into the project's `exports` folder.
- **Offline by default.** Without keys, all AI runs on your computer. With free Gemini/Groq
  keys (Settings), analysis is richer; frames/audio of what you analyse are then sent to
  Google/Groq.
- The first analysis downloads the offline models once (~640 MB).

## 1. Create a project — *Projects*

Click **New project**, give it a name and choose the folder that holds your videos
(sub-folders are included). When you open the project's *Media* page, VisionAI starts
finding and analysing the videos by itself.

Supported files: `.mp4 .mov .mkv .webm .avi .m4v .flv`.

## 2. Let it understand the footage — *Media*

Each video goes through: scenes → audio → speech-to-text → frames → quality → visual
descriptions → search index. You can keep working while it runs (jobs run in the
background; one heavy job at a time so a small laptop stays usable).

Open a video to see its **transcript** and **What VisionAI sees** (descriptions of the
picture — this is how B-roll without speech becomes searchable). Added new videos to the
folder? Press **Index footage** again (only new or changed videos are analysed).

## 3. Score your story — *Story & Virality*

Paste your idea, script or story, pick the platform and press **Score my story**. You get a
score for hook, curiosity, emotion, clarity, payoff and length, and **every weak point
comes with a concrete fix** (better hooks, titles, hashtags). The score is an estimate based
on known audience-retention patterns — not a guarantee.

**Plan an edit from this story →** carries the story to the planner.

## 4. Find shots — *Search*

Type what you want in plain words: "where I talk about pricing", "sunset over the city",
"close-up of hands". Each result says whether it matched what is **spoken** or what is
**on screen**.

## 5. Plan the edit — *AI Planner*

Fill in a short brief, optionally the story, the platform, the length (`30s`, `1:30`,
`8 minutes`; empty = the platform's usual length) and an **edit style** (a director preset
or a style learned from an inspiration video). With a story, the edit follows it beat by
beat. VisionAI only uses clips you really have — **missing footage is listed, never
invented**.

### Learn a style — *Inspiration & Shorts*
Upload a video you like (or paste a YouTube link — needs a Gemini key) and press
**Learn this style**. VisionAI measures cut rhythm, hook speed, length, captions and
structure, then deletes the uploaded video (only the style numbers are kept). **Use in
planner** applies it. **Make shorts** cuts your long talking videos into vertical Shorts
from their strongest moments.

## 6. Check the timeline — *Timeline*

**Build** the timeline from a plan. Tracks: **V1** main clips (talking), **V2** B-roll
cut-aways. **Check virality of this edit** reviews hook speed, pacing, length, captions and
variety. **Publishing kit** writes titles, description, hashtags, YouTube chapters and a
pinned comment.

## 7. Grade and export — *Export & Render*

### Colour grading
Open **Colour grading** on a timeline:
1. **Suggest a grade** — VisionAI recommends a look from your footage, story, style and
   inspiration, and explains why.
2. Change the look (Cinematic, Warm, Film, Moody, Vibrant, …), strength and sliders
   (exposure, contrast, saturation, warmth, …), or add your own `.cube` LUT.
3. **Preview before / after** on real frames, then **Save grade**.
4. **Download LUT** to use the same grade in DaVinci Resolve or CapCut.

Renders, the Resolve XML and the CapCut pack all use the saved grade.

### Outputs
| Button | You get | Use it for |
|---|---|---|
| **Render MP4** | finished video, 1080×1920 vertical or 1920×1080, burned-in subtitles with a highlighted key word, optional music (quieter under speech) | posting directly |
| **DaVinci XML** | timeline with V1, V2, A1, section markers, platform frame size | *File → Import → Timeline…* in Resolve (free or Studio) |
| **CapCut pack** | numbered trimmed clips, `BROLL_at_…` cut-aways, `subtitles.srt`, instructions | CapCut can't import other editors' projects, so you rebuild quickly from these |
| **Subtitles (.srt)** | subtitle file | Resolve, CapCut, YouTube |

Download everything from **Your files**.

## 8. Thumbnails — *Thumbnails*

Enter the title, optionally upload an inspiration thumbnail, and choose how many (1–6).
VisionAI picks your best frames (faces, sharp, well lit) and copies the inspiration's
layout and colours.

## 9. Post — *Post*

One-time setup per platform: [POSTING_SETUP.md](POSTING_SETUP.md).

1. Tick the platforms you want (nothing is ticked by default).
2. Each row picks the matching render, the account and **who can see it**
   (Public / Unlisted / Private / Draft, depending on the platform). Choosing **Public**
   asks you to confirm.
3. Title and caption come from the publishing kit; edit them freely.
4. **Post**. Connected accounts upload in the background (same file, no extra
   compression). Personal accounts get **assisted posting**: the caption is copied, the
   platform's upload page opens and the file is shown in Explorer.

Good to know:
- YouTube uploads stay **Private** until your Google project passes Google's free API audit.
- TikTok posts are private ("only me") until your TikTok app passes TikTok's review; Drafts
  go to your TikTok inbox to finish in the app.
- Instagram posting needs a professional (Creator/Business) account linked to a Facebook
  Page; personal profiles use assisted posting.
- A post that was interrupted (computer off, app closed) is **never repeated
  automatically** — check the platform, then post again if needed.

## Settings

- **API keys** — paste free Gemini and Groq keys, press **Test**. Keys are stored only on
  your computer and never shown again.
- **Posting accounts** — keys of your own developer apps + **Connect** / **Disconnect**.
- **AI engines** — which engine each feature uses right now (cloud or offline).

## Where are my files?

- Windows app: `%LOCALAPPDATA%\VisionAI` (paste into the Explorer address bar):
  projects, exports, models, logs, keys.
- Each project's outputs: inside the project's data folder, `exports`.
- From source: the `data` folder next to the code.
