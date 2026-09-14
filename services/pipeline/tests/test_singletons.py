"""Which unmatched articles earn a story of their own."""

import uuid

from unbubble_core.config import Settings
from unbubble_core.enums import FulltextStatus
from unbubble_pipeline.clustering.singletons import (
    choose,
    connectedness,
    essayistic_outlets,
)

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]


class _Outlet:
    def __init__(self, slug: str) -> None:
        self.slug = slug


class _Article:
    """Only the fields the selection reads, so a test cannot pass by accident on
    an ORM default it never set."""

    def __init__(
        self,
        outlet_id: uuid.UUID,
        title: str,
        *,
        slug: str = "o",
        status: FulltextStatus = FulltextStatus.FETCHED,
    ) -> None:
        self.outlet_id = outlet_id
        self.title = title
        self.fulltext_status = status
        self.outlet = _Outlet(slug)


def _corpus(essay_n: int, essay_clustered: int, news_n: int, news_clustered: int):  # type: ignore[no-untyped-def]
    essay_id, news_id = uuid.UUID(int=1), uuid.UUID(int=2)
    articles: dict[uuid.UUID, object] = {}
    clustered: set[uuid.UUID] = set()
    for i in range(essay_n):
        key = uuid.UUID(int=1000 + i)
        articles[key] = _Article(essay_id, f"Essay {i}", slug="woz")
        if i < essay_clustered:
            clustered.add(key)
    for i in range(news_n):
        key = uuid.UUID(int=5000 + i)
        articles[key] = _Article(news_id, f"News {i}", slug="blick")
        if i < news_clustered:
            clustered.add(key)
    rates = {essay_id: (essay_n, essay_clustered), news_id: (news_n, news_clustered)}
    return articles, clustered, rates, essay_id, news_id


def test_an_outlet_that_rarely_clusters_qualifies() -> None:
    """The measured gap the rule sits in: 4.6% for the WOZ against 19.5% for the
    next lowest outlet."""
    _articles, _clustered, rates, essay_id, _news = _corpus(60, 3, 200, 90)
    assert essayistic_outlets(rates, SETTINGS) == {essay_id}


def test_a_news_outlet_never_qualifies() -> None:
    _articles, _clustered, rates, _essay, news_id = _corpus(60, 30, 200, 90)
    assert news_id not in essayistic_outlets(rates, SETTINGS)


def test_a_thin_corpus_cannot_qualify_anyone() -> None:
    """A share is meaningless on a handful of articles, and a feed arriving
    between two clustering runs would otherwise read as 0% and qualify.

    The counterpart bug is worth remembering: this guard was first applied to a
    *window*-scoped count, and a weekly holds about fifteen articles in seven
    days, so it rejected exactly the outlets the rule exists for and the first
    live run produced nothing."""
    _articles, _clustered, rates, essay_id, _news = _corpus(5, 0, 200, 90)
    assert essay_id not in essayistic_outlets(rates, SETTINGS)


def test_a_run_where_nothing_clustered_qualifies_nobody() -> None:
    """That is not an essayistic corpus, it is a broken run -- and promoting every
    article as its own story would be the worst possible response to it."""
    _articles, _clustered, rates, essay_id, news_id = _corpus(60, 0, 200, 0)
    assert essayistic_outlets({k: (t, 0) for k, (t, _c) in rates.items()}, SETTINGS) == set()
    assert {essay_id, news_id} & essayistic_outlets(
        {k: (t, 0) for k, (t, _c) in rates.items()}, SETTINGS
    ) == set()


def test_connectedness_ignores_other_essay_outlets() -> None:
    """Two magazines writing about the same untouched subject would otherwise
    each look well connected. The question is whether the wider press is covering
    it, not whether a fellow magazine is."""
    a, b, news = uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)
    vectors = {a: [1.0, 0.0], b: [1.0, 0.0], news: [0.0, 1.0]}
    # `a` is identical to `b` and orthogonal to the news article. With only the
    # news article as reference, its connectedness must be ~0, not ~1.
    scores = connectedness([a], vectors, [news])
    assert scores[a] < 0.01


def test_selection_filters_columns_and_unreadable_articles() -> None:
    articles, clustered, rates, essay_id, news_id = _corpus(60, 3, 200, 90)
    # Two extra essay articles: a standing column, and one with no body text.
    column_a, column_b, teaser = (uuid.UUID(int=9001), uuid.UUID(int=9002), uuid.UUID(int=9003))
    articles[column_a] = _Article(essay_id, "Politour: eins", slug="woz")
    articles[column_b] = _Article(essay_id, "Politour: zwei", slug="woz")
    articles[teaser] = _Article(
        essay_id, "Eine echte Recherche", slug="woz", status=FulltextStatus.TEASER_ONLY
    )
    news_key = next(k for k, v in articles.items() if v.outlet_id == news_id)  # type: ignore[attr-defined]
    vectors = {key: [1.0, 0.0] for key in articles}
    vectors[news_key] = [1.0, 0.0]
    recurring = {(essay_id, "politour"): 2}

    chosen = choose(articles, clustered, vectors, recurring, rates, SETTINGS)
    picked = {c.article_id for c in chosen}
    assert column_a not in picked, "a standing column is not a story"
    assert column_b not in picked, "a standing column is not a story"
    assert teaser not in picked, "one article with no body text cannot carry a story"


