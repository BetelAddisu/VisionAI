"""Sign-in ("Connect") for YouTube, Meta (Instagram + Facebook) and TikTok.

The user's own free developer app keys (typed into Settings) are used. The
platform sends the browser back to VisionAI on this computer:

    http://localhost:12000/api/publish/oauth/<platform>/callback

This exact address must be added to the developer app (the Settings page shows
it with a copy button). Pending sign-ins are kept in memory for 15 minutes.
"""
from __future__ import annotations

import hashlib
import secrets as pysecrets
import threading
import time
import urllib.parse

from backend.config.secrets import get_secret
from backend.logging import get_logger
from backend.publish import store
from backend.publish.net import PlatformError, request

log = get_logger("publish.oauth")

GRAPH = "v24.0"  # Meta Graph API version (each version is supported ~2 years)

SCOPES = {
    "youtube": ["https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube.readonly",
                # Read your own videos' statistics and retention ("Learn from results").
                "https://www.googleapis.com/auth/yt-analytics.readonly"],
    "meta": ["pages_show_list", "pages_read_engagement", "pages_manage_posts",
             "business_management", "instagram_basic", "instagram_content_publish"],
    # video.upload = send to drafts; video.publish = direct post (needs TikTok's audit
    # for public posts).
    "tiktok": ["user.info.basic", "video.upload", "video.publish"],
}

KEYS = {"youtube": ("youtube_client_id", "youtube_client_secret"),
        "meta": ("meta_app_id", "meta_app_secret"),
        "tiktok": ("tiktok_client_key", "tiktok_client_secret")}

_pending: dict[str, dict] = {}
_lock = threading.Lock()


def redirect_uri(platform: str, port: int = 12000) -> str:
    return f"http://localhost:{port}/api/publish/oauth/{platform}/callback"


def app_keys(platform: str) -> tuple[str, str]:
    cid, csec = KEYS[platform]
    return get_secret(cid), get_secret(csec)


def has_app_keys(platform: str) -> bool:
    a, b = app_keys(platform)
    return bool(a and b)


def _remember(platform: str, **extra) -> str:
    state = pysecrets.token_urlsafe(24)
    with _lock:
        now = time.time()
        for k in [k for k, v in _pending.items() if now - v["t"] > 900]:
            _pending.pop(k, None)
        _pending[state] = {"platform": platform, "t": now, **extra}
    return state


def take_state(state: str, platform: str) -> dict:
    with _lock:
        data = _pending.pop(state or "", None)
    if not data or data["platform"] != platform or time.time() - data["t"] > 900:
        raise PlatformError("This sign-in link expired or was already used. Click Connect again.")
    return data


def authorize_url(platform: str, port: int = 12000) -> str:
    client_id, client_secret = app_keys(platform)
    if not (client_id and client_secret):
        raise PlatformError("Add this platform's app keys in Settings first.")
    redirect = redirect_uri(platform, port)
    if platform == "youtube":
        state = _remember(platform, redirect=redirect)
        q = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code",
             "scope": " ".join(SCOPES["youtube"]), "access_type": "offline",
             "prompt": "consent", "include_granted_scopes": "true", "state": state}
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)
    if platform == "meta":
        state = _remember(platform, redirect=redirect)
        q = {"client_id": client_id, "redirect_uri": redirect, "state": state,
             "response_type": "code"}
        config_id = get_secret("meta_config_id")
        if config_id:   # Facebook Login for Business uses a configuration instead of scopes
            q["config_id"] = config_id
        else:
            q["scope"] = ",".join(SCOPES["meta"])
        return f"https://www.facebook.com/{GRAPH}/dialog/oauth?" + urllib.parse.urlencode(q)
    if platform == "tiktok":
        # PKCE (TikTok's desktop flow uses a hex-encoded SHA-256 challenge).
        verifier = pysecrets.token_urlsafe(48)[:64]
        challenge = hashlib.sha256(verifier.encode()).hexdigest()
        state = _remember(platform, redirect=redirect, verifier=verifier)
        q = {"client_key": client_id, "redirect_uri": redirect, "state": state,
             "scope": ",".join(SCOPES["tiktok"]), "response_type": "code",
             "code_challenge": challenge, "code_challenge_method": "S256"}
        return "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode(q)
    raise PlatformError(f"Unknown platform {platform}")


