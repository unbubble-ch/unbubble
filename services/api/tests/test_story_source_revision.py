"""Public story queries read one immutable release, never pipeline working state."""

import uuid
from unittest.mock import Mock

from sqlalchemy.dialects import postgresql

from unbubble_api.queries import latest_published_synthesis, merged_into, published_stories
from unbubble_core.enums import Language


def _sql(statement: object) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def test_public_story_gate_requires_a_released_snapshot() -> None:
    sql = _sql(published_stories())
    assert "story_release.id = story.published_release_id" in sql
    assert "story_release.story_id = story.id" in sql
    assert "story.source_revision" not in sql.split("WHERE", 1)[1]


def test_latest_synthesis_is_pinned_to_the_released_snapshot() -> None:
    db = Mock()

    latest_published_synthesis(db, uuid.uuid4(), Language.DE)

    statement = db.scalar.call_args.args[0]
    sql = _sql(statement)
    assert "synthesis.release_id = story.published_release_id" in sql
    assert "synthesis.source_revision" not in sql.split("WHERE", 1)[1]


def test_a_merged_slug_is_followed_to_the_live_keeper() -> None:
    """The old URL keeps working, through a chain if need be, and only ever
    lands on a story that is not itself merged away."""
    first, second = uuid.uuid4(), uuid.uuid4()
    db = Mock()
    db.scalar.side_effect = [first, second, None]

    assert merged_into(db, "old-slug") == second
    sql = _sql(db.scalar.call_args_list[0].args[0])
    assert "story.status = " in sql and "story.slug = " in sql


def test_a_slug_that_was_never_merged_leads_nowhere() -> None:
    db = Mock()
    db.scalar.return_value = None
    assert merged_into(db, "live-slug") is None
