# PRD 08 — Closing the gaps found in the market research

Status: **approved by Betel on 9 Dec 2026** ("You can build the parts that you found as that
you were behind on"). Source: [MARKET_RESEARCH.md](../MARKET_RESEARCH.md) §4–5.

## Goal
Remove the weaknesses a new user notices first, compared with paid tools, without adding any
paid service: see and adjust the edit inside VisionAI, clean up talking videos, make captions
look "pro", learn from real results, and post at a chosen time.

## Parts

### 1. Word timings (foundation)
- Speech-to-text now stores the start/end of every word (faster-whisper `word_timestamps`,
  Groq `timestamp_granularities=word`). New column `transcript_segments.words` (JSON).
- Videos analysed before this change have no word times: VisionAI estimates them by spreading
  the sentence over its words (good enough for captions; re-analyse for exact cuts).
- Whisper tends to drop "um/uh". A short prompt asks it to keep them (config
  `models.speech.keep_fillers`, default on) so the clean-up can find them.

### 2. Clean-up for talking videos
One button on the timeline: **Clean up**. It lists every proposed cut, each ticked, with the
words and the reason; untick what you want to keep; **Apply**.
- **Bad takes**: a sentence that is said again soon after (same opening words) — keep the last
  take. Immediately repeated words/phrases ("I think I think we") — keep one.
- **Filler words**: um, uh, erm, er, ah, hmm (+ euh/äh for French/German). "like", "you know"
  only in the *strong* mode (they are often real words).
- **Long pauses** between words (> 0.6 s by default) shortened to a natural gap.
- Cuts are applied to the main track; B-roll positions and subtitles move with the cuts.

### 3. Animated captions
Caption style per render (and saved on the timeline): **Classic** (today's sentence captions with
a highlighted key word), **Bold** (2–4 words at a time, current word coloured — TikTok style),
**Karaoke** (whole line, words light up as spoken), **Pop** (one big word at a time with a small
pop), **Minimal** (small, clean, low). Positions keep clear of each platform's buttons (safe
zones). Rendered as images by VisionAI itself (no extra ffmpeg features needed, works with the
bundled ffmpeg on Windows).

### 4. Preview player + timeline editor
On the Timeline page:
- **Player** that plays the edit in the browser (main clips in order, B-roll on top, captions as
  text), with play/pause, seek, and a playhead on the tracks. Uses the original files (fast);
  if the browser can't play a file's format, VisionAI says so and offers the **Exact preview**.
- **Exact preview**: a quick low-resolution render with grade, captions and music — exactly what
  the final render will look like.
- **Editing**: move a clip earlier/later, trim its start/end, delete, replace a B-roll shot or add
  a clip from a search, **Undo**, **Save**, **Reset to the AI edit**. Saving re-lays out the main
  track, keeps B-roll inside the edit and rebuilds subtitles.

### 5. Learn from results (YouTube)
- Every render remembers which edit it came from (new `renders` table), so a posted video can be
  matched back to what was on screen.
- After posting to YouTube, **Get results** (Post page) reads YouTube Analytics (free, needs the
  *YouTube Analytics API* enabled in the same Google project and a reconnect for the new
  read-only permission): views, average % watched, and the audience-retention curve.
- VisionAI shows the curve and the biggest drops: "viewers left at 0:42 — on screen: <clip>,
  saying: <caption>".
- Your results become personal benchmarks shown in **Check virality of this edit** (e.g. how much
  of your audience you usually keep after the first 30 seconds). The score itself stays an
  estimate; benchmarks give it your channel's reality.
- TikTok/Instagram statistics need extra platform permissions; not in this round.

### 6. Scheduling
- On the Post page: **Post now** or **Schedule** (date + time).
- YouTube: uploaded right away as Private with YouTube's own publish time — YouTube makes it
  public at that time even if your computer is off (only once your Google project passed the
  audit; before that YouTube keeps it private).
- Other platforms: the post waits in VisionAI's queue and goes out at that time **if VisionAI is
  running then**. If the app was closed at that time, the post goes out when it is next opened
  — VisionAI says so on the Post page. Scheduled posts can be cancelled.

### 7. Small fixes
- **Retry** button for a video whose analysis failed (Media page).
- Mac app build in the GitHub workflow if it works without paid signing (unsigned: right-click →
  Open the first time). Dropped if it needs more than a few attempts.

