"""Pair scoring and its cache.

The cache is what makes reranking affordable: a full re-score of one day is
~4 minutes, but article text never changes, so an hourly run only pays for
pairs involving articles that arrived since last time.
"""

import uuid

import pytest

from unbubble_core.models import DirectedScore
from unbubble_core.rerank import RerankResult
from unbubble_pipeline.clustering.rerank_edges import ordered, score_directed, score_pairs


def ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i) for i in range(n)]


@pytest.fixture
def reranker(fake_reranker):  # type: ignore[no-untyped-def]
    return fake_reranker(value=0.87)


def test_pair_keys_are_canonical() -> None:
    """(a, b) and (b, a) must be one cache entry, not two."""
    a, b = ids(2)
    assert ordered(a, b) == ordered(b, a) == (a, b)


def test_scores_every_requested_pair(reranker, fake_session) -> None:  # type: ignore[no-untyped-def]
    a, b, c = ids(3)
    texts = {a: "eins", b: "zwei", c: "drei"}
    pairs = {ordered(a, b), ordered(a, c)}
    scores = score_pairs(fake_session(), pairs, texts, reranker, batch=32)  # type: ignore[arg-type]
    assert set(scores) == pairs


def test_one_call_scores_many_candidates(reranker, fake_session) -> None:  # type: ignore[no-untyped-def]
    """The service takes query-against-many, so N candidates cost one call."""
    query, *others = ids(6)
    texts = {i: f"text {i.int}" for i in [query, *others]}
    pairs = {ordered(query, other) for other in others}
    score_pairs(fake_session(), pairs, texts, reranker, batch=32)  # type: ignore[arg-type]
    assert len(reranker.calls) == 1
    assert len(reranker.calls[0][1]) == 5


def test_batching_splits_large_candidate_sets(reranker, fake_session) -> None:  # type: ignore[no-untyped-def]
    query, *others = ids(11)
    texts = {i: f"text {i.int}" for i in [query, *others]}
    pairs = {ordered(query, other) for other in others}
    score_pairs(fake_session(), pairs, texts, reranker, batch=4)  # type: ignore[arg-type]
    assert [len(candidates) for _, candidates in reranker.calls] == [4, 4, 2]


def test_articles_without_text_are_skipped(reranker, fake_session) -> None:  # type: ignore[no-untyped-def]
    a, b = ids(2)
    scores = score_pairs(fake_session(), {ordered(a, b)}, {a: "only one"}, reranker)  # type: ignore[arg-type]
    assert scores == {}


def test_no_pairs_means_no_calls(reranker, fake_session) -> None:  # type: ignore[no-untyped-def]
    assert score_pairs(fake_session(), set(), {}, reranker) == {}  # type: ignore[arg-type]
    assert reranker.calls == []


def test_final_scores_are_checkpointed_before_a_later_provider_failure(  # type: ignore[no-untyped-def]
    fake_session, fake_reranker
) -> None:
    query, *others = ids(502)
    texts = {i: f"text {i.int}" for i in [query, *others]}
    pairs = {ordered(query, other) for other in others}
    session = fake_session()

    class FailsSecondBatch(fake_reranker):  # type: ignore[misc,valid-type]
        def score(
            self, query: str, candidates: list[str], relation: str = "same_event"
        ) -> list[RerankResult]:
            if self.calls:
                raise RuntimeError("provider outage")
            return super().score(query, candidates)

    reranker = FailsSecondBatch(value=0.01)
    with pytest.raises(RuntimeError, match="provider outage"):
        score_pairs(  # type: ignore[arg-type]
            session, pairs, texts, reranker, batch=500, confirm_above=0.15
        )

    assert session.commits == 1
    assert session.executed, "the first 500 final rejections must survive the failed request"


