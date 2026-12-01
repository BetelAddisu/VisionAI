"""Google Gemini API client (free tier via a key from aistudio.google.com).

Used for: describing B-roll keyframes (vision), the planner/virality/title
assistant (LLM), and reading inspiration thumbnails. Stdlib HTTP only.

The default model is the ``gemini-flash-latest`` alias, which Google points
at its current Flash model; it can be changed in config (``models.*.model``).
"""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from backend.ai.base import LLMProvider, LLMResponse, ProviderUnavailable
from backend.ai.http import post_json
from backend.logging import get_logger
from backend.utils.imageio import uimread, uimwrite  # noqa: F401

log = get_logger("gemini")

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-flash-latest"


def _image_part(path: str | Path, max_width: int = 512) -> dict:
    """JPEG-encode an image (downscaled to save free-tier tokens)."""
    import cv2
    img = uimread(str(path))
    if img is None:
        raise ValueError(f"Cannot read image: {path}")
    h, w = img.shape[:2]
    if w > max_width:
        img = cv2.resize(img, (max_width, int(h * max_width / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError(f"Cannot encode image: {path}")
    return {"inline_data": {"mime_type": "image/jpeg",
                            "data": base64.b64encode(buf.tobytes()).decode("ascii")}}


def extract_json(text: str):
    """Parse JSON from a model reply, tolerating ```json fences."""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


# After a free-tier "quota used up" answer, skip Gemini for a while instead of
# waiting through retries again for every video (key -> time when to retry).
_QUOTA_COOLDOWN_SECONDS = 15 * 60
_quota_blocked_until: dict[str, float] = {}


class GeminiClient:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, timeout: float = 120.0) -> None:
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.timeout = timeout

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def generate(self, prompt: str, *, images: list[str | Path] | None = None,
                 system: str = "", json_mode: bool = False, temperature: float = 0.3,
                 max_tokens: int = 4096, image_width: int = 512,
                 extra_parts: list[dict] | None = None) -> str:
        """``extra_parts`` are raw Gemini parts, e.g. a public YouTube link:
        {"file_data": {"file_uri": "https://www.youtube.com/watch?v=..."}}."""
        if not self.api_key:
            raise ProviderUnavailable("No Gemini API key configured")
        import time

        from backend.ai.http import QuotaExceeded
        if _quota_blocked_until.get(self.api_key, 0) > time.time():
            raise QuotaExceeded("Gemini free-tier limit reached recently; using offline models for now")
        parts: list[dict] = list(extra_parts or [])
        for i, img in enumerate(images or []):
            parts.append({"text": f"Image {i + 1}:"})
            parts.append(_image_part(img, image_width))
        parts.append({"text": prompt})
        payload: dict = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            data = post_json(f"{API_BASE}/{self.model}:generateContent", payload,
                             {"x-goog-api-key": self.api_key}, timeout=self.timeout)
        except QuotaExceeded:
            _quota_blocked_until[self.api_key] = time.time() + _QUOTA_COOLDOWN_SECONDS
            raise
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no answer")
            raise RuntimeError(f"Gemini returned no answer ({reason})")
        texts = [p.get("text", "") for p in candidates[0].get("content", {}).get("parts", [])]
        return "".join(texts)

    def generate_json(self, prompt: str, **kwargs):
        return extract_json(self.generate(prompt, json_mode=True, **kwargs))


class GeminiLLMProvider(LLMProvider):
    """LLMProvider adapter so the planner can use Gemini."""

    def __init__(self, client: GeminiClient) -> None:
        self.client = client

    @property
    def available(self) -> bool:
        return self.client.available

    @property
    def model_version(self) -> str:
        return f"gemini:{self.client.model}"

    def generate(self, system_prompt: str, user_prompt: str,
                 *, max_tokens: int = 2048, temperature: float = 0.3) -> LLMResponse:
        try:
            text = self.client.generate(user_prompt, system=system_prompt,
                                        max_tokens=max_tokens, temperature=temperature,
                                        json_mode="JSON" in system_prompt)
            return LLMResponse(text=text)
        except ProviderUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("gemini generate failed", extra={"error": str(exc)})
            return LLMResponse(text="", valid=False, error=str(exc))
