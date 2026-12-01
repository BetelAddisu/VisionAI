"""Search engine combining keyword, semantic, visual and metadata retrieval.

Never invents footage: every result references a real transcript segment /
scene / video in the database. Falls back to keyword-only search when
embeddings are unavailable.
"""
from __future__ import annotations

import struct
from collections import defaultdict

from backend.ai import EmbeddingProvider, ProviderUnavailable, get_embedding_provider
from backend.config import Settings, get_settings
from backend.core import ProjectContext
from backend.logging import get_logger
from backend.search.query_parser import clean_query, extract_keywords, fts_query, fts_query_any
from backend.search.ranking import rank
from backend.search.types import SearchFilters, SearchResult

log = get_logger("search")


# Cosine similarity ranges that count as "no match" -> "strong match" for each
# embedding model, used to turn raw cosine into a 0-1 relevance score.
_SIM_RANGES = {
    "clip-vit-b32": (0.20, 0.31),       # CLIP text -> image
    "minilm": (0.15, 0.60),             # sentence embeddings (text -> text)
    "hashing": (0.10, 0.60),            # word-hashing fallback
}


def _sim_range(model_version: str) -> tuple[float, float]:
    for prefix, rng in _SIM_RANGES.items():
        if model_version.startswith(prefix):
            return rng
    return (0.15, 0.60)


def _normalize_sim(cos: float, model_version: str) -> float:
    lo, hi = _sim_range(model_version)
    return max(0.0, min(1.0, (cos - lo) / (hi - lo)))


