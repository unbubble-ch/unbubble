"""Pair scoring and its cache.

The cache is what makes reranking affordable: a full re-score of one day is
~4 minutes, but article text never changes, so an hourly run only pays for
pairs involving articles that arrived since last time.
"""

import uuid

import pytest

from perspekt_core.rerank import RerankResult
from perspekt_pipeline.clustering.rerank_edges import ordered, score_pairs


def ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i) for i in range(n)]


class FakeReranker:
    """Records what it was asked, so tests can assert the cache prevented calls."""

    model = "fake-reranker"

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

    def scalars(self, _stmt: object) -> "FakeResult":
        return FakeResult()

    def execute(self, _stmt: object) -> None:
        self.written.append({"executed": True})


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
