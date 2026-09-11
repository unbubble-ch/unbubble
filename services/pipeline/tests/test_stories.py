"""Matching a cluster to the story it already is.

Clusters are disposable and rebuilt every hour; a story's slug is a permanent
public URL (docs/ARCHITECTURE.md 6). The gap between those two facts is where this
product's worst recorded defect lived: "promote every cluster that has no
story" minted a fresh story every hour and turned 248 real events into 1682
stories, sixteen copies apiece. So the property under test throughout is that a
second run over an unchanged corpus changes nothing at all -- not a row, not a
revision, not a merge proposal.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from unbubble_core.enums import Language, StoryStatus
from unbubble_core.models import Article, Story, StoryArticle, StoryMerge
from unbubble_pipeline.clustering.stories import (
    attach_cluster,
    create_story,
    matching_stories,
    reconcile_duplicates,
    refresh_counts,
)

NEWSROOMS = frozenset({uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)})


@pytest.fixture
def session(fake_session):  # type: ignore[no-untyped-def]
    """The shared stand-in plus the two things story persistence asks of it.

    `query(...).filter(...).delete()` is how an absorbed story's membership rows
    are cleared, and `flush` hands out ids the way a real session does --
    `create_story` reads the story's id straight afterwards to register its
    membership, and an index keyed on None is exactly the state that mints
    duplicates.
    """

    class _Query:
        def __init__(self, owner: Any) -> None:
            self._owner = owner

        def filter(self, *_args: Any) -> _Query:
            return self

        def delete(self) -> int:
            self._owner.bulk_deletes += 1
            return 0

    class _Session(fake_session):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.bulk_deletes = 0

        def flush(self) -> None:
            super().flush()
            for obj in self.added:
                if getattr(obj, "id", None) is None and hasattr(type(obj), "id"):
                    obj.id = uuid.uuid4()

        def query(self, *_args: Any) -> _Query:
            return _Query(self)

    return _Session


def _article(minutes_ago: int = 0, language: Language = Language.DE) -> Article:
    article = Article(
        url=f"https://example.ch/{uuid.uuid4()}",
        title="Eine Meldung",
        language=language,
        published_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
    )
    article.id = uuid.uuid4()
    return article


def _story(status: StoryStatus = StoryStatus.CANDIDATE, *, created: int = 0) -> Story:
    story = Story(slug=f"story-{uuid.uuid4().hex[:8]}", status=status)
    story.id = uuid.uuid4()
    story.source_revision = 1
    story.created_at = datetime.now(UTC) - timedelta(minutes=created)
    return story


# -- recognising a story we already have ------------------------------------


def test_a_cluster_is_recognised_by_partial_overlap() -> None:
    """A story gains articles as coverage grows, so an exact match is the
    exception rather than the rule."""
    old, new = _article(), _article()
    story_id = uuid.uuid4()

    assert matching_stories({old.id, new.id}, {story_id: {old.id}}, {old.id: {story_id}}) == [
        story_id
    ]


def test_a_single_shared_article_is_not_a_continuation() -> None:
    """Below the ratio the two are different events that happen to share a
    source, and folding them together would publish an incoherent story."""
    shared = _article()
    others = [_article() for _ in range(5)]
    story_id = uuid.uuid4()
    membership = {story_id: {shared.id, *(a.id for a in others[:3])}}

    assert (
        matching_stories(
            {shared.id, others[3].id, others[4].id, _article().id},
            membership,
            {shared.id: {story_id}},
        )
        == []
    )


def test_the_best_match_leads() -> None:
    """The rest are merge proposals, so which one is "the" story decides which
    URL survives."""
    shared = [_article(), _article()]
    weak, strong = uuid.uuid4(), uuid.uuid4()
    membership = {
        weak: {shared[0].id, _article().id, _article().id, _article().id},
        strong: {shared[0].id, shared[1].id},
    }
    story_of_article = {shared[0].id: {weak, strong}, shared[1].id: {strong}}

    assert matching_stories({a.id for a in shared}, membership, story_of_article)[0] == strong


# -- idempotence ------------------------------------------------------------


def test_an_unchanged_cluster_changes_nothing(session) -> None:  # type: ignore[no-untyped-def]
    """The property the sixteen-copies defect violated. An hourly run over a
    corpus that has not moved must not write a row or bump a revision: a bumped
    `source_revision` re-synthesises the story and spends a human review on text
    nobody changed."""
    db = session()
    articles = [_article(minutes_ago=i) for i in range(3)]
    story = _story()
    membership = {story.id: {a.id for a in articles}}

    for _ in range(2):
        merges = attach_cluster(
            db,
            story,
            cluster_id=uuid.uuid4(),
            articles=articles,
            newsrooms=NEWSROOMS,
            membership=membership,
            also_matched=[],
        )
        assert merges == 0

    assert db.added == [], "no membership row may be written twice"
    assert story.source_revision == 1


def test_new_coverage_moves_the_revision_once(session) -> None:  # type: ignore[no-untyped-def]
    db = session()
    articles = [_article(minutes_ago=i) for i in range(3)]
    story = _story()
    membership = {story.id: {articles[0].id}}

    attach_cluster(
        db,
        story,
        cluster_id=uuid.uuid4(),
        articles=articles,
        newsrooms=NEWSROOMS,
        membership=membership,
        also_matched=[],
    )
    assert story.source_revision == 2
    assert {row.article_id for row in db.added if isinstance(row, StoryArticle)} == {
        articles[1].id,
        articles[2].id,
    }

    db.added.clear()
    attach_cluster(
        db,
        story,
        cluster_id=uuid.uuid4(),
        articles=articles,
        newsrooms=NEWSROOMS,
        membership=membership,
        also_matched=[],
    )
    assert story.source_revision == 2, "the same coverage a second time is not a new revision"
    assert db.added == []


def test_a_second_matching_story_is_proposed_never_executed(session) -> None:  # type: ignore[no-untyped-def]
    """Collapsing two stories changes what a live URL shows, so it is a human's
    decision (docs/ARCHITECTURE.md 6)."""
    db = session()
    articles = [_article()]
    story, other = _story(), _story()

    merges = attach_cluster(
        db,
        story,
        cluster_id=uuid.uuid4(),
        articles=articles,
        newsrooms=NEWSROOMS,
        membership={story.id: {articles[0].id}},
        also_matched=[other.id],
    )

    assert merges == 1
    proposals = [row for row in db.added if isinstance(row, StoryMerge)]
    assert [(p.from_story_id, p.into_story_id) for p in proposals] == [(other.id, story.id)]
    assert db.deleted == [], "nothing is merged away automatically"


def test_a_new_story_is_recognised_by_the_next_cluster_in_the_same_run(session) -> None:  # type: ignore[no-untyped-def]
    """The indexes are updated as the row is written, or a second cluster that
    overlaps it mints a near-duplicate before the run is even over."""
    db = session()
    articles = [_article(minutes_ago=i) for i in range(2)]
    membership: dict[uuid.UUID, set[uuid.UUID]] = {}
    story_of_article: dict[uuid.UUID, set[uuid.UUID]] = {a.id: set() for a in articles}

    story = create_story(
        db,
        cluster_id=uuid.uuid4(),
        slug="eine-meldung",
        articles=articles,
        newsrooms=NEWSROOMS,
        membership=membership,
        story_of_article=story_of_article,
    )

    assert story.id is not None
    assert matching_stories({a.id for a in articles}, membership, story_of_article) == [story.id]


# -- the denormalised counts ------------------------------------------------


def test_counts_are_newsrooms_and_articles_both() -> None:
    """ "7 Artikel, 3 Redaktionen" is the syndication-transparency feature, so
    the two numbers are stored separately and neither substitutes for the other
    (docs/sources.md 3.3)."""
    story = _story()
    articles = [_article(minutes_ago=i) for i in range(7)]
    articles[0].language = Language.FR

    refresh_counts(story, articles, NEWSROOMS)

    assert (story.article_count, story.newsroom_count) == (7, 3)
    assert story.language_coverage == ["de", "fr"]


def test_a_story_does_not_become_newer_when_later_coverage_arrives() -> None:
    story = _story()
    first = _article(minutes_ago=600)
    refresh_counts(story, [first], NEWSROOMS)
    original = story.first_published_at

    refresh_counts(story, [first, _article(minutes_ago=0)], NEWSROOMS)

    assert story.first_published_at == original


# -- collapsing stories that are one event ----------------------------------


def test_a_candidate_duplicate_is_absorbed_into_the_older_story(session) -> None:  # type: ignore[no-untyped-def]
    """Two clusters covering one event became two stories, and the feed then
    showed the same headline twice."""
    keeper, duplicate = _story(created=60), _story(created=10)
    shared, extra = _article(), _article()
    db = session(scalars=[keeper, duplicate])
    membership = {keeper.id: {shared.id}, duplicate.id: {shared.id, extra.id}}

    proposals = reconcile_duplicates(db, membership)

    assert proposals == 1
    assert db.deleted == [duplicate]
    assert membership[keeper.id] == {shared.id, extra.id}
    assert keeper.source_revision == 2


def test_a_published_story_is_never_absorbed(session) -> None:  # type: ignore[no-untyped-def]
    """A published story's URL is live, so the overlap is logged for a human
    rather than resolved by the pipeline."""
    keeper, published = _story(created=60), _story(StoryStatus.PUBLISHED, created=10)
    shared = _article()
    db = session(scalars=[keeper, published])

    proposals = reconcile_duplicates(db, {keeper.id: {shared.id}, published.id: {shared.id}})

    assert proposals == 1
    assert db.deleted == []
    assert [type(row) for row in db.added] == [StoryMerge]


def test_reconciling_twice_proposes_nothing_the_second_time(session) -> None:  # type: ignore[no-untyped-def]
    """The first pass leaves one story holding everything, so the second has no
    overlap to find -- which is what keeps an hourly job from filing the same
    merge proposal every hour until someone has read 24 of them."""
    keeper, duplicate = _story(created=60), _story(created=10)
    shared, extra = _article(), _article()
    membership = {keeper.id: {shared.id}, duplicate.id: {shared.id, extra.id}}

    reconcile_duplicates(session(scalars=[keeper, duplicate]), membership)
    del membership[duplicate.id]

    second = session(scalars=[keeper])
    assert reconcile_duplicates(second, membership) == 0
    assert second.added == []
