"""Scoring candidate pairs with the cross-encoder, with a persistent cache.

Retrieval hands us candidate pairs; this decides which of them are actually the
same event. Scores are cached in ``pair_score`` because article text never
changes, which is what keeps an hourly run proportional to newly arrived
articles rather than to the size of the window.
"""

import uuid
from collections import defaultdict

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from perspekt_core.models import PairScore
from perspekt_core.rerank import Reranker

log = structlog.get_logger(__name__)

Pair = tuple[uuid.UUID, uuid.UUID]


def ordered(a: uuid.UUID, b: uuid.UUID) -> Pair:
    """Canonical pair key, so (a, b) and (b, a) share one cached row."""
    return (a, b) if a <= b else (b, a)


def load_cached(session: Session, pairs: set[Pair], model: str) -> dict[Pair, float]:
    if not pairs:
        return {}
    cached: dict[Pair, float] = {}
    ordered_pairs = list(pairs)
    for start in range(0, len(ordered_pairs), 2000):
        chunk = ordered_pairs[start : start + 2000]
        rows = session.scalars(
            select(PairScore).where(
                PairScore.model == model,
                PairScore.article_a_id.in_({a for a, _ in chunk}),
                PairScore.article_b_id.in_({b for _, b in chunk}),
            )
        ).all()
        wanted = set(chunk)
        for row in rows:
            key = (row.article_a_id, row.article_b_id)
            if key in wanted:
                cached[key] = row.score
    return cached


def store(session: Session, scores: dict[Pair, float], model: str) -> None:
    if not scores:
        return
    rows = [
        {"article_a_id": a, "article_b_id": b, "model": model, "score": score}
        for (a, b), score in scores.items()
    ]
    for start in range(0, len(rows), 1000):
        statement = insert(PairScore).values(rows[start : start + 1000])
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["article_a_id", "article_b_id", "model"],
                set_={"score": statement.excluded.score},
            )
        )


def score_pairs(
    session: Session,
    pairs: set[Pair],
    texts: dict[uuid.UUID, str],
    reranker: Reranker,
    *,
    batch: int = 32,
) -> dict[Pair, float]:
    """Return a score for every pair, calling the model only for cache misses."""
    model = reranker.model
    cached = load_cached(session, pairs, model)
    missing = [pair for pair in pairs if pair not in cached]
    if not missing:
        log.info("rerank.all_cached", pairs=len(pairs))
        return cached

    # Group by the left-hand article so each call scores one query against many
    # candidates, which is the shape the service is built for.
    by_query: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for a, b in missing:
        by_query[a].append(b)

    fresh: dict[Pair, float] = {}
    calls = 0
    for query_id, candidate_ids in by_query.items():
        query_text = texts.get(query_id)
        if query_text is None:
            continue
        usable = [c for c in candidate_ids if c in texts]
        for start in range(0, len(usable), batch):
            chunk = usable[start : start + batch]
            results = reranker.score(query_text, [texts[c] for c in chunk])
            calls += 1
            for result in results:
                fresh[ordered(query_id, chunk[result.index])] = result.score

    store(session, fresh, model)
    log.info("rerank.scored", pairs=len(pairs), cached=len(cached), scored=len(fresh), calls=calls)
    return {**cached, **fresh}
