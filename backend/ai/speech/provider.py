"""Local speech transcription via faster-whisper.

The model is loaded lazily on first use and released after use to respect
the RAM constraint (never keep multiple large models loaded). Model choice
is configurable (tiny/base/small/medium).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.ai.base import ProviderUnavailable, SpeechProvider, TranscriptSegment
from backend.config import Settings, get_settings
from backend.logging import get_logger

log = get_logger("speech")

# Whisper copies the style of its prompt; a disfluent prompt makes it keep "um"/"uh"
# (it usually cleans them away), which the clean-up feature needs.
FILLER_PROMPT = "Umm, so, uh, let me think... Hmm, okay, I mean, uh, here's the thing."


def words_in(segment_start: float, segment_end: float, words: list[dict]) -> list[dict]:
    """The words (from a flat list of {"w","s","e"}) that belong to a segment."""
    out = []
    for w in words:
        mid = (w["s"] + w["e"]) / 2
        if segment_start - 0.05 <= mid <= segment_end + 0.05:
            out.append(w)
    return out


def assign_words(spans: list[tuple[float, float]], words: list[dict]) -> list[list[dict]]:
    """Give every word to exactly one segment: the one containing its middle, else
    the nearest (so a word on a boundary isn't doubled and one in a gap isn't lost)."""
    out: list[list[dict]] = [[] for _ in spans]
    if not spans:
        return out
    for w in words:
        mid = (w["s"] + w["e"]) / 2
        best = min(range(len(spans)), key=lambda i: (
            0.0 if spans[i][0] <= mid < spans[i][1] else min(abs(mid - spans[i][0]), abs(mid - spans[i][1])), i))
        out[best].append(w)
    return out


class LocalWhisperProvider(SpeechProvider):
    """Wraps faster-whisper. Models download on first use (HuggingFace cache)."""

    def __init__(self, model: str = "small", device: str = "cpu",
                 compute_type: str = "int8", download_root: str | None = None,
                 keep_fillers: bool = True) -> None:
        self._download_root = download_root
        self._keep_fillers = keep_fillers
        self._model_name = model
        self._device = device
        self._compute_type = compute_type
        self._model: Any | None = None
        self._available: bool | None = None

    @property
    def available(self) -> bool:
        if self._available is None:
            try:
                import faster_whisper  # noqa: F401
                self._available = True
            except ImportError:
                self._available = False
        return self._available

    @property
    def model_version(self) -> str:
        return f"faster-whisper:{self._model_name}"

    def _load(self) -> Any:
        if not self.available:
            raise ProviderUnavailable("faster-whisper is not installed")
        if self._model is None:
            from faster_whisper import WhisperModel
            log.info("loading whisper model", extra={
                "action": "load_model", "status": "start", "model": self._model_name})
            self._model = WhisperModel(
                self._model_name, device=self._device, compute_type=self._compute_type,
                download_root=self._download_root)
            log.info("whisper model loaded", extra={
                "action": "load_model", "status": "done", "model": self._model_name})
        return self._model

    def unload(self) -> None:
        if self._model is not None:
            self._model = None
            log.info("whisper model unloaded", extra={"action": "unload_model"})

    def transcribe(self, audio_path: str) -> list[TranscriptSegment]:
        if not Path(audio_path).exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        model = self._load()
        try:
            # Pass decoded samples instead of a path: faster-whisper's own file
            # decoder breaks with newer PyAV versions ("metadata_errors").
            # Long recordings are processed in 15-minute pieces to keep memory low.
            segments: list[TranscriptSegment] = []
            chunks = iter_wav_16k(audio_path)
            if chunks is None:
                chunks = [(0.0, audio_path)]
            for offset, audio in chunks:
                segments_iter, info = model.transcribe(
                    audio, beam_size=5, vad_filter=True, word_timestamps=True,
                    initial_prompt=FILLER_PROMPT if self._keep_fillers else None)
                language = info.language if hasattr(info, "language") else ""
                for seg in segments_iter:
                    text = (seg.text or "").strip()
                    if not text:
                        continue
                    words = [{"w": (w.word or "").strip(), "s": round(float(w.start) + offset, 3),
                              "e": round(float(w.end) + offset, 3)}
                             for w in (getattr(seg, "words", None) or []) if (w.word or "").strip()]
                    segments.append(TranscriptSegment(
                        start=float(seg.start) + offset, end=float(seg.end) + offset,
                        text=text, confidence=float(getattr(seg, "avg_logprob", 0)),
                        language=language, words=words,
                    ))
            return segments
        except Exception as exc:  # noqa: BLE001
            # A real failure: surface it (retry / failed), never hide it as "skipped".
            raise RuntimeError(f"transcription failed: {exc}") from exc


def iter_wav_16k(path: str, chunk_seconds: int = 900):
    """Yield (offset_seconds, float32 samples) pieces of a 16 kHz mono 16-bit
    WAV. Returns None for any other format."""
    import wave

    import numpy as np
    try:
        w = wave.open(str(path), "rb")
    except (wave.Error, EOFError, OSError):
        return None
    if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
        w.close()
        return None

    def _gen():
        try:
            offset = 0
            while True:
                data = w.readframes(16000 * chunk_seconds)
                if not data:
                    break
                yield offset / 16000.0, np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                offset += len(data) // 2
        finally:
            w.close()
    return _gen()


def load_wav_16k(path: str):
    """Read a 16 kHz mono 16-bit PCM WAV (what the audio stage writes) into
    float32 samples. Returns None for anything else."""
    import wave

    import numpy as np
    try:
        with wave.open(str(path), "rb") as w:
            if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
                return None
            data = w.readframes(w.getnframes())
    except (wave.Error, EOFError, OSError):
        return None
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


class NoneSpeechProvider(SpeechProvider):
    """No-op provider used when speech is unconfigured."""

    @property
    def available(self) -> bool:
        return False

    @property
    def model_version(self) -> str:
        return "none"

    def transcribe(self, audio_path: str) -> list[TranscriptSegment]:
        raise ProviderUnavailable("No speech provider configured")


class GroqSpeechProvider(SpeechProvider):
    """Whisper large-v3 on Groq's free tier (fast, accurate, no local CPU).

    The free tier caps uploads at 25 MB, so the 16 kHz WAV is split into
    10-minute chunks (~19 MB each) and timestamps are offset back. If Groq
    fails (quota, network) and a local fallback is given, it is used instead.
    """

    URL = "https://api.groq.com/openai/v1/audio/transcriptions"
    CHUNK_SECONDS = 600

    def __init__(self, api_key: str, model: str = "whisper-large-v3",
                 fallback: SpeechProvider | None = None, keep_fillers: bool = True) -> None:
        self.api_key = api_key
        self.keep_fillers = keep_fillers
        self.model = model or "whisper-large-v3"
        self.fallback = fallback

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    @property
    def model_version(self) -> str:
        return f"groq:{self.model}"

    def unload(self) -> None:
        if self.fallback is not None and hasattr(self.fallback, "unload"):
            self.fallback.unload()

    def transcribe(self, audio_path: str) -> list[TranscriptSegment]:
        if not Path(audio_path).exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        try:
            return self._transcribe_groq(audio_path)
        except Exception as exc:  # noqa: BLE001
            if self.fallback is not None and self.fallback.available:
                log.warning("groq transcription failed; using local whisper", extra={
                    "error": str(exc)})
                return self.fallback.transcribe(audio_path)
            raise RuntimeError(f"Groq transcription failed: {exc}") from exc

    def _chunks(self, audio_path: str):
        import io
        import wave
        with wave.open(str(audio_path), "rb") as w:
            rate, frames_total = w.getframerate(), w.getnframes()
            per_chunk = rate * self.CHUNK_SECONDS
            offset = 0
            while offset < frames_total:
                data = w.readframes(per_chunk)
                buf = io.BytesIO()
                with wave.open(buf, "wb") as out:
                    out.setnchannels(w.getnchannels())
                    out.setsampwidth(w.getsampwidth())
                    out.setframerate(rate)
                    out.writeframes(data)
                yield offset / rate, buf.getvalue()
                offset += per_chunk

    def _transcribe_groq(self, audio_path: str) -> list[TranscriptSegment]:
        from backend.ai.http import post_multipart
        segments: list[TranscriptSegment] = []
        for start_offset, wav_bytes in self._chunks(audio_path):
            fields = {"model": self.model, "response_format": "verbose_json",
                      "temperature": "0", "timestamp_granularities[]": ["segment", "word"]}
            if self.keep_fillers:
                fields["prompt"] = FILLER_PROMPT
            data = post_multipart(
                self.URL, fields,
                "file", "audio.wav", wav_bytes, "audio/wav",
                {"Authorization": f"Bearer {self.api_key}"})
            language = data.get("language", "")
            all_words = [{"w": (w.get("word") or "").strip(),
                          "s": round(float(w.get("start", 0)) + start_offset, 3),
                          "e": round(float(w.get("end", 0)) + start_offset, 3)}
                         for w in data.get("words") or [] if (w.get("word") or "").strip()]
            segs = [s for s in data.get("segments") or [] if (s.get("text") or "").strip()]
            spans = [(float(s.get("start", 0)) + start_offset, float(s.get("end", 0)) + start_offset)
                     for s in segs]
            for seg, (s_start, s_end), seg_words in zip(segs, spans, assign_words(spans, all_words)):
                segments.append(TranscriptSegment(
                    start=s_start, end=s_end, text=(seg.get("text") or "").strip(),
                    confidence=float(seg.get("avg_logprob", 0) or 0), language=language,
                    words=seg_words))
        return segments


def get_speech_provider(settings: Settings | None = None) -> SpeechProvider:
    settings = settings or get_settings()
    cfg = settings.models.speech
    provider = (cfg.provider or "none").lower()
    local = None
    if provider in ("local", "auto", "groq"):
        local = LocalWhisperProvider(
            model=cfg.model if cfg.model and not cfg.model.startswith("whisper-large") else "small",
            device=cfg.device, compute_type=cfg.compute_type,
            download_root=str(Path(settings.models_path) / "whisper"),
            keep_fillers=cfg.keep_fillers)
    if provider in ("auto", "groq"):
        from backend.config.secrets import get_secret
        key = get_secret("groq", settings)
        if key:
            model = cfg.model if cfg.model.startswith("whisper-large") else "whisper-large-v3"
            return GroqSpeechProvider(key, model, fallback=local, keep_fillers=cfg.keep_fillers)
        if provider == "groq":
            return NoneSpeechProvider()
    if local is not None:
        return local
    return NoneSpeechProvider()
