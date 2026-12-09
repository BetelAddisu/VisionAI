"""Shared types for posting."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# What each destination offers. The first option is the default.
VISIBILITY = {
    "youtube": ["private", "unlisted", "public"],
    "youtube_shorts": ["private", "unlisted", "public"],
    "tiktok": ["drafts", "only_me", "friends", "public"],
    "facebook": ["draft", "public"],
    "instagram": ["public"],
}
LABELS = {
    "private": "Private (only you)", "unlisted": "Unlisted (anyone with the link)",
    "public": "Public", "drafts": "Send to TikTok drafts (finish in the app)",
    "only_me": "Only me", "friends": "Friends", "draft": "Draft (not visible yet)",
}


@dataclass
class PostRequest:
    destination: str                 # youtube | youtube_shorts | tiktok | instagram | facebook
    file_path: str
    visibility: str = ""
    account_id: str = ""             # channel / page / IG account id ("" = the connected one)
    title: str = ""
    caption: str = ""                # description / caption (hashtags included)
    tags: list[str] = field(default_factory=list)
    thumbnail_path: str = ""
    mode: str = "api"                # api | assisted (personal accounts: open upload page)
    publish_at: str = ""             # YouTube only: UTC ISO time YouTube makes it public

    def __post_init__(self):
        opts = VISIBILITY.get(self.destination, [])
        if self.visibility not in opts:
            self.visibility = opts[0] if opts else ""


@dataclass
class PostResult:
    status: str                      # published | private | unlisted | draft | sent_to_drafts | assisted
    message: str = ""
    url: str = ""
    remote_id: str = ""
    visibility_requested: str = ""
    visibility_actual: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
