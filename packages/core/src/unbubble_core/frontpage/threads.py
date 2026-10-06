"""Which subjects get a row on the front page (docs/decisions/0032, 0034).

A subject that keeps producing stories showed as several cards with near
identical headlines: five of the 34 on 2026-10-05 were about one federal
councillor's resignation. Its stories now render together, newest first,
in one row of a band under the broad stories.

A subject is anchored on any of its steps that reached the page through the
ordinary selection, and its row then shows the subject's latest steps,
whether or not those won a place of their own (decision 0034). Requiring two
steps to win separately, as 0032 first did, let a subject's steps compete
against each other: on 2026-10-06 the Parmelin succession had six steps in
the 72-hour pool and one on the page, so it showed as a single card the day
a new step arrived.

Pure: the caller resolves which subject each story is in, each subject's
published members and when each was reported, so the rule is tested
without a database.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

#: Subjects at most. Each is one row of the band, so three keep the ordinary
#: sections, which carry the balance this page exists for, within one screen
#: of the lead.
MAX_SUBJECT_BLOCKS = 3
#: Stories a subject's row holds. Three fill the width and the rest scroll
#: sideways, so six keep how a week-long subject began on the page.
MAX_BLOCK_STORIES = 6


@dataclass(frozen=True)
class SubjectBlock:
    """One subject as the page renders it: its stories, newest first."""

    thread_id: uuid.UUID
    #: What the row shows, newest first, at most ``per_block``.
    story_ids: tuple[uuid.UUID, ...]
    #: The subject's stories that reached the page on their own. They leave
    #: the ordinary sections, the ones past the cap included, or the subject
    #: would show twice: as a row and again as a card further down.
    absorbed: frozenset[uuid.UUID]
    #: How many published stories the subject has, the lead aside.
    total: int


def subject_blocks(
    ranked: Sequence[uuid.UUID],
    subject_of: Mapping[uuid.UUID, uuid.UUID],
    members: Mapping[uuid.UUID, Sequence[uuid.UUID]],
    reported_at: Mapping[uuid.UUID, datetime],
    *,
    exclude: uuid.UUID | None = None,
    limit: int = MAX_SUBJECT_BLOCKS,
    per_block: int = MAX_BLOCK_STORIES,
) -> list[SubjectBlock]:
    """The rows for the page, most relevant anchor first.

    ``ranked`` is the stories the selection put on the page, most relevant
    first; ``subject_of`` maps a story to its named subject and leaves out
    stories without one; ``members`` lists each subject's published stories.
    A subject gets a row when one of its stories is on the page and it has
    at least two stories in all. The lead is ``exclude``: it never anchors a
    row and never appears in one, so the page does not show it twice.

    A subject ranks by its most relevant story on the page. Inside a row the
    newest report leads; a story with no reported date sorts last, since it
    has no position in the chronology to claim.
    """
    on_page = set(ranked)
    order: list[uuid.UUID] = []
    for story_id in ranked:
        thread = subject_of.get(story_id)
        if thread is not None and story_id != exclude and thread not in order:
            order.append(thread)

    def newest_first(story_id: uuid.UUID) -> tuple[bool, float, str]:
        when = reported_at.get(story_id)
        return (when is None, -when.timestamp() if when else 0.0, str(story_id))

    blocks: list[SubjectBlock] = []
    for thread in order:
        stories = [s for s in dict.fromkeys(members.get(thread, ())) if s != exclude]
        if len(stories) < 2:
            continue
        shown = tuple(sorted(stories, key=newest_first)[:per_block])
        blocks.append(
            SubjectBlock(thread, shown, frozenset(s for s in stories if s in on_page), len(stories))
        )
        if len(blocks) == limit:
            break
    return blocks


__all__ = ["MAX_BLOCK_STORIES", "MAX_SUBJECT_BLOCKS", "SubjectBlock", "subject_blocks"]
