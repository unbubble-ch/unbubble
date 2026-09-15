"""Writing stories: minting one for a new event, growing one that exists.

Clusters are disposable and rebuilt hourly; a story is the stable public unit
and its slug is a permanent URL (docs/ARCHITECTURE.md 6). Which story an
article belongs to is decided in `clustering.tracking` before any cluster is
built, so a cluster that reaches this module is about an event no open story
covers, and a story only ever gains members through `attach_articles`.

The module used to also recognise clusters as continuations of stories by
article overlap and log "merge proposals" when one cluster overlapped two. The
overlap test was the wrong instrument -- a fragment of a large event overlapped
its story below the bar and was minted as a new one, thirty-five times for one
election -- and the proposals had no reader anywhere. Both are gone
(docs/decisions/0011). Merging two live stories is an operator's decision and
lives in `unbubble_pipeline.ops`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.enums import StoryKind, StoryStatus
from unbubble_core.models import Article, Story, StoryArticle
from unbubble_core.sources import distinct_newsrooms


def refresh_counts(story: Story, members: list[Article]) -> None:
    """Denormalised counts, recomputed from the story's whole membership.

    ``members`` is every reporting member the story has, not the articles that
    arrived this run. The previous version took the matched cluster's articles
    and wrote *their* count, so a story holding twenty-seven articles said
    thirteen on 185 of 412 rows. Newsrooms are counted through
    `distinct_newsrooms`, the same rule the gate and the API use.
    """
    story.newsroom_count = len(distinct_newsrooms(members))
    story.article_count = len(members)
    story.language_coverage = sorted({a.language.value for a in members})
    published = [a.published_at for a in members if a.published_at]
    if published:
        earliest = min(published)
        # first_published_at only ever moves earlier: a story does not become
        # newer because later coverage arrived.
        story.first_published_at = (
            earliest
            if story.first_published_at is None
            else min(story.first_published_at, earliest)
        )
    story.last_activity_at = datetime.now(UTC)


def attach_articles(
    session: Session,
    story: Story,
    articles: Iterable[Article],
    *,
    members: list[Article],
) -> int:
    """Add articles to a story; return how many were genuinely new.

    Only genuinely new members move the revision, which is what makes an
    hourly re-run free: a story whose coverage has not changed comes out with
    the same ``source_revision`` it went in with, so nothing downstream
    re-synthesises it and no reader sees it move. ``members`` is the story's
    current membership and is extended in place so the caller's view stays
    current for the counts and for later clusters in the same run.
    """
    known = {a.id for a in members}
    added = 0
    for article in articles:
        if article.id in known:
            continue
        session.add(StoryArticle(story_id=story.id, article_id=article.id))
        members.append(article)
        known.add(article.id)
        added += 1
    if added:
        story.source_revision = (story.source_revision or 1) + 1
        refresh_counts(story, members)
    return added


def create_story(
    session: Session,
    *,
    cluster_id: uuid.UUID | None,
    slug: str,
    articles: list[Article],
    kind: StoryKind = StoryKind.EVENT,
) -> Story:
    """Mint a story for an event, or a debate, we have not seen before.

    A debate has no cluster row: clusters are the event grouping's working
    output, and a debate is formed by subject in `clustering.debates`.
    """
    story = Story(cluster_id=cluster_id, slug=slug, status=StoryStatus.CANDIDATE, kind=kind)
    refresh_counts(story, articles)
    session.add(story)
    session.flush()
    for article in articles:
        session.add(StoryArticle(story_id=story.id, article_id=article.id))
    return story


def with_syndication_siblings(session: Session, articles: list[Article]) -> list[Article]:
    """The articles plus every copy of their texts under another masthead.

    Clustering and tracking see syndication primaries only, so a Tamedia text
    is scored once however many mastheads carry it. The copies still belong on
    the story page -- "auch erschienen in" is the syndication-transparency
    feature -- so they follow their primary into the membership here.
    """
    groups = {a.syndication_group_id for a in articles if a.syndication_group_id is not None}
    if not groups:
        return list(articles)
    known = {a.id for a in articles}
    siblings = session.scalars(
        select(Article).where(Article.syndication_group_id.in_(groups), Article.id.notin_(known))
    ).all()
    return [*articles, *siblings]


__all__ = [
    "attach_articles",
    "create_story",
    "refresh_counts",
    "with_syndication_siblings",
]