# ---- Code exchange ----------------------------------------------------------------
def finish(platform: str, code: str, state: str) -> dict:
    pending = take_state(state, platform)
    client_id, client_secret = app_keys(platform)
    redirect = pending["redirect"]
    if platform == "youtube":
        tok = request("POST", "https://oauth2.googleapis.com/token", form={
            "code": code, "client_id": client_id, "client_secret": client_secret,
            "redirect_uri": redirect, "grant_type": "authorization_code"}).json() or {}
        if not tok.get("access_token"):
            raise PlatformError(f"Google did not return a token: {tok}")
        data = {"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token", ""),
                "expires_at": time.time() + int(tok.get("expires_in", 3600)) - 60}
        store.save("youtube", data)
        try:
            ch = request("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                         headers={"Authorization": f"Bearer {data['access_token']}"}).json() or {}
            items = ch.get("items") or []
            accounts = [{"id": i["id"], "name": i["snippet"]["title"], "type": "channel"} for i in items]
            store.update("youtube", accounts=accounts, name=accounts[0]["name"] if accounts else "")
        except (PlatformError, KeyError, TypeError) as exc:
            log.warning("could not read YouTube channel", extra={"error": str(exc)})
        return store.get("youtube")
    if platform == "meta":
        base = f"https://graph.facebook.com/{GRAPH}"
        tok = request("GET", f"{base}/oauth/access_token?" + urllib.parse.urlencode({
            "client_id": client_id, "client_secret": client_secret, "redirect_uri": redirect,
            "code": code})).json() or {}
        short = tok.get("access_token")
        if not short:
            raise PlatformError(f"Meta did not return a token: {tok}")
        long_tok = request("GET", f"{base}/oauth/access_token?" + urllib.parse.urlencode({
            "grant_type": "fb_exchange_token", "client_id": client_id,
            "client_secret": client_secret, "fb_exchange_token": short})).json() or {}
        user_token = long_tok.get("access_token", short)
        me = request("GET", f"{base}/me?fields=name&access_token={urllib.parse.quote(user_token)}").json() or {}
        pages = request("GET", f"{base}/me/accounts?fields=id,name,access_token,"
                        f"instagram_business_account{{id,username}}&limit=100&access_token="
                        f"{urllib.parse.quote(user_token)}").json() or {}
        page_list, accounts = [], []
        for pg in pages.get("data") or []:
            ig = pg.get("instagram_business_account") or {}
            page_list.append({"id": pg["id"], "name": pg.get("name", ""),
                              "token": pg.get("access_token", ""), "ig_id": ig.get("id", ""),
                              "ig_username": ig.get("username", "")})
            accounts.append({"id": pg["id"], "name": pg.get("name", ""), "type": "facebook_page"})
            if ig.get("id"):
                accounts.append({"id": ig["id"], "name": "@" + ig.get("username", ig["id"]),
                                 "type": "instagram_professional", "page_id": pg["id"]})
        store.save("meta", {"access_token": user_token, "name": me.get("name", ""),
                            "pages": page_list, "accounts": accounts})
        return store.get("meta")
    if platform == "tiktok":
        tok = request("POST", "https://open.tiktokapis.com/v2/oauth/token/", form={
            "client_key": client_id, "client_secret": client_secret, "code": code,
            "grant_type": "authorization_code", "redirect_uri": redirect,
            "code_verifier": pending.get("verifier", "")}).json() or {}
        if not tok.get("access_token"):
            raise PlatformError(f"TikTok did not return a token: {tok}")
        data = {"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token", ""),
                "open_id": tok.get("open_id", ""),
                "expires_at": time.time() + int(tok.get("expires_in", 86400)) - 60}
        store.save("tiktok", data)
        try:
            info = request("GET", "https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name",
                           headers={"Authorization": f"Bearer {data['access_token']}"}).json() or {}
            name = ((info.get("data") or {}).get("user") or {}).get("display_name", "")
            store.update("tiktok", name=name,
                         accounts=[{"id": data["open_id"], "name": name or "TikTok", "type": "tiktok"}])
        except PlatformError as exc:
            log.warning("could not read TikTok profile", extra={"error": str(exc)})
        return store.get("tiktok")
    raise PlatformError(f"Unknown platform {platform}")


def access_token(platform: str) -> str:
    """A valid access token, refreshed when it has expired."""
    c = store.get(platform)
    if not c.get("access_token"):
        raise PlatformError(f"{platform} is not connected. Click Connect in Settings.")
    if platform == "meta" or time.time() < float(c.get("expires_at") or 0):
        return c["access_token"]
    client_id, client_secret = app_keys(platform)
    if not c.get("refresh_token"):
        raise PlatformError(f"Your {platform} sign-in expired. Click Connect again.")
    if platform == "youtube":
        tok = request("POST", "https://oauth2.googleapis.com/token", form={
            "client_id": client_id, "client_secret": client_secret,
            "refresh_token": c["refresh_token"], "grant_type": "refresh_token"}).json() or {}
    else:
        tok = request("POST", "https://open.tiktokapis.com/v2/oauth/token/", form={
            "client_key": client_id, "client_secret": client_secret,
            "refresh_token": c["refresh_token"], "grant_type": "refresh_token"}).json() or {}
    if not tok.get("access_token"):
        raise PlatformError(f"Your {platform} sign-in expired. Click Connect again. ({tok})")
    store.update(platform, access_token=tok["access_token"],
                 refresh_token=tok.get("refresh_token", c["refresh_token"]),
                 expires_at=time.time() + int(tok.get("expires_in", 3600)) - 60)
    return tok["access_token"]

