"""Platform rules: one place that describes each target platform.

Used by the planner (length, pacing, hook), the renderer (frame size), the
virality checks and the UI. Length limits change over time — values marked
"verify" were correct to our knowledge in late 2026; check the platform's
help pages if an upload is rejected.
"""
from __future__ import annotations

PLATFORM_PROFILES: dict[str, dict] = {
    "youtube": {
        "label": "YouTube (long video)",
        "aspect": "16:9", "width": 1920, "height": 1080,
        "focus": ["storytelling", "retention", "chapters", "pacing"],
        "subtitle_style": "youtube",
        "default_length": "8 minutes",
        "sweet_spot": (480, 900),          # 8-15 min keeps mid-roll ads + retention
        "max_seconds": 12 * 3600,
        "hook_seconds": 30,                # viewers decide in the first ~30 s
        "shot_change": (4.0, 10.0),
        "title_max": 100, "title_ideal": 60,
        "hashtags": (0, 3),
    },
    "youtube_shorts": {
        "label": "YouTube Shorts",
        "aspect": "9:16", "width": 1080, "height": 1920,
        "focus": ["immediate_hook", "fast_pacing", "subtitles", "loop"],
        "subtitle_style": "shorts",
        "default_length": "30s",
        "sweet_spot": (20, 45),
        "max_seconds": 180,                # verify: 3 min since Oct 2024
        "hook_seconds": 2,
        "shot_change": (1.5, 3.5),
        "title_max": 100, "title_ideal": 40,
        "hashtags": (1, 3),
    },
    "instagram_reels": {
        "label": "Instagram Reels",
        "aspect": "9:16", "width": 1080, "height": 1920,
        "focus": ["immediate_hook", "aesthetic", "subtitles", "trending_audio"],
        "subtitle_style": "shorts",
        "default_length": "20s",
        "sweet_spot": (7, 30),
        "max_seconds": 180,                # verify: 3 min since Jan 2025
        "hook_seconds": 2,
        "shot_change": (1.0, 3.0),
        "title_max": 2200, "title_ideal": 125,   # caption
        "hashtags": (3, 5),
    },
    "tiktok": {
        "label": "TikTok",
        "aspect": "9:16", "width": 1080, "height": 1920,
        "focus": ["immediate_hook", "fast_pacing", "subtitles", "visual_changes"],
        "subtitle_style": "shorts",
        "default_length": "25s",
        "sweet_spot": (15, 45),
        "max_seconds": 600,                # verify: 10 min in-app
        "hook_seconds": 2,
        "shot_change": (1.0, 3.0),
        "title_max": 4000, "title_ideal": 100,   # caption
        "hashtags": (3, 5),
    },
}

ALIASES = {
    "shorts": "youtube_shorts", "yt_shorts": "youtube_shorts", "youtube-shorts": "youtube_shorts",
    "reels": "instagram_reels", "instagram": "instagram_reels", "ig": "instagram_reels",
    "tik_tok": "tiktok", "tik-tok": "tiktok", "yt": "youtube",
}

# Kept for backwards compatibility with earlier configs.
PLATFORM_PROFILES["linkedin"] = {
    **PLATFORM_PROFILES["youtube"], "label": "LinkedIn",
    "focus": ["professional_storytelling", "credibility", "clear_message"],
    "subtitle_style": "clean", "default_length": "90s", "sweet_spot": (30, 120),
    "hook_seconds": 5, "max_seconds": 600, "hashtags": (1, 3),
}
PLATFORM_PROFILES["default"] = {
    **PLATFORM_PROFILES["youtube"], "label": "Other",
    "focus": ["clear_message", "pacing"], "subtitle_style": "clean",
    "default_length": "medium",
}


def normalize_platform(platform: str | None) -> str:
    key = (platform or "youtube").strip().lower().replace(" ", "_")
    key = ALIASES.get(key, key)
    return key if key in PLATFORM_PROFILES else "default"


def profile_for(platform: str) -> dict:
    return PLATFORM_PROFILES[normalize_platform(platform)]


def is_vertical(platform: str) -> bool:
    return profile_for(platform)["aspect"] == "9:16"


def public_platforms() -> list[dict]:
    """Platforms offered in the UI."""
    keys = ["youtube", "youtube_shorts", "instagram_reels", "tiktok"]
    return [{"id": k, **{f: PLATFORM_PROFILES[k][f] for f in
                         ("label", "aspect", "default_length", "sweet_spot", "max_seconds")}}
            for k in keys]
