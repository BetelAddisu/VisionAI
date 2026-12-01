"""Embedding providers.

The default local provider is a deterministic hashing-based bag-of-words
embedding: it maps tokens to vector dimensions via a stable hash and
normalises the result. This produces real vectors that capture lexical
overlap and runs fully offline with negligible memory — appropriate for the
target hardware. It is a genuine, replaceable embedding (swap in BGE Small
by changing the provider) and is NOT a mock: queries and documents are
embedded with the same function so cosine similarity reflects shared terms
and term importance.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from backend.ai.base import EmbeddingProvider, ProviderUnavailable
from backend.config import Settings, get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


class HashingEmbeddingProvider(EmbeddingProvider):
    """Deterministic hashed bag-of-words embedding with sublinear weighting."""

    def __init__(self, dimension: int = 256) -> None:
        self._dimension = dimension
        self._available = True

    @property
    def available(self) -> bool:
        return self._available

    @property
    def model_version(self) -> str:
        return "hashing-v1"

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self._dimension
            tokens = tokenize(text)
            if not tokens:
                vectors.append(vec)
                continue
            counts = Counter(tokens)
            for token, count in counts.items():
                # Stable hash to a dimension.
                h = hashlib.md5(token.encode("utf-8")).digest()
                idx = int.from_bytes(h[:4], "big") % self._dimension
                sign = 1.0 if (h[4] & 1) == 0 else -1.0
                # Sublinear term frequency weighting (log) scaled by sign.
                vec[idx] += sign * (1.0 + math.log(count))
            self._normalize(vec)
            vectors.append(vec)
        return vectors

    @staticmethod
    def _normalize(vec: list[float]) -> None:
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            for i in range(len(vec)):
                vec[i] /= norm


class NoneEmbeddingProvider(EmbeddingProvider):
    @property
    def available(self) -> bool:
        return False

    @property
    def model_version(self) -> str:
        return "none"

    @property
    def dimension(self) -> int:
        return 0

    def embed(self, text: str) -> list[float]:
        raise ProviderUnavailable("No embedding provider configured")

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        raise ProviderUnavailable("No embedding provider configured")


class MiniLMEmbeddingProvider(EmbeddingProvider):
    """Offline sentence embeddings (all-MiniLM-L6-v2, quantized ONNX, ~23 MB).

    Understands meaning, so "car" finds "vehicle". Downloaded once from
    Hugging Face into ``<models_dir>/minilm``. Falls back to word hashing if
    the model cannot be loaded (e.g. first run without internet).
    """

    REPO = "Xenova/all-MiniLM-L6-v2"
    FILES = ("onnx/model_quantized.onnx", "tokenizer.json")

    def __init__(self, models_dir: str, fallback: EmbeddingProvider | None = None) -> None:
        import threading
        from pathlib import Path
        self.dir = Path(models_dir) / "minilm"
        self.fallback = fallback
        self._session = None
        self._tokenizer = None
        self._failed = False
        self._lock = threading.Lock()

    def _load(self) -> bool:
        if self._session is not None:
            return True
        if self._failed:
            return False
        with self._lock:
            if self._session is not None:
                return True
            try:
                if not all((self.dir / f).exists() for f in self.FILES):
                    from huggingface_hub import hf_hub_download
                    for f in self.FILES:
                        hf_hub_download(self.REPO, f, local_dir=str(self.dir))
                import onnxruntime as ort
                from tokenizers import Tokenizer
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                self._session = ort.InferenceSession(
                    str(self.dir / self.FILES[0]), opts, providers=["CPUExecutionProvider"])
                tok = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
                tok.enable_truncation(max_length=256)
                tok.enable_padding()
                self._tokenizer = tok
                return True
            except Exception as exc:  # noqa: BLE001
                from backend.logging import get_logger
                get_logger("embeddings").warning(
                    "MiniLM unavailable, using word hashing", extra={"error": str(exc)})
                self._failed = True
                return False

    @property
    def available(self) -> bool:
        return True if self.fallback is not None else self._load()

    @property
    def model_version(self) -> str:
        if self._load():
            return "minilm-l6-v2"
        return self.fallback.model_version if self.fallback else "none"

    @property
    def dimension(self) -> int:
        return 384 if self._load() else (self.fallback.dimension if self.fallback else 0)

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self._load():
            if self.fallback is None:
                raise ProviderUnavailable("MiniLM model not available")
            return self.fallback.embed_many(texts)
        import numpy as np
        out: list[list[float]] = []
        for i in range(0, len(texts), 32):
            enc = self._tokenizer.encode_batch(texts[i:i + 32])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            hidden = self._session.run(None, {
                "input_ids": ids, "attention_mask": mask,
                "token_type_ids": np.zeros_like(ids)})[0]
            m = mask[..., None].astype(np.float32)
            vec = (hidden * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
            vec /= np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-9)
            out.extend(vec.astype(np.float32).tolist())
        return out


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    settings = settings or get_settings()
    cfg = settings.models.embeddings
    provider = (cfg.provider or "none").lower()
    if provider in ("auto", "minilm"):
        return _shared_minilm(str(settings.models_path), cfg.dimension or 256)
    if provider in ("local", "hashing"):
        return HashingEmbeddingProvider(dimension=cfg.dimension or 256)
    return NoneEmbeddingProvider()


_minilm_cache: dict[str, MiniLMEmbeddingProvider] = {}


def _shared_minilm(models_dir: str, hash_dim: int) -> MiniLMEmbeddingProvider:
    if models_dir not in _minilm_cache:
        _minilm_cache[models_dir] = MiniLMEmbeddingProvider(
            models_dir, fallback=HashingEmbeddingProvider(dimension=hash_dim))
    return _minilm_cache[models_dir]
