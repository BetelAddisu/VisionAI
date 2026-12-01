"""Visual stage: make footage without speech searchable.

1. Split each detected scene into short windows (<= ``max_window`` seconds)
   and grab one keyframe per window.
2. Describe keyframes with the vision provider (Gemini or offline CLIP tags).
   Cloud answers are cached by keyframe hash, so retries and re-analysis never
   spend free quota twice. If the cloud provider fails (quota, network), the
   remaining keyframes fall back to offline CLIP tags when available.
3. Store CLIP image vectors for text -> image search.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import cv2

from backend.ai.base import ProviderUnavailable, VisionDescription
from backend.core import ProjectContext
from backend.logging import get_logger
from backend.pipeline.stages.embeddings import vector_to_blob
from backend.utils.imageio import cv_path, uimread, uimwrite  # noqa: F401

log = get_logger("visual")


def split_windows(scenes: list[tuple[float, float]], duration: float,
                  max_window: float = 8.0) -> list[tuple[int, float, float]]:
    """Return (scene_number, start, end) windows covering every scene."""
    if not scenes:
        scenes = [(0.0, duration)] if duration > 0 else []
    windows = []
    for n, (start, end) in enumerate(scenes, start=1):
        length = max(0.0, end - start)
        if length <= 0:
            continue
        parts = max(1, int(-(-length // max_window)))  # ceil
        step = length / parts
        for i in range(parts):
            windows.append((n, start + i * step, start + (i + 1) * step))
    return windows


def extract_keyframes(video_path: str, windows: list[tuple[int, float, float]],
                      out_dir: Path, width: int = 448) -> list[tuple[str | None, float]]:
    """Grab the middle frame of each window. Returns (path, sharpness)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(cv_path(video_path))
    results: list[tuple[str | None, float]] = []
    try:
        for i, (_, start, end) in enumerate(windows):
            cap.set(cv2.CAP_PROP_POS_MSEC, ((start + end) / 2) * 1000.0)
            ok, frame = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000.0)
                ok, frame = cap.read()
            if not ok or frame is None:
                results.append((None, 0.0))
                continue
            h, w = frame.shape[:2]
            if w > width:
                frame = cv2.resize(frame, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharpness = min(1.0, float(cv2.Laplacian(gray, cv2.CV_64F).var()) / 500.0)
            path = out_dir / f"kf_{i:04d}_{int(start * 1000):08d}.jpg"
            uimwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
            results.append((str(path), sharpness))
    finally:
        cap.release()
    return results


def _hash_file(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def describe_with_cache(ctx: ProjectContext, vision, paths: list[str]) -> list[VisionDescription | None]:
    """Describe keyframes, reusing cached answers. Raises on provider failure
    only after caching whatever succeeded."""
    results: list[VisionDescription | None] = [None] * len(paths)
    todo: list[int] = []
    hashes = [_hash_file(p) for p in paths]
    for i, h in enumerate(hashes):
        cached = ctx.repo.get_vision_cache(h, vision.model_version)
        if cached:
            results[i] = VisionDescription(**json.loads(cached))
        else:
            todo.append(i)
    batch_size = getattr(vision, "batch_size", 8)
    for b in range(0, len(todo), batch_size):
        idx = todo[b:b + batch_size]
        descs = vision.describe_frames([paths[i] for i in idx])
        for i, d in zip(idx, descs):
            results[i] = d
            if d.description:
                ctx.repo.set_vision_cache(hashes[i], vision.model_version, json.dumps(asdict(d)))
    return results


def run_visual_stage(ctx: ProjectContext, video: dict, *, vision, clip,
                     cache_dir: Path, max_window: float = 8.0) -> dict:
    vision_ok = bool(vision and vision.available)
    clip_ok = bool(clip and clip.available)
    if not vision_ok and not clip_ok:
        raise ProviderUnavailable("No vision provider or offline visual model available")

    ctx.repo.clear_visual_segments(video["id"])
    scenes = [(s["start_time"], s["end_time"]) for s in ctx.repo.list_scenes(video["id"])]
    windows = split_windows(scenes, float(video.get("duration") or 0), max_window)
    keyframes = extract_keyframes(video["path"], windows, cache_dir / "keyframes" / video["id"])

    seg_ids, paths = [], []
    for (scene_no, start, end), (path, sharp) in zip(windows, keyframes):
        if not path:
            continue
        seg_ids.append(ctx.repo.add_visual_segment(
            video_id=video["id"], scene_number=scene_no, start_time=start, end_time=end,
            keyframe_path=path, sharpness=sharp))
        paths.append(path)
    if not paths:
        return {"segments": 0, "described": 0, "embedded": 0}

    vectors = None
    if clip_ok:
        try:
            vectors = clip.embed_images(paths)
            for sid, vec in zip(seg_ids, vectors):
                ctx.repo.add_embedding(source_type="visual", source_id=sid, video_id=video["id"],
                                       vector=vector_to_blob(vec.tolist()),
                                       model_version="clip-vit-b32")
        except ProviderUnavailable as exc:
            log.info("offline visual model unavailable", extra={"error": str(exc)})
            clip_ok = False

    descriptions: list[VisionDescription | None] = [None] * len(paths)
    error = ""
    if vision_ok:
        try:
            descriptions = describe_with_cache(ctx, vision, paths)
        except Exception as exc:  # noqa: BLE001 - quota/network: fall back below
            error = str(exc)
            log.warning("vision provider failed; falling back to offline tags", extra={
                "video_id": video["id"], "error": error})
            # Keep whatever was cached before the failure.
            for i, p in enumerate(paths):
                cached = ctx.repo.get_vision_cache(_hash_file(p), vision.model_version)
                if cached:
                    descriptions[i] = VisionDescription(**json.loads(cached))

    missing = [i for i, d in enumerate(descriptions) if d is None or not d.description]
    if missing and clip_ok:
        from backend.ai.vision.provider import ClipVisionProvider
        offline = ClipVisionProvider(clip)
        sub = vectors[missing] if vectors is not None else None
        for i, d in zip(missing, offline.describe_frames([paths[i] for i in missing], sub)):
            descriptions[i] = d

    described = 0
    for sid, d in zip(seg_ids, descriptions):
        if d is None or not d.description:
            continue
        ctx.repo.set_visual_description(
            sid, video["id"], description=d.description, tags=d.objects, setting=d.setting,
            shot_type=d.shot_type, lighting=d.lighting, mood=d.mood, people=d.people,
            broll_score=d.broll_score, provider=d.source, search_text=d.search_text())
        described += 1
    if error and described == 0 and not clip_ok:
        raise RuntimeError(f"Vision failed: {error}")
    return {"segments": len(paths), "described": described,
            "embedded": 0 if vectors is None else len(vectors), "error": error}
