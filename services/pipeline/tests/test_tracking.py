"""Attaching an article to the story it continues, before any cluster is built.

Each case is a shape the rebuild-then-reconcile design got wrong on production
(docs/decisions/0011): a fragment of a large event minted as a new story, one
article in two stories, and a story drifting into its own aftermath.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from unbubble_core.enums import StoryStatus
from unbubble_pipeline.clustering.rerank_edges import ordered
from unbubble_pipeline.clustering.tracking import (
    OpenStory,
    anchor_ids,
    assign,
    attach_score,
    cluster_attaches,
    founding_ids,
    is_open,
    open_stories,
    pairs_to_score,
    propose,
    within_lead,
)

NOW = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


def _scores(pairs: dict[tuple[uuid.UUID, uuid.UUID], float]) -> dict:  # type: ignore[type-arg]
    return {ordered(a, b): score for (a, b), score in pairs.items()}


# -- open or closed ----------------------------------------------------------


def _span(oldest_days: float, newest_days: float) -> tuple[datetime, datetime]:
    return NOW - timedelta(days=oldest_days), NOW - timedelta(days=newest_days)


def test_a_story_closes_after_the_open_period() -> None:
    assert is_open(_span(2, 2), now=NOW, open_days=3, max_age_days=7)
    assert not is_open(_span(4, 4), now=NOW, open_days=3, max_age_days=7)
    # No dated member: cannot be placed in time, so it takes nothing.
    assert not is_open(None, now=NOW, open_days=3, max_age_days=7)


def test_rolling_coverage_closes_at_the_maximum_age() -> None:
    """A new strike every day kept a war story open for a replayed week and
    grew it to forty articles; the founding coverage bounds its lifetime."""
    assert is_open(_span(6, 0.1), now=NOW, open_days=3, max_age_days=7)
    assert not is_open(_span(8, 0.1), now=NOW, open_days=3, max_age_days=7)


def _member(
    published: datetime | None,
    article_id: uuid.UUID | None = None,
    *,
    added: datetime | None = None,
) -> SimpleNamespace:
    article_id = article_id or uuid.uuid4()
    return SimpleNamespace(
        article_id=article_id,
        added_at=added,
        article=SimpleNamespace(id=article_id, published_at=published),
    )


def _story(
    members: list[SimpleNamespace],
    *,
    status: StoryStatus = StoryStatus.PUBLISHED,
    created: datetime = NOW,
    releases: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        status=status,
        created_at=created,
        story_articles=members,
        releases=releases or [],
    )


def test_only_trackable_open_stories_are_offered_oldest_first() -> None:
    fresh = _member(NOW - timedelta(hours=1))
    stale = _member(NOW - timedelta(days=10))
    older = _story([fresh], created=NOW - timedelta(days=2))
    newer = _story([_member(NOW)], created=NOW - timedelta(days=1))
    closed = _story([stale])
    retracted = _story([_member(NOW)], status=StoryStatus.RETRACTED)
    merged = _story([_member(NOW)], status=StoryStatus.MERGED)

    opened = open_stories(
        [newer, retracted, closed, older, merged],
        now=NOW,
        open_days=3,
        max_age_days=7,
        anchor_size=8,
    )

    assert [o.story_id for o in opened] == [older.id, newer.id]


# -- anchors ---------------------------------------------------------------


def test_anchors_are_the_first_release_not_the_latest_members() -> None:
    """Election night founded the story; the Bundestag debate two days later
    joined it. A new article has to match election night."""
    founding = [_member(NOW - timedelta(days=3, hours=h)) for h in (2, 1, 0)]
    later = _member(NOW - timedelta(days=1))
    first_release = SimpleNamespace(
        version=1,
        sources=[SimpleNamespace(article=m.article, is_commentary=False) for m in founding]
        + [
            SimpleNamespace(
                article=SimpleNamespace(id=uuid.uuid4(), published_at=NOW), is_commentary=True
            )
        ],
    )
    second_release = SimpleNamespace(
        version=2,
        sources=[SimpleNamespace(article=later.article, is_commentary=False)],
    )
    story = _story([*founding, later], releases=[second_release, first_release])

    anchors = anchor_ids(story, size=8)  # type: ignore[arg-type]

    assert set(anchors) == {m.article_id for m in founding}
    assert anchors[0] == founding[0].article_id  # earliest first
    assert later.article_id not in anchors


def test_anchors_fall_back_to_the_working_members_and_are_capped() -> None:
    members = [_member(NOW - timedelta(minutes=m)) for m in range(12)]
    story = _story(members)

    anchors = anchor_ids(story, size=8)  # type: ignore[arg-type]

    assert len(anchors) == 8
    # Earliest published first: the largest minutes-ago values.
    assert anchors[0] == members[-1].article_id


def test_before_a_release_only_the_founding_cluster_anchors() -> None:
    """The Lucens fire, 2026-09-25: six reports founded the story at 15:21; at
    15:45 tracking attached two pieces about FC Zürich fans stopping trains,
    published six days earlier. Sorted by publication they became the first
    anchors, and the next runs matched the Sion match, the Super League round
    and the National League against them. A later arrival, however early it
    was published, is not the coverage the story was founded on."""
    minted = NOW - timedelta(hours=5)
    fire = [_member(NOW - timedelta(hours=12 - h), added=minted) for h in range(6)]
    fans = [
        _member(NOW - timedelta(days=6, hours=h), added=minted + timedelta(minutes=24))
        for h in range(2)
    ]
    story = _story([*fans, *fire])

    anchors = anchor_ids(story, size=8)  # type: ignore[arg-type]

    assert set(anchors) == {m.article_id for m in fire}
    assert founding_ids(story) == {m.article_id for m in fire}  # type: ignore[arg-type]


def test_in_a_crowded_first_release_the_founders_come_first() -> None:
    """A first release can already hold what tracking attached before it; the
    cap of eight must not trade a founder for an earlier-published arrival."""
    minted = NOW - timedelta(days=1)
    founders = [_member(NOW - timedelta(hours=20 - h), added=minted) for h in range(3)]
    arrivals = [
        _member(NOW - timedelta(days=5, hours=h), added=minted + timedelta(hours=1))
        for h in range(9)
    ]
    release = SimpleNamespace(
        version=1,
        sources=[
            SimpleNamespace(article=m.article, is_commentary=False) for m in [*arrivals, *founders]
        ],
    )
    story = _story([*arrivals, *founders], releases=[release])

    anchors = anchor_ids(story, size=8)  # type: ignore[arg-type]

    assert anchors[:3] == tuple(m.article_id for m in founders)
    assert len(anchors) == 8


def test_an_open_story_knows_when_its_founding_coverage_began() -> None:
    first = NOW - timedelta(hours=10)
    story = _story([_member(first, added=NOW), _member(first + timedelta(hours=2), added=NOW)])

    (opened,) = open_stories([story], now=NOW, open_days=3, max_age_days=7, anchor_size=8)  # type: ignore[list-item]

    assert opened.founded_at == first


# -- how far back a story reaches --------------------------------------------


def test_an_article_well_before_the_founding_coverage_does_not_join() -> None:
    """Of 256 production attachments published more than a day before their
    story's founding coverage, 223 fail the bar against the founders or were
    never scored against them; a reading of the 33 that pass finds about four
    of the same event."""
    story = OpenStory(
        story_id=uuid.uuid4(), anchors=tuple(_ids(3)), members=frozenset(), founded_at=NOW
    )
    early, morning, undated, later = _ids(4)
    published = {
        early: NOW - timedelta(days=6),
        morning: NOW - timedelta(hours=10),
        undated: None,
        later: NOW + timedelta(hours=3),
    }
    proposed = {a: [story.story_id] for a in published}

    kept = within_lead(proposed, published, {story.story_id: story}, lead=timedelta(hours=24))

    assert set(kept) == {morning, undated, later}


def test_the_lead_bound_drops_one_story_and_keeps_another() -> None:
    article = uuid.uuid4()
    old = OpenStory(
        story_id=uuid.uuid4(), anchors=tuple(_ids(1)), members=frozenset(), founded_at=NOW
    )
    undated = OpenStory(story_id=uuid.uuid4(), anchors=tuple(_ids(1)), members=frozenset())
    later = OpenStory(
        story_id=uuid.uuid4(),
        anchors=tuple(_ids(1)),
        members=frozenset(),
        founded_at=NOW + timedelta(days=3),
    )
    stories = {s.story_id: s for s in (old, undated, later)}

    kept = within_lead(
        {article: [later.story_id, old.story_id, undated.story_id]},
        {article: NOW},
        stories,
        lead=timedelta(hours=24),
    )

    assert kept == {article: [old.story_id, undated.story_id]}


# -- scoring and assignment --------------------------------------------------


def test_attach_score_averages_the_best_three_anchors() -> None:
    article, *anchors = _ids(6)
    scores = _scores(
        {(article, a): s for a, s in zip(anchors, (0.9, 0.1, 0.5, 0.7, 0.0), strict=True)}
    )

    assert attach_score(article, anchors, scores) == (0.9 + 0.7 + 0.5) / 3
    # An unscored candidate is None, not zero: the caller must not attach on it.
    assert attach_score(uuid.uuid4(), anchors, scores) is None


def test_one_lucky_score_cannot_attach_on_its_own() -> None:
    """A single 0.98 in the wrong direction once merged three unrelated fires."""
    article, *anchors = _ids(4)
    scores = _scores(
        {(article, anchors[0]): 0.98, (article, anchors[1]): 0.0, (article, anchors[2]): 0.0}
    )
    story = OpenStory(story_id=uuid.uuid4(), anchors=tuple(anchors), members=frozenset(anchors))

    assert assign({article: [story.story_id]}, {story.story_id: story}, scores, threshold=0.5) == {}


def test_an_article_joins_exactly_one_story_the_best_one() -> None:
    """The failure this replaces: the same article in two published stories."""
    article = uuid.uuid4()
    weak = OpenStory(story_id=uuid.uuid4(), anchors=tuple(_ids(2)), members=frozenset())
    strong = OpenStory(story_id=uuid.uuid4(), anchors=tuple(_ids(2)), members=frozenset())
    scores = _scores(
        {(article, a): 0.3 for a in weak.anchors} | {(article, a): 0.8 for a in strong.anchors}
    )

    chosen = assign(
        {article: [weak.story_id, strong.story_id]},
        {weak.story_id: weak, strong.story_id: strong},
        scores,
        threshold=0.15,
    )

    assert chosen == {article: strong.story_id}


def test_a_tie_goes_to_the_older_story() -> None:
    """The older story is the one whose URL readers already have."""
    article = uuid.uuid4()
    older = OpenStory(story_id=uuid.uuid4(), anchors=tuple(_ids(1)), members=frozenset())
    newer = OpenStory(story_id=uuid.uuid4(), anchors=tuple(_ids(1)), members=frozenset())
    scores = _scores({(article, older.anchors[0]): 0.6, (article, newer.anchors[0]): 0.6})

    chosen = assign(
        {article: [older.story_id, newer.story_id]},
        {older.story_id: older, newer.story_id: newer},
        scores,
        threshold=0.15,
    )

    assert chosen == {article: older.story_id}


def test_below_the_threshold_nothing_attaches() -> None:
    article = uuid.uuid4()
    story = OpenStory(story_id=uuid.uuid4(), anchors=tuple(_ids(3)), members=frozenset())
    scores = _scores({(article, a): 0.1 for a in story.anchors})

    assert (
        assign({article: [story.story_id]}, {story.story_id: story}, scores, threshold=0.15) == {}
    )


def test_retrieval_hits_on_members_propose_their_stories_in_order() -> None:
    a_members, b_members = _ids(2), _ids(2)
    a = OpenStory(story_id=uuid.uuid4(), anchors=tuple(a_members), members=frozenset(a_members))
    b = OpenStory(story_id=uuid.uuid4(), anchors=tuple(b_members), members=frozenset(b_members))
    candidate, loner = _ids(2)

    proposed = propose(
        {candidate: [b_members[0], a_members[1], b_members[1]], loner: [uuid.uuid4()]}, [a, b]
    )

    assert proposed == {candidate: [b.story_id, a.story_id]}
    assert pairs_to_score(proposed, {a.story_id: a, b.story_id: b}) == {
        ordered(candidate, m) for m in [*a_members, *b_members]
    }


# -- fragments of one burst ---------------------------------------------------


def test_a_fragment_joins_when_most_of_it_matches() -> None:
    """Thirty articles in one hour still split under the size bound; the
    pieces are disjoint, so only their cross scores can reunite them."""
    story_members = _ids(3)
    fragment = _ids(4)
    scores = _scores(
        {(f, m): 0.7 for f in fragment[:3] for m in story_members}
        | {(fragment[3], m): 0.0 for m in story_members}
    )

    assert cluster_attaches(fragment, story_members, scores, threshold=0.15)
    # Two of fifteen agreeing is a neighbouring event, not a fragment.
    mostly_unrelated = _ids(6)
    scores = _scores(
        {(f, m): 0.9 for f in mostly_unrelated[:2] for m in story_members}
        | {(f, m): 0.0 for f in mostly_unrelated[2:] for m in story_members}
    )
    assert not cluster_attaches(mostly_unrelated, story_members, scores, threshold=0.15)
    assert not cluster_attaches([], story_members, scores, threshold=0.15)


def test_a_fragment_is_measured_against_the_founders_not_the_last_fragment() -> None:
    """`story_gate` passes the minted story's founding cluster. A second
    fragment that matches only the first fragment to join is a neighbouring
    event one hop away, and chaining those hops is how a burst walks off."""
    founders, first, second = _ids(3), _ids(3), _ids(3)
    scores = _scores(
        {(f, m): 0.7 for f in first for m in founders}
        | {(s, f): 0.7 for s in second for f in first}
        | {(s, m): 0.0 for s in second for m in founders}
    )

    assert cluster_attaches(first, founders, scores, threshold=0.2)
    assert not cluster_attaches(second, founders, scores, threshold=0.2)
    # Against the grown membership it would pass, which is the hop.
    assert cluster_attaches(second, [*founders, *first], scores, threshold=0.2)
