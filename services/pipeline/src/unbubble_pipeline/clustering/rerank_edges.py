"""Scoring candidate pairs with the cross-encoder, with a persistent cache.

Retrieval hands us candidate pairs; this decides which of them are actually the
same event. Scores are cached in ``pair_score`` because article text never
changes, which is what keeps an hourly run proportional to newly arrived
articles rather than to the size of the window.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from unbubble_core.models import DirectedScore, PairScore
from unbubble_core.rerank import Reranker

log = structlog.get_logger(__name__)

Pair = tuple[uuid.UUID, uuid.UUID]
#: (query article, document article) -- the direction is the point, see `score_directed`.
Directed = tuple[uuid.UUID, uuid.UUID]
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


def load_directed(session: Session, pairs: set[Directed], model: str) -> dict[Directed, float]:
    if not pairs:
        return {}
    cached: dict[Directed, float] = {}
    wanted_all = list(pairs)
    for start in range(0, len(wanted_all), 2000):
        chunk = wanted_all[start : start + 2000]
        rows = session.scalars(
            select(DirectedScore).where(
                DirectedScore.model == model,
                DirectedScore.query_article_id.in_({q for q, _ in chunk}),
                DirectedScore.doc_article_id.in_({d for _, d in chunk}),
            )
        ).all()
        wanted = set(chunk)
        for row in rows:
            key = (row.query_article_id, row.doc_article_id)
            if key in wanted:
                cached[key] = row.score
    return cached


def store_directed(session: Session, scores: dict[Directed, float], model: str) -> None:
    if not scores:
        return
    rows = [
        {"query_article_id": q, "doc_article_id": d, "model": model, "score": score}
        for (q, d), score in scores.items()
    ]
    for start in range(0, len(rows), 1000):
        statement = insert(DirectedScore).values(rows[start : start + 1000])
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["query_article_id", "doc_article_id", "model"],
                set_={"score": statement.excluded.score},
            )
        )


class _Checkpoint:
    """Buffers scores whose symmetry decision is final and flushes them in blocks.

    A cold backfill can spend close to an hour behind a hosted request limit.
    Checkpointing means a provider outage or deploy near the end loses at most
    one small buffer rather than every paid request. Forward scores above
    ``confirm_above`` are deliberately kept out until their reverse direction
    has been scored, which is the caller's job.

    This is the one place in the clustering code that commits, and it is a
    deliberate exception rather than an oversight: the transaction boundary *is*
    the decision here. Handing it to the caller as a callback would make "do not
    lose an hour of paid requests" something a future caller could forget, which
    is the opposite of what it is for.
    """

    def __init__(
        self,
        session: Session,
        model: str,
        write: Callable[[Session, dict[Pair, float], str], None] = store,
    ) -> None:
        self.session = session
        self.model = model
        self.write = write
        self.buffered: dict[Pair, float] = {}

    def add(self, scores: dict[Pair, float], *, force: bool = False) -> None:
        self.buffered.update(scores)
        if not self.buffered:
            return
        if len(self.buffered) < CHECKPOINT_PAIRS and not force:
            return
        self.write(self.session, self.buffered, self.model)
        self.session.commit()
        self.buffered.clear()


def _scored_batches(
    by_query: Mapping[uuid.UUID, list[uuid.UUID]],
    texts: dict[uuid.UUID, str],
    reranker: Reranker,
    batch: int,
    key: Callable[[uuid.UUID, uuid.UUID], Pair] = ordered,
) -> Iterator[list[tuple[Pair, float]]]:
    """Yield the results of one model call at a time, keyed by ``key``.

    The default key is the canonical pair the symmetric cache uses; the
    directed cache keeps (query, document) as scored.

    A call scores one query article against many candidates, which is the shape
    the service is built for, so the pairs are grouped by their query article
    before they get here. An article we hold no text for is skipped: there is
    nothing to hand the model for it.

    Both scoring directions have this same shape, and keeping it in one place is
    what lets the reverse pass be read as "the same calls, the other way round".
    """
    for query_id, candidate_ids in by_query.items():
        query_text = texts.get(query_id)
        if query_text is None:
            continue
        usable = [c for c in candidate_ids if c in texts]
        for start in range(0, len(usable), batch):
            chunk = usable[start : start + batch]
            results = reranker.score(query_text, [texts[c] for c in chunk])
            yield [(key(query_id, chunk[r.index]), r.score) for r in results]


def group_by_query(pairs: Iterable[Pair]) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Choose, for every pair, which side to read as the query, so the pairs
    fit into as few requests as possible.

    The service scores one query against many documents per request, and the
    hosted account allows 60 requests a minute whatever they carry. The first
    pass has no preferred direction -- whichever side is the query, the other
    side confirms above the threshold -- so the direction is free to pick, and
    the old rule picked the smaller article id, which is a coin toss. For a new
    article proposed against two open stories, eight anchors each, roughly half
    the anchors sort below it and each of those became a request of its own:
    sixteen pairs cost about nine requests where one would do. Measured on
    2026-09-15, the tracker spent about 780 requests per run on some 25 new
    primaries.

    Greedy by degree: a pair joins the request of whichever endpoint appears in
    more pending pairs, ties to the canonical left side. Not optimal in general
    (that is set cover) but exact for the shapes this pipeline produces: a fan
    of anchors around a new article, or a fan of new articles around a hot
    story's anchor.
    """
    pending = list(pairs)
    degree: dict[uuid.UUID, int] = defaultdict(int)
    for a, b in pending:
        degree[a] += 1
        degree[b] += 1
    by_query: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for a, b in pending:
        query, document = (b, a) if degree[b] > degree[a] else (a, b)
        by_query[query].append(document)
    return by_query


