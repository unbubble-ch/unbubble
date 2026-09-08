"""Public story queries read one immutable release, never pipeline working state."""

import uuid
from unittest.mock import Mock

from sqlalchemy.dialects import postgresql

from unbubble_api.routers.stories import _latest_published_synthesis, _published_stories
from unbubble_core.enums import Language


def _sql(statement: object) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def test_public_story_gate_requires_a_released_snapshot() -> None:
    sql = _sql(_published_stories())
    assert "story_release.id = story.published_release_id" in sql
    assert "story_release.story_id = story.id" in sql
    assert "story.source_revision" not in sql.split("WHERE", 1)[1]


def test_latest_synthesis_is_pinned_to_the_released_snapshot() -> None:
    db = Mock()

    _latest_published_synthesis(db, uuid.uuid4(), Language.DE)

    statement = db.scalar.call_args.args[0]
    sql = _sql(statement)
    assert "synthesis.release_id = story.published_release_id" in sql
    assert "synthesis.source_revision" not in sql.split("WHERE", 1)[1]