class SearchEngine:
    def __init__(self, ctx: ProjectContext, settings: Settings | None = None,
                 embeddings: EmbeddingProvider | None = None, clip=None) -> None:
        self.ctx = ctx
        self.settings = settings or get_settings()
        self.embeddings = embeddings or get_embedding_provider(self.settings)
        if clip is None:
            from backend.pipeline.orchestrator import get_visual_search_model
            clip = get_visual_search_model(self.settings)
        self.clip = clip

    def search(self, query: str, filters: SearchFilters | None = None,
               limit: int = 20, sources: tuple[str, ...] = ("transcript", "visual")
               ) -> list[SearchResult]:
        filters = filters or SearchFilters()
        keywords = extract_keywords(query)
        cleaned = clean_query(query)
        log.info("search", extra={
            "project_id": self.ctx.project_id, "action": "search",
            "query": query, "keywords": keywords})

        candidates: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        meta: dict[str, dict] = {}
        if "transcript" in sources:
            self._transcript_candidates(query, cleaned, keywords, candidates, meta)
        if "visual" in sources:
            self._visual_candidates(query, cleaned, candidates, meta)

        results: list[SearchResult] = []
        quality_cache: dict[str, float] = {}
        for key, scores in candidates.items():
            row = meta.get(key)
            if not row:
                continue
            video = self.ctx.repo.get_video(row["video_id"])
            if not video or not video.get("available", 1):
                continue  # deleted/moved files never show up as usable footage
            if filters.video_id and video["id"] != filters.video_id:
                continue
            if filters.category and video.get("media_category") != filters.category:
                continue
            if filters.min_duration and video["duration"] < filters.min_duration:
                continue
            if filters.max_duration and video["duration"] > filters.max_duration:
                continue
            is_visual = key.startswith("v:")
            if is_visual:
                quality = float(row.get("sharpness") or 0.0) * 0.5 + 0.25
            else:
                if video["id"] not in quality_cache:
                    quality_cache[video["id"]] = self._video_quality(video["id"])
                quality = quality_cache[video["id"]]
            if filters.min_quality and quality < filters.min_quality:
                continue
            scores["quality"] = quality
            scores.setdefault("recency", self._recency(video))
            final = rank(scores, self.settings)
            if is_visual:
                text = row.get("description") or ""
                start, end = float(row["start_time"]), float(row["end_time"])
                snippet = text
            else:
                text = row.get("text") or ""
                padding = self.settings.search.result_context_padding
                start = max(0.0, float(row["start_time"]) - padding)
                end = min(float(video.get("duration") or 1e9), float(row["end_time"]) + padding)
                snippet = self._snippet(text, keywords)
            haystack = (text + " " + (row.get("tags") or "")).lower()
            results.append(SearchResult(
                video_id=video["id"], filename=video["filename"], path=video["path"],
                start_time=start, end_time=end, score=final,
                reason=self._reason(text, scores, visual=is_visual),
                transcript_snippet=snippet, thumbnail_path=video.get("thumbnail_path"),
                matched_terms=[k for k in keywords if k in haystack],
                source="visual" if is_visual else "transcript",
                description=row.get("description", "") if is_visual else "",
                segment_id=row["id"],
                keyframe_path=row.get("keyframe_path") if is_visual else None,
                broll_score=float(row.get("broll_score") or 0.0) if is_visual else 0.0,
            ))

        results.sort(key=lambda r: r.score, reverse=True)
        if results:
            # Drop weak tail matches (far below the best hit) to keep results honest.
            floor = results[0].score * 0.45
            results = [r for r in results if r.score >= floor]
        results = results[:limit]
        self.ctx.repo.add_search_history(
            project_id=self.ctx.project_id, query=query, result_count=len(results))
        return results

    # ---- transcript (spoken words) -------------------------------------
    def _transcript_candidates(self, query, cleaned, keywords, candidates, meta) -> None:
        for fts in (fts_query(query), fts_query_any(query)):
            if not fts:
                continue
            rows = self.ctx.repo.search_transcript_fts(self.ctx.project_id, fts, limit=200)
            for row in rows:
                key = row["id"]
                matched = sum(1 for k in keywords if k in (row["text"] or "").lower())
                keyword_score = matched / max(1, len(keywords))
                candidates[key]["keyword"] = max(candidates[key]["keyword"], keyword_score)
                meta[key] = dict(row)
            if rows:
                break

        if self.embeddings.available and cleaned:
            try:
                query_vec = self.embeddings.embed(cleaned)
                hits = self._semantic_search(query_vec, "transcript",
                                             self.embeddings.model_version, limit=200)
            except ProviderUnavailable as exc:
                log.info("semantic search unavailable, falling back to keyword", extra={
                    "error": str(exc)})
                hits = {}
            for source_id, score in hits.items():
                seg = self.ctx.repo.query_one(
                    "SELECT * FROM transcript_segments WHERE id = ?;", (source_id,))
                if seg:
                    candidates[seg["id"]]["semantic"] = max(
                        candidates[seg["id"]]["semantic"], score)
                    meta.setdefault(seg["id"], dict(seg))

    # ---- visual (what is on screen) ------------------------------------
    def _visual_candidates(self, query, cleaned, candidates, meta) -> None:
        keywords = extract_keywords(query)
        fts = fts_query_any(query)
        if fts:
            try:
                rows = self.ctx.repo.search_visual_fts(self.ctx.project_id, fts, limit=200)
            except Exception as exc:  # noqa: BLE001 - table may be missing on old DBs
                log.debug("visual fts unavailable", extra={"error": str(exc)})
                rows = []
            for row in rows:
                key = "v:" + row["id"]
                hay = ((row.get("description") or "") + " " + (row.get("tags") or "")).lower()
                matched = sum(1 for k in keywords if k in hay)
                candidates[key]["keyword"] = max(candidates[key]["keyword"],
                                                 matched / max(1, len(keywords)))
                candidates[key]["visual"] = float(row.get("broll_score") or 0.5)
                meta[key] = row

        clip = self.clip
        if clip is not None and cleaned and getattr(clip, "downloaded", False):
            try:
                query_vec = clip.embed_texts([f"a photo of {cleaned}"])[0].tolist()
                hits = self._semantic_search(query_vec, "visual", "clip-vit-b32", limit=60)
            except ProviderUnavailable:
                hits = {}
            for seg_id, score in hits.items():
                key = "v:" + seg_id
                if key not in meta:
                    seg = self.ctx.repo.get_visual_segment(seg_id)
                    if not seg:
                        continue
                    meta[key] = seg
                candidates[key]["semantic"] = max(candidates[key]["semantic"], score)
                candidates[key]["visual"] = float(meta[key].get("broll_score") or 0.5)

    def _semantic_search(self, query_vec: list[float], source_type: str,
                         model_version: str, limit: int) -> dict[str, float]:
        """Cosine similarity against stored vectors of one model. Returns
        source_id -> relevance in (0, 1]; non-matches are dropped."""
        import numpy as np
        rows = [e for e in self.ctx.repo.list_embeddings(source_type=source_type)
                if (e.get("model_version") or "") == model_version or not e.get("model_version")]
        if not rows:
            return {}
        q = np.asarray(query_vec, dtype=np.float32)
        q /= (np.linalg.norm(q) or 1.0)
        dim = len(q)
        ids, mat = [], []
        for e in rows:
            vec = self._blob_to_vector(e["vector"], dim)
            if len(vec) != dim or not any(vec):
                continue
            ids.append(e["source_id"])
            mat.append(vec)
        if not mat:
            return {}
        m = np.asarray(mat, dtype=np.float32)
        m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-8)
        cos = m @ q
        hits: dict[str, float] = {}
        for sid, c in zip(ids, cos.tolist()):
            score = _normalize_sim(c, model_version)
            if score > 0:
                hits[sid] = max(hits.get(sid, 0.0), score)
        return dict(sorted(hits.items(), key=lambda kv: kv[1], reverse=True)[:limit])

    @staticmethod
    def _blob_to_vector(blob: bytes, dimension: int) -> list[float]:
        if not blob:
            return [0.0] * dimension
        count = len(blob) // 4
        return list(struct.unpack(f"{count}f", blob[: count * 4]))

    def _video_quality(self, video_id: str) -> float:
        rows = self.ctx.repo.query_all(
            """SELECT q.sharpness, q.contrast, (1 - q.noise_score) AS clean
               FROM quality_metrics q JOIN frames f ON f.id = q.frame_id
               WHERE f.video_id = ?;""", (video_id,))
        if not rows:
            return 0.5
        total = sum((r["sharpness"] + r["contrast"] + r["clean"]) / 3.0 for r in rows)
        return total / len(rows)

    @staticmethod
    def _recency(video: dict) -> float:
        """Recency score 0-1 based on modified_at (newer -> higher).."""
        created = video.get("modified_at") or video.get("created_at") or ""
        if not created:
            return 0.0
        try:
            from datetime import datetime, timezone
            dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            age_days = (datetime.now(timezone.utc) - dt).days
            return max(0.0, 1.0 - age_days / 365.0)
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _snippet(text: str, keywords: list[str], max_len: int = 160) -> str:
        text = (text or "").strip()
        if len(text) <= max_len:
            return text
        # Try to center on the first matched keyword.
        lower = text.lower()
        pos = -1
        for k in keywords:
            p = lower.find(k)
            if p >= 0:
                pos = p
                break
        if pos < 0:
            return text[:max_len] + "…"
        start = max(0, pos - max_len // 3)
        end = min(len(text), start + max_len)
        snippet = text[start:end]
        if start > 0:
            snippet = "…" + snippet
        if end < len(text):
            snippet = snippet + "…"
        return snippet

    @staticmethod
    def _reason(text: str, scores: dict[str, float], visual: bool = False) -> str:
        parts = []
        if scores.get("keyword", 0) > 0:
            parts.append("keyword match")
        if scores.get("semantic", 0) > 0:
            parts.append("looks like your search" if visual else "similar meaning")
        if not parts:
            parts.append("visual relevance" if visual else "transcript relevance")
        prefix = "On screen: " if visual else "Spoken: "
        return prefix + " + ".join(parts)