class TestSymmetry:
    """A cross-encoder is not symmetric, and the cache key pretends it is.

    Live failure: a Thusis restaurant fire and a Neuwilen barn fire scored 0.025
    one way and 0.983 the other. The 0.983 was cached, union-find drew an edge,
    and the story page presented two unrelated fires -- plus a third in Spain --
    as one event with "9 Redaktionen, 14 Artikel".
    """

    def _run(self, fake_session, fake_reranker, table, ids, texts, confirm_above):  # type: ignore[no-untyped-def]
        """The fake scores from a lookup table, so which article is the query
        changes the answer -- exactly what the real cross-encoder does."""
        reranker = fake_reranker(table=table)
        pairs = {ordered(ids[0], ids[1])}
        return (
            score_pairs(fake_session(), pairs, texts, reranker, confirm_above=confirm_above),
            reranker,
        )

    def test_the_lower_direction_wins(self, fake_session, fake_reranker) -> None:  # type: ignore[no-untyped-def]
        a, b = uuid.UUID(int=1), uuid.UUID(int=2)
        texts = {a: "thusis", b: "neuwilen"}
        # ordered() puts the smaller uuid first, so `a` is the query initially.
        table = {("thusis", "neuwilen"): 0.98, ("neuwilen", "thusis"): 0.02}
        scores, _r = self._run(
            fake_session, fake_reranker, table, (a, b), texts, confirm_above=0.15
        )
        assert scores[ordered(a, b)] == 0.02, "both directions must agree to merge"

    def test_a_pair_both_directions_agree_on_survives(  # type: ignore[no-untyped-def]
        self, fake_session, fake_reranker
    ) -> None:
        a, b = uuid.UUID(int=1), uuid.UUID(int=2)
        texts = {a: "thusis one", b: "thusis two"}
        table = {("thusis one", "thusis two"): 0.99, ("thusis two", "thusis one"): 0.97}
        scores, _r = self._run(
            fake_session, fake_reranker, table, (a, b), texts, confirm_above=0.15
        )
        assert scores[ordered(a, b)] == 0.97

    def test_a_rejected_pair_is_not_re_scored(self, fake_session, fake_reranker) -> None:  # type: ignore[no-untyped-def]
        """A minimum cannot rescue a pair the first direction already rejects,
        so the second call is not worth making."""
        a, b = uuid.UUID(int=1), uuid.UUID(int=2)
        texts = {a: "thusis", b: "spain"}
        table = {("thusis", "spain"): 0.03, ("spain", "thusis"): 0.9}
        scores, reranker = self._run(
            fake_session, fake_reranker, table, (a, b), texts, confirm_above=0.15
        )
        assert scores[ordered(a, b)] == 0.03
        assert len(reranker.calls) == 1, "no confirmation call for an already-rejected pair"


class TestDirected:
    """The commentary linker's cache keeps the direction the model was asked in."""

    def test_keys_keep_the_direction(self, fake_session, fake_reranker) -> None:  # type: ignore[no-untyped-def]
        essay, report = ids(2)
        scorer = fake_reranker(table={("essay", "report"): 0.8, ("report", "essay"): 0.1})
        texts = {essay: "essay", report: "report"}

        forward = score_directed(fake_session(), {essay: [report]}, texts, scorer)
        back = score_directed(fake_session(), {report: [essay]}, texts, scorer)

        assert forward == {(essay, report): 0.8}
        assert back == {(report, essay): 0.1}

    def test_a_cached_direction_costs_no_call(self, fake_session, reranker) -> None:  # type: ignore[no-untyped-def]
        essay, report = ids(2)
        row = DirectedScore(
            query_article_id=essay, doc_article_id=report, model=reranker.model, score=0.3
        )

        scores = score_directed(
            fake_session(scalars=[row]), {essay: [report]}, {essay: "e", report: "r"}, reranker
        )

        assert scores == {(essay, report): 0.3}
        assert reranker.calls == []

    def test_fresh_scores_are_written_to_the_directed_table(  # type: ignore[no-untyped-def]
        self, fake_session, reranker
    ) -> None:
        essay, report = ids(2)
        session = fake_session()

        score_directed(session, {essay: [report]}, {essay: "e", report: "r"}, reranker)

        writes = [str(s) for s in session.executed]
        assert len(writes) == 1
        assert writes[0].startswith("INSERT INTO directed_score")
        assert "pair_score" not in writes[0]
        assert session.commits == 1


