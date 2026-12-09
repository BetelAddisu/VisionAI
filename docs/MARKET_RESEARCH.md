# Market research: what else is out there, and how VisionAI compares

*Researched 9 Dec 2026 from public web pages (vendor sites, reviews, comparison blogs).
Prices change often and some sources disagree — treat every price here as "roughly, check
the vendor's own page before deciding". Nothing here is a recommendation to pay for
anything (project rule: no paid services before the grant).*

## 1. The short answer

Nobody sells exactly what VisionAI is. The market is split into separate tools, each
doing one slice, mostly as **paid cloud subscriptions**:

| Slice | Typical tools | What they charge (approx.) |
|---|---|---|
| Long video → viral Shorts clips | Opus Clip, Vizard, Klap, Submagic | free tiers with watermark/720p; ~$12–29 per month |
| "AI assistant editor" for real editors (rough cuts, footage search) | Eddie AI, Jumper, Cutback | credits or ~€49/month; Jumper ~€169–599 one-time |
| Talking-head clean-up (pauses, bad takes, filler words) | Gling, FireCut, AutoPod, Descript | ~$6–30 per month |
| Full editors with AI built in | DaVinci Resolve, Premiere Pro, CapCut, Descript | Resolve free / Studio $295 once; Premiere ~$23/month; CapCut Pro ~$20/month |
| YouTube growth (titles, thumbnails, outliers) | YouTube Test & Compare, 1of10, vidIQ | Test & Compare free; others free tier + paid |
| Scheduling and posting | Buffer, Metricool, platform apps | free tiers limited (e.g. 3 channels or 20 posts/month) |

**VisionAI's position:** one free, local app that does the whole chain —
*understand footage (speech **and** B-roll) → score the story → plan the edit → grade →
render for each platform → thumbnails → post* — and hands off to the free version of
DaVinci Resolve (XML + LUT) and to CapCut. That combination, at zero cost and with the
footage staying on your own computer, is the gap we fill.

## 2. Tool by tool

### Shorts clippers (closest to "find the viral moments")
- **Opus Clip** — upload a long video, get vertical clips with captions and a *virality
  score*. Free plan around 60 credits (minutes) a month with watermark, exports kept for a
  few days; paid ~$15 (Starter) to ~$29 (Pro) a month. Cloud only.
- **Vizard** — similar; free plan ~60 credits, 720p, watermark; paid ~$15–29.
- **Klap** — similar, per-clip or ~$14–29 a month; free plan details differ by source.
- **Submagic** — strongest on animated captions (word-by-word, emojis, zooms); no real free
  plan; ~$12–19 a month.

*VisionAI already has:* auto Shorts from long talking videos, face-following vertical crop,
key-word captions, a virality estimate for both the story and the edit, titles/hashtags.
*They have and we don't (yet):* animated word-by-word caption templates, emoji/zoom
effects, a polished "clip gallery" to scroll through and approve.

### AI assistant editors (closest to "an editor's helper")
- **Eddie AI** — describe what you want, get a rough cut, round-trip to Premiere, Resolve
  or Final Cut. Credit-based (a few hundred free credits; packs ~$10 per 1000); a pro tier
  is much more expensive.
- **Jumper** — searches your footage by what is said and seen, *locally*, as a plug-in or
  standalone app. One-time licence ~€169 (Pro ~€49/month or ~€599 lifetime). Its Resolve
  integration needs paid Resolve Studio.
- **Cutback** — prepares selects and a first cut for editors.

*VisionAI already has:* local footage search by speech *and* on-screen meaning, a grounded
planner that never invents clips, rough-cut timelines to Resolve **free** via XML.
*They have and we don't:* in-app timeline editing with a video preview, Final Cut /
Premiere-native exports (we export FCP7-XML which Premiere also reads — not yet tested
there).

### Talking-head clean-up
- **Gling** — removes silences, bad takes and filler words ("um", "uh"); exports XML;
  free ~1 hour a month, paid ~$10–20.
- **FireCut** — Premiere/Resolve plug-in: silence cuts, zooms, captions, chapters; ~$6–19.
- **AutoPod** — Premiere multi-camera podcast editing; ~$29 a month.
- **Descript** — edit video by editing the transcript; free ~60 min/month, 720p watermark;
  paid ~$16–24.

*VisionAI already has:* pause removal, chapters, captions.
*We don't have:* **bad-take detection** (same sentence said twice → keep the last good
one), **filler-word removal**, **multi-camera** switching, text-based editing.

### Full editors with AI
- **DaVinci Resolve** — free version is excellent; Studio is $295 once. Its AI search
  (IntelliSearch) and several AI tools are Studio-only.
