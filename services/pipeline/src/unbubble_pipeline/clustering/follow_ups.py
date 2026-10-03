"""Which earlier story a newly founded story follows.

A story is one occurrence (docs/decisions/0022). When check B reads an article
proposed for an open story and calls it ``new_event``, the article reports a
new step on that story's subject: it stays out of the older story and may
found one of its own. To a reader the two are still one subject on two cards,
and neither page said so. This module records the link between them, from the
verdicts check B already stored, so it costs no model call
(docs/decisions/0028).

The rule: a story T follows S when one of T's founding reports was called
``new_event`` against S before T was founded. Founding reports only, because
check B is asked of reports when it tracks (decision 0023), and because a
founder is what check A has already confirmed as T's occurrence: an article
tracked into T later says nothing about where T came from. When the founders
point at several stories, the one most of them point at wins, and on a tie the
newer one, which is the nearer step.

What a reader is then shown -- only published stories, a merged story's
keeper, never a retracted one -- is decided when the page is read
(`unbubble_core.follow_ups`), so this row never needs rewriting after a merge.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from unbubble_core.enums import ArticleKind, StoryStatus
from unbubble_core.models import Article, AttachmentCheck, Story, StoryFollowUp

#: The relation check B gives a new step on an open story's subject.
NEW_EVENT = "new_event"


@dataclass(frozen=True)
class Founding:
    """What deciding a story's predecessor needs to know about the story."""

    story_id: uuid.UUID
    #: When the story was founded. A verdict stored after it was not part of
    #: the founding.
    founded_at: datetime
    #: Its founding reports.
    reports: frozenset[uuid.UUID]


@dataclass(frozen=True)
class Verdict:
    """One stored ``new_event`` verdict: ``article_id`` is a new step of ``story_id``."""

    story_id: uuid.UUID
    article_id: uuid.UUID
    created_at: datetime


@dataclass(frozen=True)
class Link:
    earlier: uuid.UUID
    later: uuid.UUID
    founders_on_earlier: int
    founders: int


def predecessor(
    founding: Founding,
    verdicts: Iterable[Verdict],
    created: Mapping[uuid.UUID, datetime],
) -> Link | None:
    """The earlier story ``founding`` follows, or None.

    ``created`` gives each verdict's story its founding time. A verdict counts
    only if it is about one of the founding reports, was stored no later than
    the founding, and names a story founded before this one: a story cannot
    follow itself or something that did not exist yet.
    """
    votes: Counter[uuid.UUID] = Counter()
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for verdict in verdicts:
        if verdict.article_id not in founding.reports or verdict.story_id == founding.story_id:
            continue
        if verdict.created_at > founding.founded_at:
            continue
        earlier_at = created.get(verdict.story_id)
        if earlier_at is None or earlier_at >= founding.founded_at:
            continue
        key = (verdict.story_id, verdict.article_id)
        if key not in seen:
            seen.add(key)
            votes[verdict.story_id] += 1
    if not votes:
        return None
    best = max(votes, key=lambda story_id: (votes[story_id], created[story_id], str(story_id)))
    return Link(
        earlier=best,
        later=founding.story_id,
        founders_on_earlier=votes[best],
        founders=len(founding.reports),
    )


def _verdicts(session: Session, articles: Collection[uuid.UUID]) -> list[Verdict]:
    if not articles:
        return []
    return [
        Verdict(story_id=story_id, article_id=article_id, created_at=created_at)
        for story_id, article_id, created_at in session.execute(
            select(
                AttachmentCheck.story_id, AttachmentCheck.article_id, AttachmentCheck.created_at
            ).where(
                AttachmentCheck.relation == NEW_EVENT,
                AttachmentCheck.article_id.in_(list(articles)),
            )
        )
    ]


def find_links(session: Session, foundings: Iterable[Founding]) -> list[Link]:
    """The links these stories' founding verdicts support, without writing them."""
    foundings = list(foundings)
    verdicts = _verdicts(session, {a for f in foundings for a in f.reports})
    earlier_ids = {v.story_id for v in verdicts}
    created: dict[uuid.UUID, datetime] = {}
    if earlier_ids:
        # A withdrawn story leads nowhere, so it is no candidate: when the
        # founders also point at a live story, that one is the link. A merged
        # story stays one, since its page leads to its keeper.
        rows = session.execute(
            select(Story.id, Story.created_at).where(
                Story.id.in_(earlier_ids), Story.status != StoryStatus.RETRACTED
            )
        )
        created = dict(rows.tuples().all())
    by_article: dict[uuid.UUID, list[Verdict]] = {}
    for verdict in verdicts:
        by_article.setdefault(verdict.article_id, []).append(verdict)
    links = []
    for founding in foundings:
        mine = [v for a in founding.reports for v in by_article.get(a, ())]
        link = predecessor(founding, mine, created)
        if link is not None:
            links.append(link)
    return links


def write_links(session: Session, links: Iterable[Link]) -> int:
    """Store links, leaving a story that already has its predecessor alone.

    Idempotent: a link is recorded once, at founding or by the backfill, and
    never replaced, so re-running either cannot move a published page's
    "what came before" to another story.
    """
    rows = [
        {
            "later_story_id": link.later,
            "earlier_story_id": link.earlier,
            "founders_on_earlier": link.founders_on_earlier,
            "founders": link.founders,
        }
        for link in links
    ]
    if not rows:
        return 0
    result = session.execute(
        insert(StoryFollowUp)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["later_story_id"])
        .returning(StoryFollowUp.later_story_id)
    )
    return len(result.all())


def founding_reports(articles: Iterable[Article]) -> frozenset[uuid.UUID]:
    """The reports among a story's founders; a perspective founds nothing (0023)."""
    return frozenset(a.id for a in articles if a.kind == ArticleKind.REPORT)


__all__ = [
    "NEW_EVENT",
    "Founding",
    "Link",
    "Verdict",
    "find_links",
    "founding_reports",
    "predecessor",
    "write_links",
]
