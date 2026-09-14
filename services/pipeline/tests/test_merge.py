"""Merging two live stories: the only way two URLs become one page.

Rule 7 says a published story is stable, and the merge honours it by keeping
the loser's row, slug and releases: the slug leads to the keeper, and the
keeper gains the coverage through the ordinary revision path rather than by
having its page rewritten (docs/decisions/0011).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from unbubble_core.enums import StoryStatus
from unbubble_core.models import StoryArticle, StoryMerge
from unbubble_pipeline.review.actions import fold_story


def _article() -> SimpleNamespace:
    article_id = uuid.uuid4()
    outlet = SimpleNamespace(id=uuid.uuid4(), newsroom_id=uuid.uuid4())
    return SimpleNamespace(
        id=article_id,
        outlet=outlet,
        outlet_id=outlet.id,
        language=SimpleNamespace(value="de"),
        published_at=datetime.now(UTC) - timedelta(hours=1),
        syndication_group_id=None,
    )


def _story(*articles: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        slug=f"s-{uuid.uuid4().hex[:6]}",
        status=StoryStatus.PUBLISHED,
        source_revision=3,
        merged_into_id=None,
        first_published_at=None,
        story_articles=[SimpleNamespace(article_id=a.id, article=a) for a in articles],
    )


def test_the_loser_keeps_its_slug_and_points_at_the_keeper(fake_session) -> None:  # type: ignore[no-untyped-def]
    session = fake_session()
    shared, only_in_loser = _article(), _article()
    keeper = _story(shared, _article())
    loser = _story(shared, only_in_loser)

    gained = fold_story(session, loser, keeper, reviewer="joel", note="same bus crash")  # type: ignore[arg-type]

    assert gained == 1
    assert loser.status == StoryStatus.MERGED
    assert loser.merged_into_id == keeper.id
    assert keeper.status == StoryStatus.PUBLISHED
    assert keeper.source_revision == 4
    moved = [row for row in session.added if isinstance(row, StoryArticle)]
    assert [row.article_id for row in moved] == [only_in_loser.id]
    assert all(row.story_id == keeper.id for row in moved)
    log = [row for row in session.added if isinstance(row, StoryMerge)]
    assert len(log) == 1 and log[0].reason == "merged by joel: same bus crash"
    assert (log[0].from_story_id, log[0].into_story_id) == (loser.id, keeper.id)


def test_a_merge_that_adds_nothing_leaves_the_release_valid(fake_session) -> None:  # type: ignore[no-untyped-def]
    session = fake_session()
    shared = _article()
    keeper, loser = _story(shared), _story(shared)

    assert fold_story(session, loser, keeper, reviewer="joel", note="dup") == 0  # type: ignore[arg-type]
    assert keeper.source_revision == 3
    assert loser.status == StoryStatus.MERGED
