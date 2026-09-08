"""Public story queries must never combine text and source cards from different revisions."""

import uuid
from unittest.mock import Mock

from sqlalchemy.dialects import postgresql

from unbubble_api.routers.stories import _latest_published_synthesis, _published_stories
from unbubble_core.enums import Language


def _sql(statement: object) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def test_public_story_gate_requires_current_source_revision() -> None:
    assert "synthesis.source_revision = story.source_revision" in _sql(_published_stories())


def test_latest_synthesis_requires_current_source_revision() -> None:
    db = Mock()

    _latest_published_synthesis(db, uuid.uuid4(), Language.DE)

    statement = db.scalar.call_args.args[0]
    assert "synthesis.source_revision = story.source_revision" in _sql(statement)
