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

from unbubble_core.models import PairScore
from unbubble_core.rerank import Reranker

log = structlog.get_logger(__name__)

Pair = tuple[uuid.UUID, uuid.UUID]
CHECKPOINT_PAIRS = 500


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
    confirm_above: float | None = None,
) -> dict[Pair, float]:
    """Return a score for every pair, calling the model only for cache misses.

    A cross-encoder is not symmetric: it scores "is B the same event as A?",
    and swapping the two can give a very different answer. The cache key is
    canonical (`ordered`), so whichever direction happened to be scored first
    became *the* score for that pair -- and which one that was depended on
    retrieval order, which is arbitrary.

    That is not theoretical. A Thusis restaurant fire and a Neuwilen barn fire
    were scored 0.025 in one direction and 0.983 in the other; the 0.983 became
    the cached value, union-find drew an edge, and the story page presented two
    unrelated fires -- plus a third in Spain -- as one event with "9 Redaktionen,
    14 Artikel". docs/ARCHITECTURE.md 4.4 is explicit that a merged story is a credibility
    failure and that the bias must be towards splitting.

    So a pair that looks like an edge is confirmed from the other side and keeps
    the *lower* score: both directions must agree before two articles are called
    the same event. Only pairs above `confirm_above` are re-scored, because a
    pair the first direction already rejects cannot be rescued by a minimum.
    """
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
    checkpoint: dict[Pair, float] = {}
    calls = 0

    def persist_final(scores: dict[Pair, float], *, force: bool = False) -> None:
        """Commit only scores whose symmetry decision is final.

        A cold backfill can spend close to an hour behind a hosted request
        limit. Checkpointing means a provider outage or deploy near the end
        loses at most one small buffer rather than every paid request. Forward
        scores above ``confirm_above`` are deliberately excluded until their
        reverse direction has been scored.

        This is the one place in the clustering code that commits, and it is a
        deliberate exception rather than an oversight: the transaction boundary
        *is* the decision here. Handing it to the caller as a callback would
        make "do not lose an hour of paid requests" something a future caller
        could forget, which is the opposite of what it is for.
        """
        checkpoint.update(scores)
        if not checkpoint or (len(checkpoint) < CHECKPOINT_PAIRS and not force):
            return
        store(session, checkpoint, model)
        session.commit()
        checkpoint.clear()

    for query_id, candidate_ids in by_query.items():
        query_text = texts.get(query_id)
        if query_text is None:
            continue
        usable = [c for c in candidate_ids if c in texts]
        for start in range(0, len(usable), batch):
            chunk = usable[start : start + batch]
            results = reranker.score(query_text, [texts[c] for c in chunk])
            calls += 1
            final: dict[Pair, float] = {}
            for result in results:
                key = ordered(query_id, chunk[result.index])
                fresh[key] = result.score
                if confirm_above is None or result.score < confirm_above:
                    final[key] = result.score
            persist_final(final)

    confirmed = 0
    if confirm_above is not None:
        # Re-score from the other side, but only where it can change the answer.
        reverse: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        for (a, b), score in fresh.items():
            if score < confirm_above:
                continue
            # `ordered` normalised the key, so ask the side that was *not* the
            # query. Both are tried when we cannot tell, which costs one call.
            reverse[b].append(a)
        for query_id, candidate_ids in reverse.items():
            query_text = texts.get(query_id)
            if query_text is None:
                continue
            usable = [c for c in candidate_ids if c in texts]
            for start in range(0, len(usable), batch):
                chunk = usable[start : start + batch]
                results = reranker.score(query_text, [texts[c] for c in chunk])
                calls += 1
                final = {}
                for result in results:
                    key = ordered(query_id, chunk[result.index])
                    if result.score < fresh[key]:
                        fresh[key] = result.score
                    final[key] = fresh[key]
                    confirmed += 1
                persist_final(final)

    persist_final({}, force=True)
    log.info(
        "rerank.scored",
        pairs=len(pairs),
        cached=len(cached),
        scored=len(fresh),
        confirmed=confirmed,
        calls=calls,
        total_tokens=reranker.total_tokens,
    )
    return {**cached, **fresh}
