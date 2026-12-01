"""Offline image understanding with a small CLIP model (ONNX, CPU).

CLIP maps images and text into the same vector space, which gives us two
things without any internet connection after the first download:

* text -> image search ("sunset over the city" finds matching B-roll), and
* zero-shot tags for each keyframe (setting, subject, shot type, mood), used
  as an offline description when no cloud vision provider is configured.

Model: ``Xenova/clip-vit-base-patch32`` quantized ONNX (~155 MB in total),
downloaded once from Hugging Face into ``<models_dir>/clip``. Runtime deps
(onnxruntime, tokenizers, huggingface_hub) already ship with faster-whisper.
"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from backend.ai.base import ProviderUnavailable
from backend.logging import get_logger
from backend.utils.imageio import uimread, uimwrite  # noqa: F401

log = get_logger("clip")

CLIP_REPO = "Xenova/clip-vit-base-patch32"
CLIP_FILES = (
    "onnx/vision_model_quantized.onnx",
    "onnx/text_model_quantized.onnx",
    "tokenizer.json",
)
_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
_EOT = 49407
_MAX_TOKENS = 77

# Zero-shot vocabulary, grouped. Each group contributes its best label(s) to
# the offline description. Kept short so tagging stays fast on a weak CPU.
TAG_GROUPS: dict[str, list[str]] = {
    "setting": [
        "a city street", "a city skyline", "an office", "a home interior", "a kitchen",
        "a classroom", "a shop or market", "a restaurant or cafe", "a beach", "the ocean",
        "a forest", "mountains", "a desert", "a park", "a farm or field", "a road with cars",
        "a stage or concert", "a sports field", "a gym", "a studio with lights",
        "a church or temple", "an airport or airplane", "a construction site", "a river or lake",
        "the sky with clouds", "a screen recording of a computer", "a graphic or text slide",
    ],
    "subject": [
        "a person talking to the camera", "a group of people", "a crowd", "a child",
        "hands working", "hands typing on a laptop", "a phone screen", "food", "a car",
        "an animal", "a dog", "a cat", "a building", "a product close-up", "a document or paper",
        "money", "plants or flowers", "a bicycle or motorbike", "a musical instrument",
        "people dancing", "people walking", "people shaking hands", "a meeting",
    ],
    "shot": [
        "a wide shot", "a medium shot", "a close-up shot", "an aerial drone shot",
        "a selfie video",
    ],
    "time": ["daytime", "night time", "sunset or sunrise", "indoors"],
    "mood": [
        "happy and bright", "calm and peaceful", "dark and moody", "energetic and busy",
        "sad", "professional", "colorful",
    ],
}


class ClipModel:
    """Lazy-loading CLIP image/text encoder. Thread-safe load, CPU only."""

    def __init__(self, models_dir: str | Path, *, allow_download: bool = True) -> None:
        self.models_dir = Path(models_dir) / "clip"
        self.allow_download = allow_download
        self._vision = None
        self._text = None
        self._tokenizer = None
        self._tag_cache: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()

    # ---- availability / loading ----------------------------------------
    def _local_files(self) -> dict[str, Path] | None:
        paths = {f: self.models_dir / f for f in CLIP_FILES}
        return paths if all(p.exists() for p in paths.values()) else None

    @property
    def downloaded(self) -> bool:
        return self._local_files() is not None

    @property
    def available(self) -> bool:
        if self._vision is not None or self.downloaded:
            return True
        if not self.allow_download:
            return False
        try:
            import huggingface_hub  # noqa: F401
            import onnxruntime  # noqa: F401
            import tokenizers  # noqa: F401
        except ImportError:
            return False
        return True

    def _download(self) -> None:
        from huggingface_hub import hf_hub_download
        log.info("downloading CLIP model (first use, ~155 MB)", extra={"repo": CLIP_REPO})
        for f in CLIP_FILES:
            hf_hub_download(CLIP_REPO, f, local_dir=str(self.models_dir))

    def load(self) -> None:
        with self._lock:
            if self._vision is not None:
                return
            if not self.downloaded:
                if not self.allow_download:
                    raise ProviderUnavailable("CLIP model not downloaded")
                try:
                    self._download()
                except Exception as exc:  # noqa: BLE001
                    raise ProviderUnavailable(f"CLIP model download failed: {exc}") from exc
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except ImportError as exc:
                raise ProviderUnavailable(f"CLIP runtime missing: {exc}") from exc
            files = self._local_files()
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2  # be gentle on a 2-core laptop
            prov = ["CPUExecutionProvider"]
            self._vision = ort.InferenceSession(
                str(files["onnx/vision_model_quantized.onnx"]), opts, providers=prov)
            self._text = ort.InferenceSession(
                str(files["onnx/text_model_quantized.onnx"]), opts, providers=prov)
            self._tokenizer = Tokenizer.from_file(str(files["tokenizer.json"]))

    def unload(self) -> None:
        with self._lock:
            self._vision = self._text = self._tokenizer = None

    # ---- encoders -------------------------------------------------------
    @staticmethod
    def preprocess(image_path: str | Path) -> np.ndarray:
        import cv2
        img = uimread(str(image_path))
        if img is None:
            raise ValueError(f"Cannot read image: {image_path}")
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        h, w = img.shape[:2]
        scale = 224 / min(h, w)
        img = cv2.resize(img, (max(224, round(w * scale)), max(224, round(h * scale))),
                         interpolation=cv2.INTER_CUBIC)
        h, w = img.shape[:2]
        top, left = (h - 224) // 2, (w - 224) // 2
        img = img[top:top + 224, left:left + 224].astype(np.float32) / 255.0
        img = (img - _MEAN) / _STD
        return img.transpose(2, 0, 1)

    @staticmethod
    def _normalize(x: np.ndarray) -> np.ndarray:
        return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)

    def embed_images(self, image_paths: list[str | Path], batch: int = 8) -> np.ndarray:
        self.load()
        out = []
        for i in range(0, len(image_paths), batch):
            pixels = np.stack([self.preprocess(p) for p in image_paths[i:i + batch]])
            out.append(self._vision.run(None, {"pixel_values": pixels})[0])
        if not out:
            return np.zeros((0, 512), dtype=np.float32)
        return self._normalize(np.concatenate(out).astype(np.float32))

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        self.load()
        rows = []
        for text in texts:
            ids = self._tokenizer.encode(text).ids[:_MAX_TOKENS]
            if ids and ids[-1] != _EOT:
                ids[-1] = _EOT
            rows.append(ids)
        length = max((len(r) for r in rows), default=1)
        # Pad with EOT: the model pools at the first EOT (argmax of ids).
        ids = np.array([r + [_EOT] * (length - len(r)) for r in rows], dtype=np.int64)
        if len(ids) == 0:
            return np.zeros((0, 512), dtype=np.float32)
        return self._normalize(self._text.run(None, {"input_ids": ids})[0].astype(np.float32))

    # ---- zero-shot tagging ---------------------------------------------
    def _group_vectors(self, group: str) -> np.ndarray:
        if group not in self._tag_cache:
            prompts = [f"a photo of {label}" for label in TAG_GROUPS[group]]
            self._tag_cache[group] = self.embed_texts(prompts)
        return self._tag_cache[group]

    def tag_images(self, image_vectors: np.ndarray) -> list[dict[str, list[tuple[str, float]]]]:
        """Return per-image {group: [(label, probability), ...]} (best first)."""
        results: list[dict[str, list[tuple[str, float]]]] = [{} for _ in range(len(image_vectors))]
        for group, labels in TAG_GROUPS.items():
            logits = 100.0 * image_vectors @ self._group_vectors(group).T
            logits -= logits.max(axis=1, keepdims=True)
            probs = np.exp(logits)
            probs /= probs.sum(axis=1, keepdims=True)
            for i, row in enumerate(probs):
                order = np.argsort(-row)[:2]
                results[i][group] = [(labels[j], float(row[j])) for j in order]
        return results


_shared: dict[str, ClipModel] = {}


def get_clip_model(models_dir: str | Path, *, allow_download: bool = True) -> ClipModel:
    """One shared model per models dir (avoids loading it twice)."""
    key = str(Path(models_dir).resolve())
    if key not in _shared:
        _shared[key] = ClipModel(models_dir, allow_download=allow_download)
    return _shared[key]
