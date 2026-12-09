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

Did a video fail (red **failed** job)? Press **Retry** on the job, or open the video and press
**Analyze / retry**. **Analyze again from scratch** re-does every step (for example after
adding a Groq key or changing the speech model).

Speech-to-text keeps the time of every word and keeps "um"/"uh" on purpose, so the clean-up
below can find them. (Videos analysed before 9 Dec 2026 only have sentence times; VisionAI
estimates word times for them — press *Analyze again from scratch* for exact ones.)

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

## 6. Watch and edit the timeline — *Timeline*

**Build** the timeline from a plan. Tracks: **V1** main clips (talking), **V2** B-roll
cut-aways. Opening a timeline shows the **editor**:

- **Player** — press play to watch the edit straight away, with B-roll cut-aways and live
  captions (the word being spoken is highlighted). Click the track bar to jump.
- **Main clips** — change the in/out times (trim), move a clip up or down, delete it, or
  press ▶ to play from there.
- **B-roll** — change where a cut-away starts and how long it is, **Replace** it, or delete it.
- **Find a shot** — search your footage and add the result to the end, as B-roll at the
  playhead, or as a replacement.
- **Undo**, **Save**, and **Reset to AI edit** (brings back VisionAI's original version).
- **Clean up** (talking videos) — finds **bad takes** (a sentence you said again: the last
  take is kept), **filler words** ("um", "uh"; tick *also remove "like", "you know"* for more),
  **repeated words** and **long pauses** (slider). Everything is a tick-list: untick what you
  want to keep, then **Apply**. Undo works afterwards.
- **Exact preview** — renders a quick half-size version with the saved grade and the
  captions, so you see what the final file will look like (music is added when you render). Use it if the browser can't
  play your camera's format (VisionAI says so).

**Check virality of this edit** reviews hook speed, pacing, length, captions and variety —
and, once you have posted videos and fetched their results, compares the edit with **your
own** numbers. **Publishing kit** writes titles, description, hashtags, YouTube chapters and a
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
| **Render MP4** | finished video, 1080×1920 vertical or 1920×1080, burned-in captions in the chosen style, optional music (quieter under speech) | posting directly |
| **DaVinci XML** | timeline with V1, V2, A1, section markers, platform frame size | *File → Import → Timeline…* in Resolve (free or Studio) |
| **CapCut pack** | numbered trimmed clips, `BROLL_at_…` cut-aways, `subtitles.srt`, instructions | CapCut can't import other editors' projects, so you rebuild quickly from these |
| **Subtitles (.srt)** | subtitle file | Resolve, CapCut, YouTube |

**Caption style** (next to Render): *Classic* (sentences, key word highlighted), *Bold*
(2–3 big words at a time), *Karaoke* (the spoken word lights up), *Pop* (one word at a time
with a small pop), *Minimal* (small, low). Each style sits inside the platform's safe zone so
the app buttons don't cover it.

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

### Schedule a post
Set **When** to **Schedule** and pick a date and time (at least 2 minutes ahead, at most 180
days). Scheduled posts are listed under **Scheduled posts**, where you can **Cancel** them
until they start.
- **YouTube + Public**: the video is uploaded now as Private and **YouTube itself** makes it
  public at that time — your computer can be off.
- **Everything else**: VisionAI posts at that time, so **VisionAI must be running then**. If it
  was closed, the post goes out the next time you open VisionAI.
- Assisted (personal account) rows can't be scheduled.

### See how a video did — *Results*
In the post history, press **Results** on a YouTube post: views, watch time, average % watched,
how many viewers were still there after 3 s and 30 s, and a **retention chart**. The biggest
drops say **what was on screen** at that moment (which clip, which words), so you know what
to cut next time. These numbers also feed the virality check of your next edits.
Needs a one-time step — see [POSTING_SETUP.md](POSTING_SETUP.md#results-youtube-analytics).
YouTube needs a day or two before the first numbers appear.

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
