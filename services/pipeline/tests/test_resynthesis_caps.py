"""Regression tests for mature-story re-synthesis caps and coverage-delta rules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from unbubble_core.config import Settings
from unbubble_core.enums import Language, RatingDimension
from unbubble_pipeline.synthesis import selection


def _outlet(slug: str, lean_value: float | None = 0.0) -> SimpleNamespace:
    ratings = (
        [SimpleNamespace(dimension=RatingDimension.LEFT_RIGHT, value=lean_value, side=None)]
        if lean_value is not None
        else []
    )
    return SimpleNamespace(slug=slug, newsroom_id=uuid.uuid4(), ratings=ratings)


def _member(
    slug: str,
    *,
    added_at: datetime,
    language: Language = Language.DE,
    lean_value: float | None = 0.0,
) -> SimpleNamespace:
    article = SimpleNamespace(
        id=uuid.uuid4(),
        language=language,
        published_at=added_at,
        syndication_group_id=None,
        outlet=_outlet(slug, lean_value),
        extraction={},
    )
    return SimpleNamespace(article_id=article.id, article=article, added_at=added_at)


def _story(members: list[SimpleNamespace]) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        slug="mature-story",
        published_release_id=uuid.uuid4(),
        story_articles=members,
        commentary=[],
    )


def test_mature_story_skips_single_same_lean_same_language_newsroom() -> None:
    since = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    before = [_member(f"centre-{i}", added_at=since - timedelta(hours=2)) for i in range(5)]
    extra = _member("centre-extra", added_at=since + timedelta(hours=1), lean_value=5.0)
    story = _story([*before, extra])

    assert selection.outgrown(story, since, settings=Settings()) is None  # type: ignore[arg-type]


def test_mature_story_resynthesises_when_new_political_lean_joins() -> None:
    since = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    before = [_member(f"centre-{i}", added_at=since - timedelta(hours=2)) for i in range(5)]
    left_voice = _member("woz", added_at=since + timedelta(hours=1), lean_value=-80.0)
    story = _story([*before, left_voice])

    reason = selection.outgrown(story, since, settings=Settings())  # type: ignore[arg-type]
    assert reason is not None and "political lean" in reason


def test_mature_story_resynthesises_when_two_new_newsrooms_join() -> None:
    since = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    before = [_member(f"centre-{i}", added_at=since - timedelta(hours=2)) for i in range(5)]
    extras = [
        _member("centre-a", added_at=since + timedelta(hours=1)),
        _member("centre-b", added_at=since + timedelta(hours=2)),
    ]
    story = _story([*before, *extras])

    reason = selection.outgrown(story, since, settings=Settings())  # type: ignore[arg-type]
    assert reason is not None and "2 new newsroom" in reason


def test_offer_respects_resynthesis_max_versions_cap() -> None:
    now = datetime(2026, 12, 10, 20, 0, tzinfo=UTC)
    last_attempt = now - timedelta(hours=8)
    story = _story(
        [
            _member("a", added_at=last_attempt - timedelta(hours=1)),
            _member("b", added_at=last_attempt + timedelta(hours=1)),
        ]
    )
    cfg = Settings(resynthesis_max_versions=6)

    assert (
        selection.offer(
            story,  # type: ignore[arg-type]
            delivered=True,
            last_attempt=last_attempt,
            released_at=last_attempt,
            first_released_at=last_attempt - timedelta(days=2),
            version_count=6,
            now=now,
            settings=cfg,
        )
        == "skip"
    )
    assert (
        selection.offer(
            story,  # type: ignore[arg-type]
            delivered=True,
            last_attempt=last_attempt,
            released_at=last_attempt,
            first_released_at=last_attempt - timedelta(days=2),
            version_count=5,
            now=now,
            settings=cfg,
        )
        == "now"
    )
