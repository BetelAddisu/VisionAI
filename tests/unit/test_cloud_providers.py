"""Cloud providers (Gemini, Groq) and key storage, with the network mocked."""
from __future__ import annotations

import io
import wave

from backend.ai.gemini import GeminiClient, extract_json
from backend.ai.speech.provider import GroqSpeechProvider, get_speech_provider
from backend.ai.vision.provider import GeminiVisionProvider, get_vision_provider
from backend.config import secrets


def test_extract_json_handles_fences():
    assert extract_json('```json\n[{"a": 1}]\n```') == [{"a": 1}]
    assert extract_json('{"b": 2}') == {"b": 2}


def test_gemini_vision_parses_batch(monkeypatch, tmp_path):
    import cv2
    import numpy as np
    paths = []
    for i in range(3):
        p = tmp_path / f"{i}.jpg"
        cv2.imwrite(str(p), np.zeros((20, 20, 3), dtype=np.uint8))
        paths.append(str(p))
    client = GeminiClient("fake-key")
    sent = {}

    def fake_generate_json(prompt, images=None, **kw):
        sent["images"] = len(images)
        return [{"index": 2, "description": "a dog on a beach", "tags": ["dog", "beach"],
                 "shot_type": "wide", "broll_score": 0.9, "people": 0},
                {"index": 1, "description": "city at night", "tags": "city, night"}]
    monkeypatch.setattr(client, "generate_json", fake_generate_json)
    out = GeminiVisionProvider(client).describe_frames(paths)
    assert sent["images"] == 3
    assert out[0].description == "city at night" and out[0].objects == ["city", "night"]
    assert out[1].description == "a dog on a beach" and out[1].broll_score == 0.9
    assert out[2].description == ""  # missing answer is not invented


def test_secrets_roundtrip_and_status(tmp_settings, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert secrets.get_secret("gemini", tmp_settings) == ""
    secrets.set_secret("gemini", "abc123", tmp_settings)
    assert secrets.get_secret("gemini", tmp_settings) == "abc123"
    status = secrets.secret_status(tmp_settings)
    assert status["gemini"]["set"] and "abc123" not in str(status)
    secrets.set_secret("gemini", "", tmp_settings)
    assert secrets.get_secret("gemini", tmp_settings) == ""


def test_provider_selection_auto(tmp_settings, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    tmp_settings.models.vision.provider = "auto"
    assert get_vision_provider(tmp_settings).model_version == "clip-vit-b32-tags"
    secrets.set_secret("gemini", "k", tmp_settings)
    assert get_vision_provider(tmp_settings).model_version.startswith("gemini:")
    tmp_settings.models.speech.provider = "auto"
    assert get_speech_provider(tmp_settings).model_version.startswith("faster-whisper")
    secrets.set_secret("groq", "k", tmp_settings)
    assert get_speech_provider(tmp_settings).model_version == "groq:whisper-large-v3"


def _wav(seconds: int, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * rate * seconds)
    return buf.getvalue()


def test_groq_chunks_and_offsets(monkeypatch, tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(_wav(25))
    calls = []

    def fake_post(url, fields, file_field, filename, data, ctype, headers=None, **kw):
        calls.append(len(data))
        return {"language": "en", "segments": [{"start": 1.0, "end": 2.0, "text": "hi"}]}
    monkeypatch.setattr("backend.ai.http.post_multipart", fake_post)
    provider = GroqSpeechProvider("key")
    provider.CHUNK_SECONDS = 10
    segs = provider.transcribe(str(audio))
    assert len(calls) == 3  # 25 s in 10 s chunks
    assert [s.start for s in segs] == [1.0, 11.0, 21.0]
    assert all(c < 25 * 1024 * 1024 for c in calls)


def test_groq_failure_uses_local_fallback(monkeypatch, tmp_path):
    from backend.ai.base import SpeechProvider, TranscriptSegment
    audio = tmp_path / "a.wav"
    audio.write_bytes(_wav(1))

    class Local(SpeechProvider):
        available = True
        model_version = "local"

        def transcribe(self, path):
            return [TranscriptSegment(0, 1, "local text")]

    def boom(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr("backend.ai.http.post_multipart", boom)
    segs = GroqSpeechProvider("key", fallback=Local()).transcribe(str(audio))
    assert segs[0].text == "local text"