## Decisions taken (creative freedom)
- Captions stay image-based (no libass dependency) — safest for the Windows bundle.
- Clean-up never deletes anything from your files; it only changes the edit, and every cut is
  shown before it is applied.
- "Reset to the AI edit" keeps the first built version of each timeline.
- Scheduling inside YouTube is used where possible because it doesn't need the PC to be on.

## Not in scope
Multi-camera, speaker identification, stock footage, TikTok/Instagram analytics, an AI that
re-edits automatically from results (results inform; you decide).

## What was built
Built 9 Dec 2026 on branch `claude/affectionate-johnson-kyptbn` (not merged). 161 tests pass.

1. **Word timings** — `transcript_segments.words` (migration 0005), faster-whisper
   `word_timestamps` + filler prompt, Groq `timestamp_granularities[]=word`;
   `backend/timeline/words.py` estimates word times for older transcripts (marked estimated).
2. **Clean-up** — `backend/creative/cleanup.py`: bad takes (same opening words or ≥ 80 % similar
   within 25 s, keep the last; sentences split by punctuation or > 0.9 s gaps so two takes in one
   Whisper segment are still found), fillers (strong mode adds "like", "you know", …), repeated
   words/phrases, long pauses. The server finds the cuts again on Apply and uses only the ticked
   ones. Checked with real faster-whisper on generated speech: bad take, "um", repeat and a pause
   found; 12.9 s → 8.3 s.
3. **Animated captions** — `backend/export/captions.py`: Classic, Bold, Karaoke, Pop, Minimal;
   Pillow draws one PNG per caption event, overlaid with a concat image track (works with the
   bundled ffmpeg). Long sentences are split into phrases.
4. **Editor + player** — `frontend/static/js/editor.js`, `backend/timeline/editing.py`,
   routes `PUT …/edit`, `…/reset`, `…/cleanup(/apply)`, `…/preview(-file)`, `GET …/videos/{vid}/media`
   (Range requests). The AI version is kept as `original` for Reset; markers keep their names;
   B-roll stays inside the edit without overlaps. Exact preview = half-size ultrafast render in
   `cache/previews/`. Tested in a real browser (Playwright): play, captions, B-roll, move/undo,
   clean-up, add from search, save, exact preview, reset.
5. **Results** — `backend/publish/results.py`, table `renders` (timeline snapshot per render) and
   `video_results`; YouTube Analytics v2 totals + `audienceWatchRatio` curve; biggest drops with
   what was on screen; kept after 3 s / 30 s; personal benchmarks added to the edit virality notes.
   Needs the `yt-analytics.readonly` scope → **YouTube must be reconnected once**. Not tested with a
   real account (cloud session).
6. **Scheduling** — `jobs.run_after`; YouTube + Public uses `status.publishAt` (YouTube publishes
   by itself); everything else waits in VisionAI's queue (app must be running). 2 minutes to
   180 days ahead, time zone required. Scheduled list with Cancel; a job that already started can't
   be cancelled (409) — this also fixed cancel marking a running upload as cancelled.
7. **Retry** — `POST …/videos/{vid}/retry?force=`; Retry on failed jobs, *Analyze / retry* and
   *Analyze again from scratch* on the video page (replaces the old blocking "Analyze now").
   **Mac test build** — `.github/workflows/mac-app.yml` (macos-latest, Apple silicon): tests,
   PyInstaller, self-check, smoke test, unsigned `VisionAI-mac` zip. ffmpeg from Homebrew (the
   launcher adds Homebrew folders to PATH). The `macos-14` runner was retired, so the job uses
   `macos-latest`.

**Fresh-context review** (9 findings, all fixed, 5 regression tests → 161 tests): clean-up Apply
now uses the settings of the Find it answers (changing the slider/checkbox in between could cut
something unticked); karaoke shows long sentences a line-group at a time (the lit word was
off-screen); no subtitle over a piece that only holds silence, and a reordered part of a sentence
is its own cue; a too-short leftover piece after clean-up now moves B-roll too; Groq words go to
exactly one segment; results date range can't be reversed across time zones; empty trim fields
are ignored; the exact preview reports a long wait instead of loading a missing file (and says
music is added at render); leaving the Timeline page stops the player and warns about unsaved
edits.

Not done (still open in the roadmap): on-screen hook text, calendar view, results for
TikTok/Instagram (their analytics APIs need audited apps), calibration with a public dataset.
