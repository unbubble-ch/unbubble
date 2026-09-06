"""Pair scoring and its cache.

The cache is what makes reranking affordable: a full re-score of one day is
~4 minutes, but article text never changes, so an hourly run only pays for
pairs involving articles that arrived since last time.
"""

import uuid

import pytest

from unbubble_core.rerank import RerankResult
from unbubble_pipeline.clustering.rerank_edges import ordered, score_pairs


def ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i) for i in range(n)]


class FakeReranker:
    """Records what it was asked, so tests can assert the cache prevented calls."""

    model = "fake-reranker"
    total_tokens = 0

    def __init__(self, value: float = 0.9) -> None:
        self.value = value
        self.calls: list[tuple[str, list[str]]] = []

    def score(self, query: str, candidates: list[str]) -> list[RerankResult]:
        self.calls.append((query, candidates))
        return [RerankResult(index=i, score=self.value) for i in range(len(candidates))]


class FakeResult:
    def all(self) -> list[object]:
        return []


class FakeSession:
    """Enough Session for score_pairs: cached rows in, written rows out."""

    def __init__(self, cached: dict[tuple[uuid.UUID, uuid.UUID], float] | None = None) -> None:
        self._cached = cached or {}
        self.written: list[dict[str, object]] = []
        self.commits = 0

    def scalars(self, _stmt: object) -> "FakeResult":
        return FakeResult()

    def execute(self, _stmt: object) -> None:
        self.written.append({"executed": True})

    def commit(self) -> None:
        self.commits += 1


@pytest.fixture
def reranker() -> FakeReranker:
    return FakeReranker(value=0.87)


def test_pair_keys_are_canonical() -> None:
    """(a, b) and (b, a) must be one cache entry, not two."""
    a, b = ids(2)
    assert ordered(a, b) == ordered(b, a) == (a, b)


def test_scores_every_requested_pair(reranker: FakeReranker) -> None:
    a, b, c = ids(3)
    texts = {a: "eins", b: "zwei", c: "drei"}
    pairs = {ordered(a, b), ordered(a, c)}
    scores = score_pairs(FakeSession(), pairs, texts, reranker, batch=32)  # type: ignore[arg-type]
    assert set(scores) == pairs


def test_one_call_scores_many_candidates(reranker: FakeReranker) -> None:
    """The service takes query-against-many, so N candidates cost one call."""
    query, *others = ids(6)
    texts = {i: f"text {i.int}" for i in [query, *others]}
    pairs = {ordered(query, other) for other in others}
    score_pairs(FakeSession(), pairs, texts, reranker, batch=32)  # type: ignore[arg-type]
    assert len(reranker.calls) == 1
    assert len(reranker.calls[0][1]) == 5


def test_batching_splits_large_candidate_sets(reranker: FakeReranker) -> None:
    query, *others = ids(11)
    texts = {i: f"text {i.int}" for i in [query, *others]}
    pairs = {ordered(query, other) for other in others}
    score_pairs(FakeSession(), pairs, texts, reranker, batch=4)  # type: ignore[arg-type]
    assert [len(candidates) for _, candidates in reranker.calls] == [4, 4, 2]


def test_articles_without_text_are_skipped(reranker: FakeReranker) -> None:
    a, b = ids(2)
    scores = score_pairs(FakeSession(), {ordered(a, b)}, {a: "only one"}, reranker)  # type: ignore[arg-type]
    assert scores == {}


def test_no_pairs_means_no_calls(reranker: FakeReranker) -> None:
    assert score_pairs(FakeSession(), set(), {}, reranker) == {}  # type: ignore[arg-type]
    assert reranker.calls == []


def test_final_scores_are_checkpointed_before_a_later_provider_failure() -> None:
    query, *others = ids(502)
    texts = {i: f"text {i.int}" for i in [query, *others]}
    pairs = {ordered(query, other) for other in others}
    session = FakeSession()

    class FailsSecondBatch(FakeReranker):
        def score(self, query: str, candidates: list[str]) -> list[RerankResult]:
            if self.calls:
                raise RuntimeError("provider outage")
            return super().score(query, candidates)

    with pytest.raises(RuntimeError, match="provider outage"):
        score_pairs(  # type: ignore[arg-type]
            session,
            pairs,
            texts,
            FailsSecondBatch(value=0.01),
            batch=500,
            confirm_above=0.15,
        )

    assert session.commits == 1
    assert session.written, "the first 500 final rejections must survive the failed request"


class TestSymmetry:
    """A cross-encoder is not symmetric, and the cache key pretends it is.

    Live failure: a Thusis restaurant fire and a Neuwilen barn fire scored 0.025
    one way and 0.983 the other. The 0.983 was cached, union-find drew an edge,
    and the story page presented two unrelated fires -- plus a third in Spain --
    as one event with "9 Redaktionen, 14 Artikel".
    """

    class FakeReranker:
        """Scores depend on which article is the query, like the real thing."""

        model = "fake"
        total_tokens = 0

        def __init__(self, table: dict[tuple[str, str], float]) -> None:
            self.table = table
            self.calls = 0

        def score(self, query: str, candidates: list[str]) -> list[RerankResult]:
            self.calls += 1
            return [
                RerankResult(index=i, score=self.table[(query, c)])
                for i, c in enumerate(candidates)
            ]

    def _run(self, table, ids, texts, confirm_above):  # type: ignore[no-untyped-def]
        from unbubble_pipeline.clustering.rerank_edges import score_pairs

        reranker = self.FakeReranker(table)
        pairs = {ordered(ids[0], ids[1])}
        return (
            score_pairs(FakeSession(), pairs, texts, reranker, confirm_above=confirm_above),
            reranker,
        )

    def test_the_lower_direction_wins(self) -> None:
        a, b = uuid.UUID(int=1), uuid.UUID(int=2)
        texts = {a: "thusis", b: "neuwilen"}
        # ordered() puts the smaller uuid first, so `a` is the query initially.
        table = {("thusis", "neuwilen"): 0.98, ("neuwilen", "thusis"): 0.02}
        scores, _r = self._run(table, (a, b), texts, confirm_above=0.15)
        assert scores[ordered(a, b)] == 0.02, "both directions must agree to merge"

    def test_a_pair_both_directions_agree_on_survives(self) -> None:
        a, b = uuid.UUID(int=1), uuid.UUID(int=2)
        texts = {a: "thusis one", b: "thusis two"}
        table = {("thusis one", "thusis two"): 0.99, ("thusis two", "thusis one"): 0.97}
        scores, _r = self._run(table, (a, b), texts, confirm_above=0.15)
        assert scores[ordered(a, b)] == 0.97

    def test_a_rejected_pair_is_not_re_scored(self) -> None:
        """A minimum cannot rescue a pair the first direction already rejects,
        so the second call is not worth making."""
        a, b = uuid.UUID(int=1), uuid.UUID(int=2)
        texts = {a: "thusis", b: "spain"}
        table = {("thusis", "spain"): 0.03, ("spain", "thusis"): 0.9}
        scores, reranker = self._run(table, (a, b), texts, confirm_above=0.15)
        assert scores[ordered(a, b)] == 0.03
        assert reranker.calls == 1, "no confirmation call for an already-rejected pair"
