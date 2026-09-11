"""Turning a cluster into a story, and keeping it the same story next hour.

Clusters are disposable and rebuilt hourly; a story is the stable public unit
and its slug is a permanent URL (docs/ARCHITECTURE.md 6). Everything here exists to hold
that line across runs. "Promote every cluster that has no story" is the shape
that does not: it minted a fresh story every hour and produced 1682 stories
from 248 real events, sixteen copies apiece.

So a cluster is matched to an existing story by article overlap and updated in
place. The whole module is therefore written to be idempotent -- running it
twice over an unchanged corpus must add nothing, bump no revision and propose
no merge.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.enums import StoryStatus
from unbubble_core.models import Article, Story, StoryArticle, StoryMerge

#: How much of the smaller set must overlap for a cluster and an existing story
#: to count as the same event. Deliberately generous: a story gains articles as
#: coverage grows, so an exact match is the exception.
STORY_MATCH_RATIO = 0.5


def matching_stories(
    article_ids: set[uuid.UUID],
    membership: dict[uuid.UUID, set[uuid.UUID]],
    story_of_article: dict[uuid.UUID, set[uuid.UUID]],
) -> list[uuid.UUID]:
    """Existing stories this cluster is a continuation of, best first."""
    candidates: set[uuid.UUID] = set()
    for article_id in article_ids:
        candidates |= story_of_article.get(article_id, set())

    scored: list[tuple[float, int, uuid.UUID]] = []
    for story_id in candidates:
        existing = membership[story_id]
        overlap = len(article_ids & existing)
        if not overlap:
            continue
        ratio = overlap / min(len(article_ids), len(existing))
        if ratio >= STORY_MATCH_RATIO:
            scored.append((ratio, overlap, story_id))
    scored.sort(reverse=True)
    return [story_id for _, _, story_id in scored]


def refresh_counts(story: Story, articles: list[Article], newsrooms: frozenset[uuid.UUID]) -> None:
    """Denormalised counts, recomputed whenever membership changes."""
    story.newsroom_count = len(newsrooms)
    story.article_count = len(articles)
    story.language_coverage = sorted({a.language.value for a in articles})
    published = [a.published_at for a in articles if a.published_at]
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


def attach_cluster(
    session: Session,
    story: Story,
    *,
    cluster_id: uuid.UUID,
    articles: list[Article],
    newsrooms: frozenset[uuid.UUID],
    membership: dict[uuid.UUID, set[uuid.UUID]],
    also_matched: list[uuid.UUID],
) -> int:
    """Fold this cluster into a story we already have, and return merge proposals.

    Only genuinely new members move the revision. That is what makes an hourly
    re-run free: a story whose coverage has not changed comes out of this with
    the same `source_revision` it went in with, so nothing downstream
    re-synthesises it and no reader sees it move.

    ``also_matched`` are the other stories this same cluster overlapped. Each is
    logged as a merge proposal and never executed: collapsing two stories
    changes what a URL shows, which is a decision for a human (docs/ARCHITECTURE.md 6).
    """
    article_ids = {a.id for a in articles}
    added = article_ids - membership[story.id]
    for article_id in added:
        session.add(StoryArticle(story_id=story.id, article_id=article_id))
    if added:
        story.source_revision = (story.source_revision or 1) + 1
    membership[story.id] |= added
    story.cluster_id = cluster_id
    refresh_counts(story, articles, newsrooms)

    for other in also_matched:
        session.add(
            StoryMerge(
                from_story_id=other,
                into_story_id=story.id,
                reason=(
                    "re-clustering placed both stories' articles in one "
                    f"cluster ({len(article_ids)} articles)"
                ),
            )
        )
    return len(also_matched)


def create_story(
    session: Session,
    *,
    cluster_id: uuid.UUID,
    slug: str,
    articles: list[Article],
    newsrooms: frozenset[uuid.UUID],
    membership: dict[uuid.UUID, set[uuid.UUID]],
    story_of_article: dict[uuid.UUID, set[uuid.UUID]],
) -> Story:
    """Mint a story for an event we have not seen before.

    The membership indexes are updated as the row is written, so a second
    cluster later in the same run recognises this story instead of minting a
    near-duplicate of it.
    """
    story = Story(cluster_id=cluster_id, slug=slug, status=StoryStatus.CANDIDATE)
    refresh_counts(story, articles, newsrooms)
    session.add(story)
    session.flush()
    for article in articles:
        session.add(StoryArticle(story_id=story.id, article_id=article.id))
    article_ids = {a.id for a in articles}
    membership[story.id] = set(article_ids)
    for article_id in article_ids:
        story_of_article[article_id].add(story.id)
    return story


def _same_event_overlap(mine: set[uuid.UUID], theirs: set[uuid.UUID]) -> int:
    """Shared articles, or zero unless they are a large enough share to matter.

    The share is measured against the *smaller* story, so a four-article story
    contained inside a twenty-article one counts as the same event rather than
    as a fifth of one.
    """
    if not mine or not theirs:
        return 0
    overlap = len(mine & theirs)
    if not overlap or overlap / min(len(mine), len(theirs)) < STORY_MATCH_RATIO:
        return 0
    return overlap


def _absorb(
    session: Session,
    keeper: Story,
    other: Story,
    membership: dict[uuid.UUID, set[uuid.UUID]],
    overlap: int,
) -> None:
    """Move a candidate story's articles into the older story and delete it.

    The keeper's ``source_revision`` only moves when it actually gained an
    article: a merge that adds nothing new leaves the published release valid.
    """
    mine, theirs = membership.get(keeper.id, set()), membership.get(other.id, set())
    for article_id in theirs - mine:
        session.add(StoryArticle(story_id=keeper.id, article_id=article_id))
    if theirs - mine:
        keeper.source_revision = (keeper.source_revision or 1) + 1
    membership[keeper.id] = mine | theirs
    session.add(
        StoryMerge(
            from_story_id=other.id,
            into_story_id=keeper.id,
            reason=f"{overlap} shared articles; absorbed while still a candidate",
        )
    )
    session.flush()
    session.query(StoryArticle).filter(StoryArticle.story_id == other.id).delete()
    session.delete(other)


def reconcile_duplicates(session: Session, membership: dict[uuid.UUID, set[uuid.UUID]]) -> int:
    """Collapse stories that turned out to be the same event.

    The clustering bias is towards splitting, which is right -- a merged story
    is incoherent while a split one is merely smaller. But two clusters covering
    one event become two stories, and the feed then shows "Jean-Michel Cina
    quitte la présidence de la SSR" twice, which is the same defect wearing a
    different coat.

    A candidate story was never published, so it can be absorbed outright: its
    articles move to the older story, which keeps its URL. A *published* story
    is never touched -- collapsing it would change what a live URL shows -- so
    the overlap is logged as a merge proposal for a human instead
    (docs/ARCHITECTURE.md 6).
    """
    stories = {
        story.id: story for story in session.scalars(select(Story).order_by(Story.created_at))
    }
    absorbed: set[uuid.UUID] = set()
    proposals = 0

    ordered = list(stories.values())
    for index, keeper in enumerate(ordered):
        if keeper.id in absorbed:
            continue
        for other in ordered[index + 1 :]:
            if other.id in absorbed or other.id == keeper.id:
                continue
            overlap = _same_event_overlap(
                membership.get(keeper.id, set()), membership.get(other.id, set())
            )
            if not overlap:
                continue

            if other.status == StoryStatus.PUBLISHED or keeper.status == StoryStatus.PUBLISHED:
                session.add(
                    StoryMerge(
                        from_story_id=other.id,
                        into_story_id=keeper.id,
                        reason=f"{overlap} shared articles; one side is published",
                    )
                )
            else:
                _absorb(session, keeper, other, membership, overlap)
                absorbed.add(other.id)
            proposals += 1

    return proposals


__all__ = [
    "STORY_MATCH_RATIO",
    "attach_cluster",
    "create_story",
    "matching_stories",
    "reconcile_duplicates",
    "refresh_counts",
]