def _reverse_queries(
    fresh: dict[Pair, float],
    queried_as: Mapping[Pair, uuid.UUID],
    confirm_above: float,
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Group the pairs worth re-scoring from the other side.

    Only pairs that look like an edge are worth a second call: one the first
    direction already rejects cannot be rescued by taking a minimum. The other
    side is whichever article was *not* the query the first time, and the
    reverse requests are grouped by it in turn.
    """
    reverse: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for pair, score in fresh.items():
        if score < confirm_above:
            continue
        a, b = pair
        query = queried_as[pair]
        other = b if query == a else a
        reverse[other].append(query)
    return reverse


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

    # Each request scores one query against many documents, which is the shape
    # the service is built for; the grouping decides how many requests that is.
    by_query = group_by_query(missing)
    queried_as = {ordered(q, d): q for q, docs in by_query.items() for d in docs}

    fresh: dict[Pair, float] = {}
    checkpoint = _Checkpoint(session, model)
    calls = 0

    for scored in _scored_batches(by_query, texts, reranker, batch):
        calls += 1
        fresh.update(scored)
        # A score above `confirm_above` is provisional until the other direction
        # has spoken, so only the rest is safe to checkpoint.
        checkpoint.add(
            {key: score for key, score in scored if confirm_above is None or score < confirm_above}
        )

    confirmed = 0
    if confirm_above is not None:
        # Re-score from the other side, but only where it can change the answer,
        # and keep the lower of the two: both directions must agree.
        for scored in _scored_batches(
            _reverse_queries(fresh, queried_as, confirm_above), texts, reranker, batch
        ):
            calls += 1
            final: dict[Pair, float] = {}
            for key, score in scored:
                fresh[key] = min(fresh[key], score)
                final[key] = fresh[key]
            confirmed += len(scored)
            checkpoint.add(final)

    checkpoint.add({}, force=True)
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


def _as_scored(query_id: uuid.UUID, doc_id: uuid.UUID) -> Directed:
    return (query_id, doc_id)


def score_directed(
    session: Session,
    queries: Mapping[uuid.UUID, list[uuid.UUID]],
    texts: dict[uuid.UUID, str],
    reranker: Reranker,
    *,
    batch: int = 32,
) -> dict[Directed, float]:
    """One score per (query, document), in that direction, model called for misses only.

    `score_pairs` answers the gate's question and folds both directions into one
    number per pair. The commentary linker asks the other question the same
    model can answer: with the opinion piece as the query, how close is it to
    each report? That direction is systematically higher for exactly the
    writing commentary exists to catch, and the linker's floor and ceiling were
    tuned on it (`clustering.commentary`). Until 2026-09-15 it paid for the
    answer again on every run -- up to two dozen paced calls per published
    story per hour -- because nothing kept directed scores. Now a (query,
    document) pair is scored once and a run costs only the candidates and
    members that are new.
    """
    model = reranker.model
    wanted = {(q, d) for q, docs in queries.items() for d in docs}
    cached = load_directed(session, wanted, model)
    by_query: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for q, d in wanted:
        if (q, d) not in cached:
            by_query[q].append(d)
    if not by_query:
        return cached

    fresh: dict[Directed, float] = {}
    checkpoint = _Checkpoint(session, model, write=store_directed)
    calls = 0
    for scored in _scored_batches(by_query, texts, reranker, batch, key=_as_scored):
        calls += 1
        fresh.update(scored)
        checkpoint.add(dict(scored))
    checkpoint.add({}, force=True)
    log.info(
        "rerank.directed_scored",
        pairs=len(wanted),
        cached=len(cached),
        scored=len(fresh),
        calls=calls,
        total_tokens=reranker.total_tokens,
    )
    return {**cached, **fresh}
