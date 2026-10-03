"""Which related stories a story page names: the one before, and what came after.

The pipeline records a link as it was when the later story was founded
(`StoryFollowUp`). Stories then move on: one is merged into an older story of
the same occurrence, another is withdrawn, a third is still waiting for its
first release. So the link is read through those changes here rather than
rewritten when they happen, and a reader is shown only what is finished and
public (docs/decisions/0028):

* a merged story stands for its keeper, the page its old URL leads to;
* a story that is not published is not named, and a candidate's link appears
  once it publishes;
* a story is never named on its own page, which a merge of a follow-up into
  its predecessor would otherwise do;
* an earlier story was founded before this one and a later story after it, so
  a merge into an older keeper cannot turn a follow-up into a predecessor.

At most `MAX_FOLLOW_UPS` later stories are named, the newest ones, because the
list is a pointer to where the subject went and not an archive of it.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from unbubble_core.enums import StoryStatus
from unbubble_core.models import (
    Article,
    Story,
    StoryFollowUp,
    StoryRelease,
    StoryReleaseSource,
)
from unbubble_core.releases import published_stories

#: How many later stories a page names. A subject that ran for a week can
#: have more; the newest three say where it stands now.
MAX_FOLLOW_UPS = 3
#: How many merges a link is followed through, as for a merged slug: two is
#: the realistic maximum, and the bound stops a cycle written by hand.
MERGE_HOPS = 5


@dataclass(frozen=True)
class StoryState:
    """What resolving a link needs to know about one story."""

    id: uuid.UUID
    status: StoryStatus
    merged_into_id: uuid.UUID | None
    created_at: datetime


@dataclass(frozen=True)
class Related:
    """The stories a page names: ids of published stories, oldest first."""

    before: uuid.UUID | None = None
    after: tuple[uuid.UUID, ...] = ()


def keeper(story_id: uuid.UUID, states: Mapping[uuid.UUID, StoryState]) -> uuid.UUID | None:
    """The story ``story_id`` now stands for: itself, or the end of its merges."""
    current = story_id
    for _ in range(MERGE_HOPS + 1):
        state = states.get(current)
        if state is None:
            return None
        if state.status != StoryStatus.MERGED:
            return current
        if state.merged_into_id is None:
            return None
        current = state.merged_into_id
    return None


def resolve(
    story_id: uuid.UUID,
    links: Iterable[StoryFollowUp],
    states: Mapping[uuid.UUID, StoryState],
    published: Iterable[uuid.UUID],
    *,
    limit: int = MAX_FOLLOW_UPS,
) -> Related:
    """The predecessor and follow-ups of ``story_id`` a reader may be shown.

    ``links`` are rows touching ``story_id`` or a story merged into it,
    ``states`` covers every story they name, and ``published`` is the set of
    stories with a public release. Pure, so the rule is tested without a
    database.
    """
    shown = set(published)
    me = states[story_id]
    befores: list[tuple[bool, datetime, uuid.UUID]] = []
    afters: dict[uuid.UUID, datetime] = {}
    for link in links:
        later = keeper(link.later_story_id, states)
        earlier = keeper(link.earlier_story_id, states)
        if later is None or earlier is None or later == earlier:
            continue
        if later == story_id and earlier != story_id and earlier in shown:
            when = states[earlier].created_at
            if when < me.created_at:
                # The link this story was founded with comes before one it
                # inherited from a story merged into it.
                befores.append((link.later_story_id == story_id, when, earlier))
        elif earlier == story_id and later in shown:
            when = states[later].created_at
            if when > me.created_at:
                afters[later] = when
    before = max(befores)[2] if befores else None
    newest = sorted(afters, key=lambda s: (afters[s], str(s)))[-limit:] if limit > 0 else []
    return Related(before=before, after=tuple(newest))


def _states(session: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, StoryState]:
    """States of these stories and of every keeper their merges lead to."""
    states: dict[uuid.UUID, StoryState] = {}
    wanted = set(ids)
    for _ in range(MERGE_HOPS + 1):
        wanted -= set(states)
        if not wanted:
            break
        for row in session.execute(
            select(Story.id, Story.status, Story.merged_into_id, Story.created_at).where(
                Story.id.in_(wanted)
            )
        ):
            states[row.id] = StoryState(row.id, row.status, row.merged_into_id, row.created_at)
        wanted = {
            s.merged_into_id
            for s in states.values()
            if s.status == StoryStatus.MERGED and s.merged_into_id is not None
        }
    return states


def reported_at(session: Session, story_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """When each story's occurrence was reported: the middle of its first release's reports.

    Not `Story.first_published_at`, which is the earliest member ever and
    moves earlier whenever a back-issue joins: the Parmelin resignation of
    2026-10-02 carried 26 September, from a chronicle published days before
    the announcement. The first release is immutable and is what the story
    was published as; the median of its reports cannot be moved by one stray.
    """
    ids = list(story_ids)
    if not ids:
        return {}
    dates: dict[uuid.UUID, list[datetime]] = {}
    rows = session.execute(
        select(StoryRelease.story_id, Article.published_at)
        .join(StoryReleaseSource, StoryReleaseSource.release_id == StoryRelease.id)
        .join(Article, Article.id == StoryReleaseSource.article_id)
        .where(
            StoryRelease.story_id.in_(ids),
            StoryRelease.version == 1,
            StoryReleaseSource.is_commentary.is_(False),
            Article.published_at.is_not(None),
        )
    )
    for story_id, published in rows:
        # Never None after the filter above; the check narrows the column's type.
        if published is not None:
            dates.setdefault(story_id, []).append(published)
    return {story_id: sorted(found)[(len(found) - 1) // 2] for story_id, found in dates.items()}


def related_stories(session: Session, story_id: uuid.UUID) -> Related:
    """What the page of ``story_id`` names before and after it."""
    # The stories this one stands for: itself and everything merged into it,
    # so a link that arose on a duplicate is not lost when it is folded in.
    group = {story_id}
    frontier = {story_id}
    for _ in range(MERGE_HOPS):
        merged = set(
            session.scalars(
                select(Story.id).where(
                    Story.status == StoryStatus.MERGED, Story.merged_into_id.in_(frontier)
                )
            )
        )
        frontier = merged - group
        if not frontier:
            break
        group |= frontier
    links = list(
        session.scalars(
            select(StoryFollowUp).where(
                or_(
                    StoryFollowUp.later_story_id.in_(group),
                    StoryFollowUp.earlier_story_id.in_(group),
                )
            )
        )
    )
    if not links:
        return Related()
    states = _states(
        session,
        {story_id} | {s for link in links for s in (link.later_story_id, link.earlier_story_id)},
    )
    if story_id not in states:
        return Related()
    candidates = set(states)
    published = set(
        session.scalars(
            published_stories().where(Story.id.in_(candidates)).with_only_columns(Story.id)
        )
    )
    return resolve(story_id, links, states, published)


__all__ = [
    "MAX_FOLLOW_UPS",
    "Related",
    "StoryState",
    "keeper",
    "related_stories",
    "reported_at",
    "resolve",
]