def test_the_cap_keeps_the_best_connected() -> None:
    articles, clustered, rates, essay_id, news_id = _corpus(60, 3, 200, 90)
    news_key = next(k for k, v in articles.items() if v.outlet_id == news_id)  # type: ignore[attr-defined]
    # Every essay article points slightly differently at the one news vector, so
    # connectedness is strictly ordered and the cap has something to choose on.
    vectors = {news_key: [1.0, 0.0]}
    essay_keys = [k for k, v in articles.items() if v.outlet_id == essay_id]  # type: ignore[attr-defined]
    for rank, key in enumerate(essay_keys):
        tilt = rank * 0.01
        vectors[key] = [1.0 - tilt, tilt]
    chosen = choose(articles, clustered, vectors, {}, rates, SETTINGS)
    assert len(chosen) == SETTINGS.singleton_max_per_run
    scores = [c.connectedness for c in chosen]
    assert scores == sorted(scores, reverse=True), "the cap must drop the least relevant"


def _one_candidate():  # type: ignore[no-untyped-def]
    articles, clustered, rates, essay_id, news_id = _corpus(60, 3, 200, 90)
    lone = uuid.UUID(int=9100)
    articles[lone] = _Article(essay_id, "Eine echte Recherche", slug="woz")
    member = next(k for k, v in articles.items() if v.outlet_id == news_id)  # type: ignore[attr-defined]
    vectors = {lone: [1.0, 0.0], member: [1.0, 0.0]}
    return articles, clustered, rates, vectors, lone, member


def test_a_clustering_near_miss_is_not_a_unique_perspective(fake_reranker) -> None:  # type: ignore[no-untyped-def]
    """The failure this filter exists for. "Neutralitätsinitiative: Neutral für
    Putins Kriegskassen?" scored topic 0.790 and event 0.293 -- the top-ranked
    candidate, while being the same event as a published story. Publishing it
    alone asserts the opposite of the truth about it.
    """
    articles, clustered, rates, vectors, _lone, member = _one_candidate()
    chosen = choose(
        articles,
        clustered,
        vectors,
        {},
        rates,
        SETTINGS,
        reranker=fake_reranker(0.30),  # above rerank_threshold: same event
        member_texts={member: "the story"},
        candidate_texts=dict.fromkeys(articles, "text"),
    )
    assert chosen == []


def test_the_same_subject_at_a_different_event_survives(fake_reranker) -> None:  # type: ignore[no-untyped-def]
    articles, clustered, rates, vectors, lone, member = _one_candidate()
    chosen = choose(
        articles,
        clustered,
        vectors,
        {},
        rates,
        SETTINGS,
        reranker=fake_reranker(0.01),  # far below: a different piece on one subject
        member_texts={member: "the story"},
        candidate_texts=dict.fromkeys(articles, "text"),
    )
    assert [c.article_id for c in chosen] == [lone]


def test_without_a_reranker_the_filter_is_skipped_not_failed() -> None:
    """The reranker is optional so the selection stays unit-testable and so a
    caller without one degrades to the earlier behaviour rather than crashing."""
    articles, clustered, rates, vectors, lone, _member = _one_candidate()
    chosen = choose(articles, clustered, vectors, {}, rates, SETTINGS)
    assert [c.article_id for c in chosen] == [lone]


# -- the two guards added after the rebuilt-corpus misfire (docs/decisions/0011)


def test_a_daily_digest_is_not_a_perspective() -> None:
    """The Weltwoche piece published as a unique perspective on 2026-09-07."""
    from unbubble_pipeline.clustering.singletons import looks_like_digest

    assert looks_like_digest(
        "Erdrutschsieg für die AfD, Erkenntnisse aus der Schweiz. Amoklauf: Dickes Lob für "
        "Aargauer Polizeibehörden. ETH-Forscher fordern neue Kernkraftwerke. Unsere "
        "Topdiplomatin Budliger-Artieda macht sich Sorgen über die Schweiz"
    )
    assert not looks_like_digest("Neutralitätsinitiative: Neutral für Putins Kriegskassen?")
    assert not looks_like_digest("Merz reagiert. Die CDU sucht nach Antworten")
    assert not looks_like_digest("Ein Titel mit Dr. Müller und 3.5 Prozent")


def test_a_digest_is_never_eligible() -> None:
    from unbubble_pipeline.clustering.singletons import _eligible

    essay_id = uuid.UUID(int=1)
    digest = _Article(essay_id, "Erstens passiert. Zweitens passiert. Drittens passiert auch.")
    essay = _Article(essay_id, "Ein Essay über die Neutralität")
    articles = {uuid.UUID(int=10): digest, uuid.UUID(int=11): essay}

    assert _eligible(articles, set(), {essay_id}, {}) == [uuid.UUID(int=11)]  # type: ignore[arg-type]


def test_a_young_story_table_cannot_qualify_anyone() -> None:
    """The morning after the story table was rebuilt, membership was empty,
    every outlet read as unclustered, and 21 singletons were minted in two
    days. The rate is not read until the oldest story is a week old."""
    from datetime import UTC, datetime, timedelta

    from unbubble_pipeline.clustering.singletons import enough_history

    now = datetime(2026, 9, 14, tzinfo=UTC)
    assert not enough_history(None, now=now, settings=SETTINGS)
    assert not enough_history(now - timedelta(days=2), now=now, settings=SETTINGS)
    assert enough_history(
        now - timedelta(days=SETTINGS.singleton_min_history_days), now=now, settings=SETTINGS
    )