- **Premiere Pro** — ~$23/month; "Media Intelligence" footage search; generative features
  use paid credits.
- **CapCut** — free editor, Pro ~$20/month; Pro assets add a watermark on free accounts;
  cannot import projects from other editors.

*How we relate:* we are **not** trying to replace these. VisionAI does the thinking and
the first 80 %, then hands a timeline to the free Resolve or clips to CapCut. Because
Resolve's own AI search needs Studio, VisionAI gives free-Resolve users something they
otherwise can't get.

### YouTube growth tools
- **YouTube Test & Compare** (inside YouTube Studio, free) — tests up to 3 thumbnails (and
  now titles) and picks the winner by watch time.
- **1of10** — finds "outlier" videos (that did 10× a channel's normal views) for ideas;
  free tier.
- **vidIQ** — keyword research, title/tag suggestions, channel analytics.

*VisionAI already has:* virality estimate, title/hook ideas, 1–6 thumbnails, publishing
kit. *We don't have:* real performance feedback (what actually happened after posting),
outlier/trend research, an easy path into Test & Compare.

### Posting and scheduling
- **Buffer** free: about 3 channels, 10 queued posts each. **Metricool** free: 1 brand, ~20
  posts a month. Both are cloud services with their own accounts.

*VisionAI already has:* direct posting to YouTube, Shorts, TikTok, Instagram Reels and
Facebook Pages from your own computer, Public/Private/Draft per post, no re-compression.
*We don't have:* **scheduling** (post at a chosen time), a content calendar.

## 3. Where VisionAI is strong

1. **Free, for real.** Offline AI out of the box; free Gemini/Groq keys only make it
   smarter. Competitors' free plans watermark, cap at 720p or limit minutes.
2. **Private.** Footage never leaves the computer unless you switch on a cloud key.
3. **Understands B-roll, not only speech.** Most clippers only read the transcript.
4. **Story first.** Score the story *before* editing, then edit beat by beat from it.
5. **Whole pipeline in one place**, including colour grading and posting.
6. **Works with free DaVinci Resolve** (XML + LUT) where many AI plug-ins need Studio.
7. **Runs on a modest laptop** (target: i3, 12 GB RAM, no GPU).

## 4. Where we are weaker (honest list)

1. No video player / timeline editor inside the app — you see lists, not pictures moving.
2. Captions are functional, not "TikTok-flashy" (no animated word-by-word templates).
3. No bad-take or filler-word removal.
4. Virality score is a rule-based estimate; it never learns from your real results.
5. No scheduling. *(Built 9 Dec in PRD 08.)*
6. Windows only as a packaged app (Mac runs from source). *(Unsigned Mac test build added 9 Dec.)*
7. Slower than cloud tools on a small laptop; first run downloads ~640 MB of models.
8. Not yet tested by a real user end-to-end (Resolve import, real posting).

## 5. Ideas to make VisionAI much better (prioritised)

Impact = how much it helps you make better videos. Effort = rough size of the work.
All of these can be done with free tools and free APIs.

| # | Idea | Why | Impact | Effort |
|---|---|---|---|---|
| 1 | **Preview player + simple timeline editor** — watch the planned edit in the browser, drag to reorder, trim, swap a B-roll clip | The biggest gap vs every competitor; makes every other feature easier to trust | ★★★★★ | Large |
| 2 | **Bad-take + filler-word remover** — detect repeated sentences (keep the last), "um/uh/like", long pauses; one "Clean up" button | Huge time saver for talking videos (Gling/Descript's core) — needs word timings from Whisper (added in PRD 08) | ★★★★★ | Medium |
| 3 | **Animated captions** — word-by-word pop, active-word colour, a few templates (Bold, Minimal, Karaoke), safe zones per platform | What makes Shorts look "pro"; Submagic charges for this alone | ★★★★☆ | Medium |
| 4 | **Learn from my results** — after posting, read YouTube Analytics (free, with sign-in): retention curve, where viewers left, which thumbnail won in Test & Compare; feed back into the virality score | Turns an estimate into *your* channel's model; no competitor in our price range does this locally | ★★★★★ | Medium–Large |
| 5 | **Clip gallery for Shorts** — show each suggested Short as a playable card with its score, "approve / reject / adjust" | Matches the Opus Clip experience people expect | ★★★★☆ | Medium |
| 6 | **Scheduling** — "post Tuesday 18:00" (the app must be running) + a small calendar | Saves logging in at the right time; free alternative to Buffer | ★★★☆☆ | Small–Medium |
| 7 | **Beat sync** — cut on the beat of your music track | Common request for B-roll/montage edits | ★★★☆☆ | Small–Medium |
| 8 | **Free-AI fallback chain** — when Gemini/Groq hit their free limit, try other free providers (only with your keys) before going offline | Fewer "limit reached" moments | ★★★☆☆ | Small |
| 9 | **Thumbnail A/B pack** — make 3 contrasting thumbnails + 3 titles ready for YouTube Test & Compare | Uses YouTube's free, real testing instead of guessing | ★★★☆☆ | Small |
| 10 | **Idea research** — paste a few channels you like; VisionAI finds their outlier videos (YouTube Data API, free quota) and turns them into story ideas you can score | 1of10-style inspiration, linked to our story scorer | ★★★☆☆ | Medium |
| 11 | **Speaker identification + multi-camera** — who is talking when; switch camera angles automatically | Podcasts and interviews | ★★★☆☆ | Large |
| 12 | **Smart reframe without faces** — follow the main moving subject (products, cars, pets) when making vertical videos | Today shots without a face are centre-cropped | ★★★☆☆ | Medium |
| 13 | **Free stock B-roll suggestions** — when the planner lists "missing footage", offer free clips from stock libraries with free APIs (e.g. Pexels, Pixabay — terms to be checked) | Fills gaps in an edit | ★★☆☆☆ | Medium |
| 14 | **Mac app** build | More users, same code | ★★☆☆☆ | Medium |
| 15 | **Resolve Studio script** (only if you get Studio) — build the timeline directly inside Resolve | Smoother hand-off | ★★☆☆☆ | Medium |

**My recommendation for the next round:** 1 (preview + timeline editor), 2 (clean-up),
3 (animated captions) — together they close the gap that a new user notices in the first
five minutes. Then 4 (learn from results), which is what can make VisionAI genuinely
better than the paid tools rather than just cheaper. Each would get its own PRD for your
approval first.

## 6. Sources

Read on 9 Dec 2026. Third-party comparison pages may be out of date or biased (several are
written by competitors).

- Shorts clippers: [Castmagic — Opus Clip alternatives](https://www.castmagic.io/blog/opus-clip-alternatives) ·
  [Ssemble — Opus Clip vs Vizard vs Klap](https://www.ssemble.com/blog/opus-clip-vs-vizard-vs-klap-2026) ·
  [Highstyle — OpusClip vs Submagic vs Vizard](https://www.highstyle.ai/insights/opusclip-vs-submagic-vs-vizard) ·
  [Cut.pro — best free clipping tools](https://cut.pro/en/blog/best-free-clipping-tools-2026)
- Assistant editors: [ProVideo Coalition — Jumper review](https://www.provideocoalition.com/review-ai-driven-video-search-with-jumper/) ·
  [Jumper — about](https://getjumper.io/about) ·
  [Eddie AI — credits vs subscription](https://www.heyeddie.ai/blog/credits-vs-subscription-video-editing-pricing) ·
  [Makerstack — Eddie AI review](https://makerstack.co/reviews/eddie-ai-review/) ·
  [AI assistants for DaVinci Resolve compared](https://davinciresolve21.com/blog/best-ai-video-editing-assistant-for-davinci-resolve-compared) ·
  [Wedding Editor — AI rough-cut tools](https://weddingeditor.ai/best/ai-rough-cut-tools/)
- Editors and clean-up: [1of10 — Descript pricing](https://1of10.com/blog/descript-pricing/) ·
  [Blitzcut — Descript vs CapCut](https://blitzcutai.com/blog/descript-vs-capcut-2026) ·
  [Pixflow — AI editing workflow](https://pixflow.net/blog/ai-video-editing-workflow/) ·
  [Voyager — Resolve free vs Studio](https://voyager.so/blog/davinci-resolve-free-vs-studio) ·
  [Resolve 20 AI features](https://openyourais.com/blog/davinci-resolve-20-ai-features-production-workflow-breakdown/) ·
  [FireCut — top AI editing tools](https://firecut.ai/blog/top-ai-video-editing-tools-for-2026/)
- YouTube growth: [YouTube Help — Test & Compare](https://support.google.com/youtube/answer/16391400) ·
  [vidIQ vs 1of10](https://vidiq.com/compare/vidiq-vs-1of10/) ·
  [1of10 — A/B testing thumbnails](https://1of10.com/blog/how-to-ab-test-youtube-thumbnails/)
- Posting: [Buffer vs Metricool (Buffer)](https://buffer.com/resources/buffer-vs-metricool/) ·
  [Metricool vs Buffer (Metricool)](https://metricool.com/metricool-vs-buffer/)
