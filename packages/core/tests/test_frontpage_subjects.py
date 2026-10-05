"""A subject with two or more stories on the page becomes one block (docs/decisions/0032)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from unbubble_core.frontpage import subject_blocks

DAY = datetime(2026, 10, 5, tzinfo=UTC)


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


def test_two_stories_of_one_subject_form_a_block_newest_first() -> None:
    older, newer, alone = _ids(3)
    thread = uuid.uuid4()
    reported = {older: DAY - timedelta(days=3), newer: DAY}

    blocks = subject_blocks([older, alone, newer], {older: thread, newer: thread}, reported)

    assert [(b.thread_id, b.story_ids) for b in blocks] == [(thread, (newer, older))]


def test_one_story_of_a_subject_stays_a_card() -> None:
    story = uuid.uuid4()

    assert subject_blocks([story], {story: uuid.uuid4()}, {}) == []


def test_the_lead_is_never_in_a_block_on_its_own_page() -> None:
    lead, step = _ids(2)
    thread = uuid.uuid4()

    blocks = subject_blocks([lead, step], {lead: thread, step: thread}, {}, exclude=lead)

    assert blocks == [], "without the lead one story is left, and one story is a card"


def test_subjects_rank_by_their_most_relevant_story_and_are_capped() -> None:
    stories = _ids(8)
    threads = _ids(4)
    subject_of = {s: threads[i // 2] for i, s in enumerate(stories)}

    blocks = subject_blocks(list(reversed(stories)), subject_of, {}, limit=3)

    assert [b.thread_id for b in blocks] == [threads[3], threads[2], threads[1]]


def test_stories_past_the_cap_leave_the_sections_all_the_same() -> None:
    stories = _ids(6)
    thread = uuid.uuid4()
    reported = {s: DAY - timedelta(hours=i) for i, s in enumerate(stories)}

    (block,) = subject_blocks(stories, dict.fromkeys(stories, thread), reported, per_block=4)

    assert block.story_ids == tuple(stories[:4])
    assert block.absorbed == frozenset(stories), "the rest would show the subject twice"


def test_a_story_without_a_date_sorts_last() -> None:
    dated, undated = _ids(2)
    thread = uuid.uuid4()

    (block,) = subject_blocks(
        [undated, dated], {dated: thread, undated: thread}, {dated: DAY - timedelta(days=9)}
    )

    assert block.story_ids == (dated, undated)
