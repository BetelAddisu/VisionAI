# PRD 07 — Post directly from VisionAI

Status: **approved by Betel (9 Dec 2026) — built.** Answers: personal *and* professional accounts; private/drafts first is good; a public/private choice on every post.

## Goal
After rendering the TikTok / Reels / Facebook / Shorts / YouTube versions, publish them from
VisionAI with their title, caption, hashtags (from the publishing kit) and thumbnail —
without losing quality.

## Quality
- VisionAI uploads the **rendered file itself** (no extra compression on our side).
- New "upload master" render setting: H.264 High, higher bitrate (CRF ~18), AAC 48 kHz 320 kbps,
  original frame rate, platform frame size — the best input each platform accepts.
- Every platform re-encodes uploads on its own servers; nobody can avoid that. A high-quality
  master is the best defence.

## What each platform allows (checked 9 Dec 2026)
| Platform | API (free) | Limits for a new, unreviewed app | What v1 does |
|---|---|---|---|
| YouTube (long + Shorts) | YouTube Data API `videos.insert` | Uploads from unverified projects are **private only** until Google's free API audit; ~10,000 quota units/day (an upload costs much of it — check the Cloud Console quota page); "Testing" apps' sign-ins expire every 7 days | Upload as **Private** with title, description, chapters, tags, thumbnail → Betel switches to Public in YouTube Studio (one click). Apply for the audit later. |
| TikTok | Content Posting API | Direct Post from unaudited apps = **private only** (account must be private, max 5 users/day); the **Upload (send to drafts/inbox)** path is not restricted that way | **Send to TikTok drafts** → Betel adds sound/effects if wanted and taps Post in the TikTok app. Direct Post after TikTok's audit. |
| Instagram Reels | Instagram Graph API (resumable upload, no public URL needed with Facebook Login) | Needs an Instagram **professional** (Creator/Business) account linked to a Facebook Page; works in Meta "development mode" for your own accounts | **Publish directly** (caption + cover). File-size limit to verify (sources say 100–300 MB). |
| Facebook | Page Reels / Page Videos API | **Pages only** — apps cannot post to personal profiles; 30 API Reels per 24 h | **Publish directly** to Betel's Facebook Page. |

## One-time setup Betel does (free, step-by-step guide inside the app)
- Google Cloud project + OAuth client (YouTube).
- Meta developer app (Instagram + Facebook, one app for both).
- TikTok developer app.
App keys are typed into VisionAI's Settings on Betel's PC (never in chat), and each platform is
connected with a "Connect" button (sign-in in the browser). Nothing is stored online.

## Build plan (after answers)
1. Publishing framework: per-platform post queue (background job), progress, retries, result
   links, history; "upload master" render; captions/hashtags/thumbnail from the publishing kit.
2. YouTube (long + Shorts).  3. Instagram Reels + Facebook Page.  4. TikTok drafts.
5. Fallback for any platform: "manual upload pack" (file + caption copied to clipboard + opens
   the platform's upload page).
Tests with mocked platform APIs (no real posting in CI); Betel tests real posting on their PC.

## Questions for Betel
1. Which accounts do you have? YouTube channel; TikTok; Instagram **professional** account linked
   to a **Facebook Page**; a Facebook **Page** (not only a personal profile)?
2. Is v1 OK: YouTube uploads as Private (you click Public), TikTok goes to drafts (you tap Post),
   Instagram/Facebook publish directly — and we apply for the free YouTube/TikTok audits later?
3. Build order: all four at once, or YouTube first?

## What was built (9 Dec 2026)
- `backend/publish/`: `oauth.py` (Connect with your own app keys, localhost callback, token refresh),
  `youtube.py` (resumable upload, Shorts tag, thumbnail, detects "kept private"), `meta.py`
  (Instagram Reels and Facebook Page Reels/videos via resumable/streamed upload, Draft option),
  `tiktok.py` (send to drafts, or direct post with Public/Friends/Only me; clear message when the
  unaudited app is limited), `assisted.py` (personal accounts: copy caption, open upload page,
  show file in Explorer), `service.py` + background job "publish" + `publish_history` table.
- Uploads stream from disk (no whole file in memory); "Best quality for uploading" render option
  (CRF 17, AAC 320 kbps).
- UI: **Post** page (one row per platform: file, account, who can see it; text from the publishing
  kit), **Settings → Posting accounts**, posting history. Guide: `docs/POSTING_SETUP.md`.
- Verified here: 131 tests (fake platform APIs check every request, a real local HTTP server
  checks streaming), browser test of the Post page and settings, packaged-app smoke test.
- Fresh-context review (10 findings) fixed: interrupted posts never repeat; no automatic resend of
  create/publish calls; YouTube resumes from the server's offset and refreshes the token per
  chunk; honest wording that YouTube *locks* unaudited uploads to Private; network errors always
  recorded; posts run in their own upload lane; nothing ticked by default + confirmation before
  public posts; truthful clipboard/pop-up messages; cross-site requests refused; YouTube title/tag
  cleaning; thumbnail type check; Facebook Reels only for 3–90 s vertical; Instagram 300 MB limit;
  optional Meta Configuration ID. 137 tests.
- **To verify by Betel with real accounts:** each platform's sign-in and upload. Platform details
  that could not be confirmed without real apps: TikTok desktop PKCE format and localhost redirect,
  Meta localhost redirect in development mode, Instagram file-size limit.
