# Posting from VisionAI — one-time setup

VisionAI posts with **your own free developer apps**. You create each app once, paste its keys
into **VisionAI → Settings → Posting accounts**, add the address VisionAI shows to the app,
and click **Connect**. Keys and sign-ins stay on your computer (`%LOCALAPPDATA%\VisionAI\data`).
Never paste keys into a chat.

The address to add is always:

```
http://localhost:12000/api/publish/oauth/<platform>/callback
```

(`youtube`, `meta` or `tiktok` — Settings shows the exact one with a Copy button). VisionAI must
run on port 12000 when you connect (it does unless another copy is already running).

> Menus on these developer sites change often. If a button has moved, search the site's help
> for the name in **bold**.

---

## YouTube (long videos and Shorts)

1. Open **console.cloud.google.com** → create a project (e.g. "VisionAI").
2. **APIs & Services → Library** → enable **YouTube Data API v3**.
3. **OAuth consent screen** (Google Auth Platform): User type **External**, app name "VisionAI",
   your email. Under **Test users** add your own Google account.
4. **Credentials → Create credentials → OAuth client ID** → type **Web application** →
   **Authorized redirect URIs**: paste the YouTube address from Settings. Create.
5. Copy **Client ID** and **Client secret** into VisionAI → Save keys → **Connect** → sign in and allow.

What to expect:
- Until Google audits your project (free "API Services audit"), uploads are **private**; VisionAI
  tells you, and you click **Public** in YouTube Studio.
- While the app is in **Testing**, Google asks you to sign in again about every 7 days.
- Custom thumbnails need a verified YouTube channel (phone verification in YouTube).
- Daily quota is limited (default 10,000 units; an upload uses a large part — see the
  **Quotas** page in the Cloud Console).

## Instagram (professional account) and Facebook Page — one Meta app

Requirements: a **Facebook Page**, and for Instagram an Instagram **professional** account
(Creator or Business — free switch in the Instagram app) **linked to that Page**.
Personal profiles can't be posted to by any app: VisionAI uses assisted posting for those.

1. Open **developers.facebook.com** → **My Apps → Create app** → choose the use case for
   managing Pages / Instagram content (Business type).
2. Add **Facebook Login for Business** (or Facebook Login) → **Settings → Valid OAuth Redirect
   URIs**: paste the Meta address from Settings.
3. In **App settings → Basic** copy **App ID** and **App secret** into VisionAI → Save keys → **Connect**.
4. When Facebook asks, choose your Page and Instagram account and allow the permissions
   (pages_manage_posts, instagram_content_publish, …).

While the app is in **Development mode** it works for your own accounts (anyone with a role on
the app). Facebook allows 30 API Reels per Page per day.

## TikTok

1. Open **developers.tiktok.com** → **Manage apps → Connect an app**.
2. Add products **Login Kit** and **Content Posting API** (turn on **Direct Post** too if offered).
3. Platform: **Desktop**; **Redirect URI**: paste the TikTok address from Settings.
4. Copy **Client key** and **Client secret** into VisionAI → Save keys → **Connect**.

What to expect:
- **Send to TikTok drafts** always works: the video appears in your TikTok inbox/drafts; open
  the app, add sounds if you like, tap **Post** and choose who can watch.
- Direct posting from an app TikTok hasn't audited is limited to **Only me** and your account
  must be private. To post publicly directly, submit the app for TikTok's audit (free).

## Personal accounts (any platform)

Choose "Personal account (open upload page)". VisionAI copies the caption, opens the upload page
in your browser and shows the video in File Explorer — drag it in and paste (Ctrl+V).

## Troubleshooting

- "This sign-in link expired" → click Connect again (links last 15 minutes).
- "redirect_uri mismatch" → the address in the developer app must match Settings exactly.
- An upload failed → see **Post → Posting history** for the platform's message.
