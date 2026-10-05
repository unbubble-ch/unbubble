"""A subject block needs its name in every language (rule 8); a joined subject is its keeper."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from unbubble_api.queries import subjects_of
from unbubble_core.db import get_engine
from unbubble_core.enums import Language, StoryStatus
from unbubble_core.models import Story, StoryThread, StoryThreadMember

NAMES = {"de": "Parmelin-Rücktritt", "fr": "Démission de Parmelin", "it": "Dimissioni di Parmelin"}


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


def _member(session: Session, label: dict[str, str] | None, *, merged: bool = False) -> Story:
    story = Story(slug=f"subject-{uuid.uuid4()}", status=StoryStatus.PUBLISHED)
    thread = StoryThread(label=label)
    session.add_all([story, thread])
    session.flush()
    if merged:
        keeper = StoryThread(label=NAMES)
        session.add(keeper)
        session.flush()
        thread.merged_into_id = keeper.id
    session.add(StoryThreadMember(story_id=story.id, thread_id=thread.id, via="follow_up"))
    session.flush()
    return story


def test_a_named_subject_is_served_in_the_reader_s_language(session: Session) -> None:
    story = _member(session, NAMES)

    subject_of, labels = subjects_of(session, [story.id], Language.FR)

    assert labels[subject_of[story.id]] == "Démission de Parmelin"


@pytest.mark.parametrize("label", [None, {"de": "Parmelin-Rücktritt", "fr": "Démission"}])
def test_a_subject_not_named_in_every_language_forms_no_block(
    session: Session, label: dict[str, str] | None
) -> None:
    story = _member(session, label)

    assert subjects_of(session, [story.id], Language.DE) == ({}, {})


def test_a_subject_joined_into_another_is_not_served_under_its_own_id(session: Session) -> None:
    story = _member(session, NAMES, merged=True)

    assert subjects_of(session, [story.id], Language.DE) == ({}, {})
