"""A story founded on a new step of an earlier story names that story, and only that.

The link is read off check B's stored ``new_event`` verdicts on the later
story's founding reports (docs/decisions/0028). The pure rule is tested on its
own; the database tests write and read the link the way the gate, the backfill
and the story page do, inside a transaction that is rolled back.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from unbubble_core.db import get_engine
from unbubble_core.enums import ArticleKind, FulltextStatus, Language, StoryStatus
from unbubble_core.follow_ups import (
    StoryState,
    keeper,
    neighbours,
    related_stories,
    reported_at,
    resolve,
)
from unbubble_core.models import (
    Article,
    AttachmentCheck,
    Outlet,
    Story,
    StoryArticle,
    StoryFollowUp,
    StoryRelease,
    StoryReleaseSource,
    StoryThread,
    StoryThreadMember,
)
from unbubble_core.seed import load_seeds
from unbubble_pipeline.clustering.follow_ups import (
    Founding,
    Verdict,
    find_links,
    founding_reports,
    predecessor,
    write_links,
)

NOW = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)


def _id() -> uuid.UUID:
    return uuid.uuid4()


# --- the rule a link is recorded by -----------------------------------------


def test_a_founding_report_called_a_new_step_links_the_story_it_follows() -> None:
    earlier, later, report = _id(), _id(), _id()
    founding = Founding(story_id=later, founded_at=NOW, reports=frozenset({report, _id()}))

    link = predecessor(
        founding,
        [Verdict(earlier, report, NOW - timedelta(minutes=5))],
        {earlier: NOW - timedelta(days=1)},
    )

    assert link is not None
    assert (link.earlier, link.later) == (earlier, later)
    assert (link.founders_on_earlier, link.founders) == (1, 2)


def test_a_verdict_stored_after_the_founding_is_not_part_of_it() -> None:
    earlier, report = _id(), _id()
    founding = Founding(story_id=_id(), founded_at=NOW, reports=frozenset({report}))

    assert (
        predecessor(
            founding,
            [Verdict(earlier, report, NOW + timedelta(minutes=1))],
            {earlier: NOW - timedelta(days=1)},
        )
        is None
    )


def test_only_founding_reports_count() -> None:
    """An article tracked in later says nothing about where the story came from."""
    earlier = _id()
    founding = Founding(story_id=_id(), founded_at=NOW, reports=frozenset({_id()}))

    assert (
        predecessor(
            founding,
            [Verdict(earlier, _id(), NOW - timedelta(minutes=5))],
            {earlier: NOW - timedelta(days=1)},
        )
        is None
    )


def test_a_story_follows_neither_itself_nor_a_story_founded_after_it() -> None:
    later, younger, report = _id(), _id(), _id()
    founding = Founding(story_id=later, founded_at=NOW, reports=frozenset({report}))
    verdicts = [
        Verdict(later, report, NOW - timedelta(minutes=5)),
        Verdict(younger, report, NOW - timedelta(minutes=5)),
    ]

    assert predecessor(founding, verdicts, {later: NOW, younger: NOW + timedelta(hours=1)}) is None


def test_the_story_most_founders_point_at_wins_and_a_tie_goes_to_the_nearer_step() -> None:
    older, newer, other = _id(), _id(), _id()
    a, b, c = _id(), _id(), _id()
    created = {
        older: NOW - timedelta(days=2),
        newer: NOW - timedelta(days=1),
        other: NOW - timedelta(hours=3),
    }
    founding = Founding(story_id=_id(), founded_at=NOW, reports=frozenset({a, b, c}))
    before = NOW - timedelta(minutes=5)

    by_votes = predecessor(
        founding,
        [Verdict(older, a, before), Verdict(older, b, before), Verdict(other, c, before)],
        created,
    )
    by_tie = predecessor(founding, [Verdict(older, a, before), Verdict(newer, b, before)], created)

    assert by_votes is not None and by_votes.earlier == older
    assert by_votes.founders_on_earlier == 2
    assert by_tie is not None and by_tie.earlier == newer


def test_a_perspective_founds_nothing_and_points_at_nothing() -> None:
    report = Article(id=_id(), kind=ArticleKind.REPORT)
    perspective = Article(id=_id(), kind=ArticleKind.PERSPECTIVE)

    assert founding_reports([report, perspective]) == frozenset({report.id})


# --- the rule a link is shown by -----------------------------------------------


def _state(
    story_id: uuid.UUID,
    hours: int,
    status: StoryStatus = StoryStatus.PUBLISHED,
    into: uuid.UUID | None = None,
) -> StoryState:
    return StoryState(story_id, status, into, NOW + timedelta(hours=hours))


def _link(earlier: uuid.UUID, later: uuid.UUID) -> StoryFollowUp:
    return StoryFollowUp(
        earlier_story_id=earlier, later_story_id=later, founders_on_earlier=1, founders=1
    )


def test_a_page_names_its_predecessor_and_its_follow_ups_oldest_first() -> None:
    before, me, first, second = _id(), _id(), _id(), _id()
    states = {
        before: _state(before, -24),
        me: _state(me, 0),
        first: _state(first, 5),
        second: _state(second, 30),
    }
    links = [_link(before, me), _link(me, second), _link(me, first)]

    related = resolve(me, links, states, published=set(states))

    assert related.before == before
    assert related.after == (first, second)


def test_a_story_that_is_not_published_is_not_named_until_it_is() -> None:
    me, candidate, retracted = _id(), _id(), _id()
    states = {
        me: _state(me, 0),
        candidate: _state(candidate, 5, StoryStatus.CANDIDATE),
        retracted: _state(retracted, 6, StoryStatus.RETRACTED),
    }
    links = [_link(me, candidate), _link(me, retracted)]

    assert resolve(me, links, states, published={me}).after == ()
    assert resolve(me, links, states, published={me, candidate}).after == (candidate,)


def test_a_merged_story_stands_for_its_keeper() -> None:
    before, duplicate, keeper_id, me = _id(), _id(), _id(), _id()
    states = {
        before: _state(before, -30),
        keeper_id: _state(keeper_id, -24),
        duplicate: _state(duplicate, -20, StoryStatus.MERGED, into=keeper_id),
        me: _state(me, 0),
    }

    assert keeper(duplicate, states) == keeper_id
    # The page of `me` names the keeper, not the merged duplicate it was founded after.
    assert resolve(me, [_link(duplicate, me)], states, published=set(states)).before == keeper_id
    # The keeper inherits the duplicate's own predecessor and its follow-up.
    inherited = resolve(
        keeper_id, [_link(before, duplicate), _link(duplicate, me)], states, published=set(states)
    )
    assert inherited.before == before
    assert inherited.after == (me,)


def test_a_follow_up_merged_into_its_predecessor_is_not_named_on_it() -> None:
    me, follow_up = _id(), _id()
    states = {
        me: _state(me, 0),
        follow_up: _state(follow_up, 5, StoryStatus.MERGED, into=me),
    }

    assert resolve(me, [_link(me, follow_up)], states, published={me}).after == ()


def test_a_merge_into_an_older_keeper_does_not_turn_a_follow_up_into_a_predecessor() -> None:
    old_keeper, me, follow_up = _id(), _id(), _id()
    states = {
        old_keeper: _state(old_keeper, -48),
        me: _state(me, 0),
        follow_up: _state(follow_up, 5, StoryStatus.MERGED, into=old_keeper),
    }

    assert resolve(me, [_link(me, follow_up)], states, published=set(states)).after == ()


def test_the_newest_follow_ups_are_kept_when_there_are_many() -> None:
    me = _id()
    later = [_id() for _ in range(5)]
    states = {me: _state(me, 0)} | {s: _state(s, i + 1) for i, s in enumerate(later)}

    related = resolve(me, [_link(me, s) for s in later], states, published=set(states), limit=3)

    assert related.after == tuple(later[2:])


# --- against the database ------------------------------------------------------


@pytest.fixture
def session() -> Iterator[Session]:
    try:
        connection = get_engine().connect()
        connection.execute(text("SELECT 1"))
        connection.rollback()
    except Exception:  # absence is the answer here, not an error
        pytest.skip("Postgres not reachable; run `make up` or set UNBUBBLE_DATABASE_URL")
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db_session
    finally:
        db_session.close()
        transaction.rollback()
        connection.close()


def _outlet(session: Session) -> Outlet:
    outlet = session.scalar(select(Outlet).limit(1))
    if outlet is None:
        load_seeds(session)
        outlet = session.scalar(select(Outlet).limit(1))
    assert outlet is not None
    return outlet


def _report(session: Session, outlet: Outlet) -> Article:
    article = Article(
        outlet=outlet,
        url=f"https://example.invalid/follow-up-{uuid.uuid4()}",
        title="Follow-up test",
        language=Language.DE,
        published_at=NOW,
        is_opinion=False,
        paywalled=False,
        is_syndication_primary=True,
        fulltext_status=FulltextStatus.PENDING,
        kind=ArticleKind.REPORT,
    )
    session.add(article)
    return article


def _story(session: Session, founded: datetime, *members: Article) -> Story:
    story = Story(
        slug=f"follow-up-{uuid.uuid4()}",
        status=StoryStatus.CANDIDATE,
        created_at=founded,
    )
    story.story_articles.extend(StoryArticle(article=a) for a in members)
    session.add(story)
    session.flush()
    return story


def _publish(session: Session, story: Story) -> None:
    release = StoryRelease(story_id=story.id, version=1, source_revision=1)
    session.add(release)
    session.flush()
    story.status = StoryStatus.PUBLISHED
    story.published_release_id = release.id
    session.flush()


def test_the_gate_and_the_backfill_record_a_link_once(session: Session) -> None:
    outlet = _outlet(session)
    first, step = _report(session, outlet), _report(session, outlet)
    earlier = _story(session, NOW - timedelta(days=1), first)
    session.add(
        AttachmentCheck(
            story_id=earlier.id,
            article_id=step.id,
            relation="new_event",
            reason="the next step",
            model="test",
            prompt_version="test",
            created_at=NOW - timedelta(minutes=10),
        )
    )
    later = _story(session, NOW, step)
    founding = Founding(story_id=later.id, founded_at=NOW, reports=frozenset({step.id}))

    assert write_links(session, find_links(session, [founding])) == 1
    # Run again, as the backfill after the gate would: nothing moves.
    assert write_links(session, find_links(session, [founding])) == 0
    stored = session.scalars(
        select(StoryFollowUp).where(StoryFollowUp.later_story_id == later.id)
    ).all()
    assert [(row.earlier_story_id, row.founders_on_earlier) for row in stored] == [(earlier.id, 1)]


def test_the_page_names_the_follow_up_once_it_publishes(session: Session) -> None:
    outlet = _outlet(session)
    earlier = _story(session, NOW - timedelta(days=1), _report(session, outlet))
    later = _story(session, NOW, _report(session, outlet))
    session.add(
        StoryFollowUp(
            earlier_story_id=earlier.id,
            later_story_id=later.id,
            founders_on_earlier=1,
            founders=1,
        )
    )
    _publish(session, earlier)

    assert related_stories(session, earlier.id).after == ()

    _publish(session, later)

    assert related_stories(session, earlier.id).after == (later.id,)
    assert related_stories(session, later.id).before == earlier.id


def test_a_named_story_is_dated_by_its_first_release_not_by_a_stray(session: Session) -> None:
    """The Parmelin resignation of 2026-10-02 carried 26 September as its
    earliest member, a chronicle published days before the announcement."""
    outlet = _outlet(session)
    reports = [_report(session, outlet) for _ in range(3)]
    reports[0].published_at = NOW - timedelta(days=6)
    reports[1].published_at = NOW
    reports[2].published_at = NOW + timedelta(hours=1)
    story = _story(session, NOW, *reports)
    release = StoryRelease(story_id=story.id, version=1, source_revision=1)
    session.add(release)
    session.flush()
    session.add_all(
        StoryReleaseSource(release_id=release.id, article_id=a.id, is_commentary=False)
        for a in reports
    )
    session.flush()

    assert reported_at(session, [story.id]) == {story.id: NOW}


def test_a_story_s_neighbours_are_the_steps_just_around_it() -> None:
    first, mid, me, next_, last = (_id() for _ in range(5))
    when = {s: NOW + timedelta(hours=i) for i, s in enumerate((first, mid, me, next_, last))}

    related = neighbours(me, when, limit=3)

    assert related.before == mid
    assert related.after == (next_, last)


def test_a_middle_step_of_a_subject_names_what_came_after_without_a_link_to_it(
    session: Session,
) -> None:
    # The Parmelin case: the later step was founded against the first story,
    # not against the middle one, so no follow-up link joins middle and later.
    outlet = _outlet(session)
    first = _story(session, NOW - timedelta(days=2), _report(session, outlet))
    middle = _story(session, NOW - timedelta(days=1), _report(session, outlet))
    later = _story(session, NOW, _report(session, outlet))
    for story in (first, middle, later):
        _publish(session, story)
    session.add(
        StoryFollowUp(
            later_story_id=middle.id, earlier_story_id=first.id, founders_on_earlier=1, founders=1
        )
    )
    thread = StoryThread(label={"de": "Thema", "fr": "Sujet", "it": "Tema"})
    session.add(thread)
    session.flush()
    session.add_all(
        StoryThreadMember(story_id=s.id, thread_id=thread.id, via="follow_up")
        for s in (first, middle, later)
    )
    session.flush()

    related = related_stories(session, middle.id)

    assert related.before == first.id
    assert related.after == (later.id,)