class TestGrouping:
    """How many requests a set of pairs costs is decided by who is read as the query."""

    def test_a_fan_of_anchors_around_one_article_is_one_request(  # type: ignore[no-untyped-def]
        self, fake_session, fake_reranker
    ) -> None:
        """Anchors whose ids sort below the article used to become a request
        each; the article is the natural query for all of them."""
        anchors = ids(8)
        article = uuid.UUID(int=100)
        pairs = {ordered(article, anchor) for anchor in anchors}
        texts = {article: "article", **{a: f"anchor {a.int}" for a in anchors}}
        scorer = fake_reranker(value=0.05)

        score_pairs(fake_session(), pairs, texts, scorer, confirm_above=0.2)

        assert len(scorer.calls) == 1
        assert scorer.calls[0][0] == "article"
        assert len(scorer.calls[0][1]) == 8

    def test_a_fan_of_articles_around_one_anchor_is_one_request(  # type: ignore[no-untyped-def]
        self, fake_session, fake_reranker
    ) -> None:
        articles = [uuid.UUID(int=i) for i in range(100, 110)]
        anchor = uuid.UUID(int=1)
        pairs = {ordered(article, anchor) for article in articles}
        texts = {anchor: "anchor", **{a: f"article {a.int}" for a in articles}}
        scorer = fake_reranker(value=0.05)

        score_pairs(fake_session(), pairs, texts, scorer, confirm_above=0.2)

        assert len(scorer.calls) == 1
        assert scorer.calls[0][0] == "anchor"

    def test_the_confirming_pass_asks_the_side_that_was_not_the_query(  # type: ignore[no-untyped-def]
        self, fake_session, fake_reranker
    ) -> None:
        anchors = ids(3)
        article = uuid.UUID(int=100)
        pairs = {ordered(article, anchor) for anchor in anchors}
        texts = {article: "article", **{a: f"anchor {a.int}" for a in anchors}}
        table = {("article", t): 0.9 for t in texts.values()}
        table.update({(t, "article"): 0.1 for t in texts.values()})
        scorer = fake_reranker(table=table)

        scores = score_pairs(fake_session(), pairs, texts, scorer, confirm_above=0.2)

        # One forward request, then one reverse request per anchor, each with
        # the article as its only document; the lower direction wins.
        assert scorer.calls[0][0] == "article"
        assert {q for q, _ in scorer.calls[1:]} == {f"anchor {a.int}" for a in anchors}
        assert all(docs == ["article"] for _, docs in scorer.calls[1:])
        assert set(scores.values()) == {0.1}


def test_a_priced_scorer_writes_its_spend_to_the_ledger(monkeypatch, fake_reranker) -> None:  # type: ignore[no-untyped-def]
    """The spend cap and the /ai costs read `llm_call` only."""
    import uuid as _uuid
    from unittest.mock import Mock

    from unbubble_core.models import LlmCall
    from unbubble_pipeline.clustering import rerank_edges as re_

    class Priced(fake_reranker):  # type: ignore[misc,valid-type]
        def score(self, query: str, candidates: list[str], relation: str = "same_event"):  # type: ignore[no-untyped-def]
            self.cost_usd += 0.001 * len(candidates)
            self.total_tokens += 100 * len(candidates)
            return super().score(query, candidates, relation)

    monkeypatch.setattr(re_, "load_cached", lambda *a, **k: {})
    monkeypatch.setattr(re_, "store", lambda *a, **k: None)
    a, b, c = (_uuid.uuid4() for _ in range(3))
    texts = dict.fromkeys((a, b, c), "t")
    session = Mock()
    priced = Priced(0.1)
    priced.cost_usd = 0.0
    re_.score_pairs(session, {re_.ordered(a, b), re_.ordered(a, c)}, texts, priced)
    rows = [
        call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], LlmCall)
    ]
    assert len(rows) == 1
    assert rows[0].purpose == "pair_score"
    assert rows[0].cost_usd == pytest.approx(0.002)

    free = Mock()
    re_.score_pairs(free, {re_.ordered(a, b)}, texts, fake_reranker(0.1))
    assert not free.add.called, "an unpriced scorer writes nothing"
