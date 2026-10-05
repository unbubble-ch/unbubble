"""Which subjects get their own block on the front page (docs/decisions/0032).

A subject that keeps producing stories showed as several cards with near
identical headlines: five of the 34 on 2026-10-05 were about one federal
councillor's resignation. When two or more of the stories that reached the
page share a named subject, they leave the ordinary sections and render
together, newest first, directly after the lead.

Pure: the caller resolves which subject each story is in and when each was
reported, so the rule is tested without a database.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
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
    #: What the block shows, newest first, at most ``per_block``.
    story_ids: tuple[uuid.UUID, ...]
    #: Every page story of the subject. All of them leave the ordinary
    #: sections, the ones past the cap included, or the subject would show
    #: twice: as a block and again as a card further down.
    absorbed: frozenset[uuid.UUID]


def subject_blocks(
    ranked: Sequence[uuid.UUID],
    subject_of: Mapping[uuid.UUID, uuid.UUID],
    reported_at: Mapping[uuid.UUID, datetime],
    *,
    exclude: uuid.UUID | None = None,
    limit: int = MAX_SUBJECT_BLOCKS,
    per_block: int = MAX_BLOCK_STORIES,
) -> list[SubjectBlock]:
    """The blocks for the stories that reached the page, most relevant subject first.

    ``ranked`` is the page's stories, most relevant first; ``subject_of`` maps
    a story to its named subject and leaves out stories without one. The lead
    is ``exclude``: it is never a member of a block on its own page, so a
    subject whose other stories number fewer than two forms no block.

    A subject ranks by its most relevant story. Inside a block the newest
    report leads; a story with no reported date sorts last, since it has no
    position in the chronology to claim.
    """
    members: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    order: list[uuid.UUID] = []
    for story_id in ranked:
        thread = subject_of.get(story_id)
        if thread is None or story_id == exclude:
            continue
        if thread not in members:
            order.append(thread)
        members[thread].append(story_id)

    def newest_first(story_id: uuid.UUID) -> tuple[bool, float, str]:
        when = reported_at.get(story_id)
        return (when is None, -when.timestamp() if when else 0.0, str(story_id))

    blocks: list[SubjectBlock] = []
    for thread in order:
        stories = members[thread]
        if len(stories) < 2:
            continue
        shown = tuple(sorted(stories, key=newest_first)[:per_block])
        blocks.append(SubjectBlock(thread, shown, frozenset(stories)))
        if len(blocks) == limit:
            break
    return blocks


__all__ = ["MAX_BLOCK_STORIES", "MAX_SUBJECT_BLOCKS", "SubjectBlock", "subject_blocks"]
