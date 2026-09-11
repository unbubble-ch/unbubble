"""The two scoring stages, kept apart because they answer different questions.

A bi-encoder retrieves candidates and a cross-encoder decides which of them are
actually the same event. That split is not an optimisation, it is the
difference between working and not working: measured over real clusters, cosine
scores genuine pairs 0.845 and junk pairs 0.843, while the reranker scores the
same sets 0.835 and 0.032 (`docs/decisions/0002`).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.models import Article
from unbubble_core.rerank import Reranker
from unbubble_core.vectors import VectorStore
from unbubble_pipeline.clustering.embedding import embeddable_text
from unbubble_pipeline.clustering.grouping import Edge
from unbubble_pipeline.clustering.rerank_edges import ordered, score_pairs


def candidate_pairs(
    store: VectorStore,
    by_id: dict[uuid.UUID, Article],
    vectors: dict[uuid.UUID, list[float]],
    settings: Settings,
    window_start: datetime,
) -> dict[tuple[uuid.UUID, uuid.UUID], float]:
    """Retrieval stage: nearest neighbours per article, deduplicated to pairs.

    Recall is what matters here, not precision -- measured recall@30 is 1.00,
    and the cross-encoder decides which of these candidates survive.
    """
    candidates: dict[tuple[uuid.UUID, uuid.UUID], float] = {}
    floor = min(settings.cluster_similarity_threshold, settings.cluster_blob_threshold)
    for article_id, vector in vectors.items():
        for hit in store.neighbours(
            vector,
            limit=settings.cluster_neighbours,
            since=window_start,
            exclude_article_id=article_id,
            score_threshold=floor,
        ):
            if hit.article_id not in by_id:
                continue
            key = ordered(article_id, hit.article_id)
            candidates[key] = max(candidates.get(key, 0.0), hit.score)
    return candidates


def decide_edges(
    session: Session,
    candidates: dict[tuple[uuid.UUID, uuid.UUID], float],
    by_id: dict[uuid.UUID, Article],
    settings: Settings,
    reranker: Reranker,
) -> tuple[
    list[Edge],
    dict[tuple[uuid.UUID, uuid.UUID], float],
    dict[str, str | bool | float | int],
]:
    """Precision stage: which candidate pairs are actually the same event?

    Returns the surviving edges *and* every score, because the splitting stage
    needs the full picture rather than only the pairs that passed.
    """
    # No cosine-only fallback exists any more: it published incoherent stories
    # (docs/decisions/0002), and a setting that could switch it on silently was a
    # knob nothing read but the params hash. If the reranker is down, the asset
    # fails and the last good clustering stands.
    texts = {article_id: embeddable_text(article) for article_id, article in by_id.items()}
    scores = score_pairs(
        session,
        set(candidates),
        texts,
        reranker,
        batch=settings.rerank_batch,
        # Anything that would become an edge is confirmed from the other side
        # first; a cross-encoder is not symmetric and the disagreement can be
        # total (0.025 one way, 0.983 the other on two unrelated fires).
        confirm_above=settings.rerank_threshold,
    )
    edges = [
        Edge(a=a, b=b, score=score)
        for (a, b), score in scores.items()
        if score >= settings.rerank_threshold
    ]
    kept = len(edges)
    return (
        edges,
        scores,
        {
            "reranked": True,
            "reranker": reranker.model,
            "rerank_threshold": settings.rerank_threshold,
            "pairs_rejected": len(scores) - kept,
        },
    )


__all__ = ["candidate_pairs", "decide_edges"]
