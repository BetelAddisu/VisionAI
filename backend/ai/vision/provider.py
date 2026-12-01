"""Vision providers: describe keyframes so footage without speech is searchable.

* ``gemini`` — Google Gemini (free API key). Rich descriptions; keyframes are
  sent in batches to stay inside free-tier limits. Frames leave the computer.
* ``local`` — offline CLIP zero-shot tags (setting, subject, shot, mood).
  Nothing leaves the computer; descriptions are simpler.
* ``auto`` (default) — gemini when a key is set, otherwise local.
* ``none`` — no visual descriptions.
"""
from __future__ import annotations

from pathlib import Path

from backend.ai.base import ProviderUnavailable, VisionDescription, VisionProvider
from backend.config import Settings, get_settings
from backend.logging import get_logger

log = get_logger("vision")

GEMINI_VISION_PROMPT = """You are cataloguing video footage for an editor.
Each image above is a keyframe from a different shot. For EACH image return one
JSON object, in order, inside a JSON array:
{"index": <image number>,
 "description": "<one factual sentence: what is visible and happening>",
 "tags": ["<5-12 short search keywords: objects, people, place, action, colours>"],
 "setting": "<place, e.g. city street / office / beach>",
 "shot_type": "<wide | medium | close-up | aerial | screen | graphic>",
 "lighting": "<day | night | golden hour | indoor | studio>",
 "mood": "<one or two words>",
 "people": <number of people visible, 0 if none>,
 "broll_score": <0.0-1.0, how useful as B-roll / cutaway footage>}
Only describe what is visible. Do not guess names, brands or locations you cannot see.
Return only the JSON array."""


class NoneVisionProvider(VisionProvider):
    @property
    def available(self) -> bool:
        return False

    @property
    def model_version(self) -> str:
        return "none"

    def describe_frame(self, image_path: str) -> VisionDescription:
        raise ProviderUnavailable("No vision provider configured")

    def describe_frames(self, image_paths: list[str]) -> list[VisionDescription]:
        raise ProviderUnavailable("No vision provider configured")


class GeminiVisionProvider(VisionProvider):
    batch_size = 8

    def __init__(self, client) -> None:
        self.client = client

    @property
    def available(self) -> bool:
        return self.client.available

    @property
    def model_version(self) -> str:
        return f"gemini:{self.client.model}"

    def describe_frame(self, image_path: str) -> VisionDescription:
        return self.describe_frames([image_path])[0]

    def describe_frames(self, image_paths: list[str]) -> list[VisionDescription]:
        out: list[VisionDescription] = []
        for i in range(0, len(image_paths), self.batch_size):
            batch = image_paths[i:i + self.batch_size]
            data = self.client.generate_json(GEMINI_VISION_PROMPT, images=batch,
                                             temperature=0.1)
            if isinstance(data, dict):
                data = data.get("items") or data.get("images") or [data]
            items = [x for x in (data if isinstance(data, list) else []) if isinstance(x, dict)]
            indices = [int(x["index"]) if str(x.get("index", "")).isdigit() else None for x in items]
            if None in indices or len(set(indices)) != len(indices):
                indices = list(range(1, len(items) + 1))   # trust the order instead
            elif sorted(indices) == list(range(len(items))):
                indices = [i + 1 for i in indices]           # model counted from 0
            by_index = dict(zip(indices, items))
            for j in range(len(batch)):
                out.append(_from_dict(by_index.get(j + 1, {}), self.model_version))
        return out


def _from_dict(item: dict, source: str) -> VisionDescription:
    tags = item.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    try:
        broll = float(item.get("broll_score", 0.5))
    except (TypeError, ValueError):
        broll = 0.5
    try:
        people = int(item.get("people", 0))
    except (TypeError, ValueError):
        people = 0
    return VisionDescription(
        description=str(item.get("description", "")).strip(),
        objects=[str(t).strip().lower() for t in tags if str(t).strip()][:15],
        shot_type=str(item.get("shot_type", "")),
        lighting=str(item.get("lighting", "")),
        setting=str(item.get("setting", "")),
        mood=str(item.get("mood", "")),
        people=people,
        broll_score=max(0.0, min(1.0, broll)),
        source=source,
    )


class ClipVisionProvider(VisionProvider):
    """Offline zero-shot tags from CLIP. Also exposes the image embeddings."""

    def __init__(self, clip) -> None:
        self.clip = clip

    @property
    def available(self) -> bool:
        return self.clip.available

    @property
    def model_version(self) -> str:
        return "clip-vit-b32-tags"

    def describe_frame(self, image_path: str) -> VisionDescription:
        return self.describe_frames([image_path])[0]

    def describe_frames(self, image_paths: list[str], vectors=None) -> list[VisionDescription]:
        if vectors is None:
            vectors = self.clip.embed_images(image_paths)
        results = []
        for tags in self.clip.tag_images(vectors):
            def best(group: str, min_p: float = 0.0) -> list[str]:
                return [label for label, p in tags.get(group, []) if p >= min_p]
            # Only confident tags become words, so wrong guesses don't create
            # false keyword matches (CLIP vectors still power visual search).
            setting = best("setting", 0.25)[:1]
            subject = best("subject", 0.2)[:2]
            shot = best("shot")[:1]
            time_of_day = best("time")[:1]
            mood = best("mood")[:1]
            parts = subject + setting
            if not parts:
                results.append(VisionDescription(description="", objects=[],
                                                 source=self.model_version))
                continue
            description = ", ".join(parts)
            extra = [x for x in (shot + time_of_day + mood) if x]
            if extra:
                description += " (" + ", ".join(extra) + ")"
            words = set()
            for phrase in subject + setting + shot + time_of_day + mood:
                for w in phrase.replace("-", " ").split():
                    if len(w) > 2 and w not in {"the", "and", "with", "shot", "photo"}:
                        words.add(w.lower())
            people = 1 if any("person" in s or "people" in s or "child" in s for s in subject) else 0
            results.append(VisionDescription(
                description=description, objects=sorted(words),
                shot_type=shot[0].replace("a ", "").replace(" shot", "") if shot else "",
                lighting=time_of_day[0] if time_of_day else "",
                setting=setting[0] if setting else "", mood=mood[0] if mood else "",
                people=people,
                broll_score=0.3 if any("talking" in s for s in subject) else 0.7,
                source=self.model_version))
        return results


def get_vision_provider(settings: Settings | None = None) -> VisionProvider:
    settings = settings or get_settings()
    cfg = settings.models.vision
    provider = (cfg.provider or "none").lower()
    if provider == "none":
        return NoneVisionProvider()
    from backend.ai.clip_model import get_clip_model
    from backend.ai.gemini import GeminiClient
    from backend.config.secrets import get_secret
    if provider in ("gemini", "auto"):
        key = get_secret("gemini", settings)
        model = cfg.model if cfg.model.startswith("gemini") else ""
        if key:
            return GeminiVisionProvider(GeminiClient(key, model))
        if provider == "gemini":
            return NoneVisionProvider()
    if provider in ("local", "clip", "auto"):
        return ClipVisionProvider(get_clip_model(Path(settings.models_path)))
    return NoneVisionProvider()
