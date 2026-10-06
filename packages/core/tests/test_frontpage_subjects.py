"""A subject on the page gets a row of its latest steps (docs/decisions/0032, 0034)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from unbubble_core.frontpage import subject_blocks

DAY = datetime(2026, 10, 6, tzinfo=UTC)


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


def _subject(*stories: uuid.UUID) -> tuple[uuid.UUID, dict[uuid.UUID, uuid.UUID]]:
    thread = uuid.uuid4()
    return thread, dict.fromkeys(stories, thread)


def test_one_step_on_the_page_brings_the_subject_s_earlier_steps_with_it() -> None:
    # The Parmelin case of 2026-10-06: six steps in the pool, one on the page.
    newest, *earlier = _ids(4)
    thread, subject_of = _subject(newest, *earlier)
    reported = {s: DAY - timedelta(days=i) for i, s in enumerate([newest, *earlier])}

    (block,) = subject_blocks([newest], subject_of, {thread: [newest, *earlier]}, reported)

    assert block.story_ids == (newest, *earlier), "newest first, earlier steps included"
    assert block.absorbed == frozenset({newest}), "only what was on the page leaves a section"
    assert block.total == 4


def test_a_subject_with_nothing_on_the_page_gets_no_row() -> None:
    elsewhere, other = _ids(2)
    thread, subject_of = _subject(elsewhere, other)

    assert subject_blocks([], subject_of, {thread: [elsewhere, other]}, {}) == []


def test_a_subject_of_one_story_stays_a_card() -> None:
    alone = uuid.uuid4()
    thread, subject_of = _subject(alone)

    assert subject_blocks([alone], subject_of, {thread: [alone]}, {}) == []


def test_the_lead_neither_anchors_a_row_nor_appears_in_one() -> None:
    lead, step, other = _ids(3)
    thread, subject_of = _subject(lead, step, other)
    members = {thread: [lead, step, other]}

    assert subject_blocks([lead], subject_of, members, {}, exclude=lead) == []
    (block,) = subject_blocks([lead, step], subject_of, members, {}, exclude=lead)
    assert lead not in block.story_ids and block.total == 2


def test_subjects_rank_by_their_most_relevant_story_and_are_capped() -> None:
    anchors = _ids(4)
    threads = _ids(4)
    subject_of: dict[uuid.UUID, uuid.UUID] = {}
    members: dict[uuid.UUID, list[uuid.UUID]] = {}
    for anchor, thread in zip(anchors, threads, strict=True):
        earlier = uuid.uuid4()
        subject_of |= {anchor: thread, earlier: thread}
        members[thread] = [anchor, earlier]

    blocks = subject_blocks(list(reversed(anchors)), subject_of, members, {}, limit=3)

    assert [b.thread_id for b in blocks] == list(reversed(threads))[:3]


def test_a_row_holds_at_most_its_cap_of_the_newest_steps() -> None:
    stories = _ids(8)
    thread, subject_of = _subject(*stories)
    reported = {s: DAY - timedelta(hours=i) for i, s in enumerate(stories)}

    (block,) = subject_blocks(stories[:1], subject_of, {thread: stories}, reported, per_block=6)

    assert block.story_ids == tuple(stories[:6]) and block.total == 8


def test_every_on_page_step_leaves_the_sections_even_past_the_cap() -> None:
    stories = _ids(8)
    thread, subject_of = _subject(*stories)
    reported = {s: DAY - timedelta(hours=i) for i, s in enumerate(stories)}

    (block,) = subject_blocks(stories, subject_of, {thread: stories}, reported, per_block=6)

    assert block.absorbed == frozenset(stories), "the two past the cap would show twice"


def test_a_story_without_a_date_sorts_last() -> None:
    dated, undated = _ids(2)
    thread, subject_of = _subject(dated, undated)

    (block,) = subject_blocks(
        [undated], subject_of, {thread: [undated, dated]}, {dated: DAY - timedelta(days=9)}
    )

    assert block.story_ids == (dated, undated)
