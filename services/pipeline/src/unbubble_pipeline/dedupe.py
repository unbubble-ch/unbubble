"""Collapsing article rows that are one article stored twice.

`ingest.article_key` decides the address an article is stored under. Rows
written before a publisher's key rule existed sit under whatever address their
feed gave, so one article can occupy two rows -- Le Temps through its RSS
permalink and through its sitemap's section path -- and every story that
holds both lists the piece twice. This module brings stored rows in line with
the key rule: every row moves to its key, and rows that share a key become one.

What the collapse may and may not touch follows rule 7. A story's row, slug,
status, releases and syntheses are left alone. Inside a release, a source row
that pointed at the discarded copy is pointed at the kept one, and where the
release already cites the kept one the second citation is dropped: the release
then lists the same articles it always did, each once. Syntheses name outlets,
never article rows, so none of them describes anything that changed.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, delete, exists, func, select, update
from sqlalchemy.orm import Session, aliased, selectinload

from unbubble_core.enums import FulltextStatus, StoryStatus
from unbubble_core.models import (
    Article,
    ArticleContent,
    ClusterMember,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
    StoryReleaseSource,
)
from unbubble_core.sources import distinct_newsrooms
from unbubble_pipeline.ingest import article_key

#: Metadata the kept row takes from a discarded copy when it has none of its
#: own. Each was filled by whichever discovery or fetch happened to reach that
#: copy, so the copies' union is the most complete record of the article.
_FILLABLE = (
    "title",
    "teaser",
    "published_at",
    "is_opinion",
    # The kind decides where the kept row may go; losing it with the copy
    # would hold a classified article out of every story until it is asked
    # again.
    "kind",
    "kind_reason",
    "gists",
    "title_translations",
    "extraction",
    "preview_image_url",
    "preview_image_credit",
    "preview_image_credit_source",
)


@dataclass
class Report:
    """What a collapse did, or in a dry run would do."""

    rekeyed: int = 0
    groups: int = 0
    discarded: list[uuid.UUID] = field(default_factory=list)
    release_rows_dropped: int = 0
    release_rows_repointed: int = 0
    published_stories_deduplicated: set[uuid.UUID] = field(default_factory=set)
    #: Stories whose working set held only the discarded copy while another
    #: live story holds the kept one. An article belongs to one story (decision
    #: 0011), so these lose the member; their published releases do not.
    stories_losing_a_member: dict[uuid.UUID, str] = field(default_factory=dict)
    refused: list[str] = field(default_factory=list)
    by_outlet: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    #: Stories whose working set changed, so whose counts are recomputed.
    touched_stories: set[uuid.UUID] = field(default_factory=set)


def collapse_duplicates(session: Session, *, outlet: str | None = None) -> Report:
    """Re-key every article to `article_key` and fold rows that share a key.

    Idempotent: a second run finds every row already under its key and no key
    held twice, and changes nothing. The caller owns the transaction, so a
    dry run is this followed by a rollback. `outlet` limits the pass to one
    outlet's rows, by slug.
    """
    report = Report()
    query = select(Article.id, Article.url, Article.outlet_id).order_by(Article.created_at)
    if outlet is not None:
        query = query.where(Article.outlet.has(Outlet.slug == outlet))
    rows = session.execute(query).all()
    by_key: dict[str, list[uuid.UUID]] = defaultdict(list)
    outlets_of: dict[str, set[uuid.UUID]] = defaultdict(set)
    stored: dict[uuid.UUID, str] = {}
    for article_id, url, outlet_id in rows:
        key = article_key(url)
        by_key[key].append(article_id)
        outlets_of[key].add(outlet_id)
        stored[article_id] = url

    published = _published_citations(session)
    for key, ids in by_key.items():
        if len(ids) == 1:
            if stored[ids[0]] != key:
                _rekey(session, session.get_one(Article, ids[0]), key)
                report.rekeyed += 1
            continue
        if len(outlets_of[key]) > 1:
            # One address under two mastheads is a question about the seeds,
            # not a duplicate to fold: which outlet published it decides the
            # lean and ownership a reader is shown.
            report.refused.append(key)
            continue
        _fold_group(session, key, ids, published, report)

    _refresh_counts(session, report)
    return report


def _published_citations(session: Session) -> dict[uuid.UUID, int]:
    """How many public releases cite each article: the copy readers see."""
    counts: dict[uuid.UUID, int] = {}
    for article_id, count in session.execute(
        select(StoryReleaseSource.article_id, func.count())
        .join(Story, Story.published_release_id == StoryReleaseSource.release_id)
        .group_by(StoryReleaseSource.article_id)
    ):
        counts[article_id] = count
    return counts


def _fold_group(
    session: Session,
    key: str,
    ids: list[uuid.UUID],
    published: dict[uuid.UUID, int],
    report: Report,
) -> None:
    articles = session.scalars(
        select(Article)
        .options(selectinload(Article.outlet), selectinload(Article.content))
        .where(Article.id.in_(ids))
    ).all()
    member_of = _memberships(session, ids)
    # Keep the copy the public pages already cite, then the one a story works
    # with, then the one with text; the oldest breaks a tie. Every move below
    # is then as small as it can be.
    keeper = min(
        articles,
        key=lambda a: (
            -published.get(a.id, 0),
            not _live(member_of.get(a.id, {})),
            a.fulltext_status != FulltextStatus.FETCHED,
            a.created_at,
        ),
    )
    copies = [a for a in articles if a.id != keeper.id]
    report.groups += 1
    report.by_outlet[keeper.outlet.slug] += len(copies)

    readable = keeper.canonical_url or next(
        (a.canonical_url for a in copies if a.canonical_url), None
    )
    if readable is None:
        readable = next((a.url for a in articles if a.url != key), None)

    for copy in copies:
        _repoint(session, copy, keeper, member_of, report)
        _absorb(keeper, copy)
        report.discarded.append(copy.id)

    discarded = [c.id for c in copies]
    for copy in copies:
        session.expunge(copy)
    # Database-level cascades clear the derived rows -- pair scores, map
    # points, relationship samples -- that nothing needs to carry over.
    session.execute(
        delete(Article).where(Article.id.in_(discarded)),
        execution_options={"synchronize_session": False},
    )
    # Only now: the key may have been a discarded copy's address a moment ago.
    keeper.url = key
    keeper.canonical_url = readable if readable != key else None
    session.flush()


def _memberships(
    session: Session, ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, StoryStatus]]:
    """Every story each article is a working member of, with its status."""
    found: dict[uuid.UUID, dict[uuid.UUID, StoryStatus]] = defaultdict(dict)
    for story_id, article_id, status in session.execute(
        select(StoryArticle.story_id, StoryArticle.article_id, Story.status)
        .join(Story, Story.id == StoryArticle.story_id)
        .where(StoryArticle.article_id.in_(ids))
    ):
        found[article_id][story_id] = status
    return found


def _live(stories: dict[uuid.UUID, StoryStatus]) -> set[uuid.UUID]:
    # A merged story keeps its members only as history; its keeper was given
    # copies of them when it was folded (`review.actions.fold_story`).
    return {story_id for story_id, status in stories.items() if status != StoryStatus.MERGED}


def _repoint(
    session: Session,
    copy: Article,
    keeper: Article,
    member_of: dict[uuid.UUID, dict[uuid.UUID, StoryStatus]],
    report: Report,
) -> None:
    """Move every reference from `copy` to `keeper`, never citing it twice."""
    other = aliased(StoryReleaseSource)
    # A release citing the article once as coverage and once as commentary
    # keeps the coverage reading, as `_snapshot_sources` would have.
    session.execute(
        update(StoryReleaseSource)
        .where(
            StoryReleaseSource.article_id == keeper.id,
            StoryReleaseSource.is_commentary.is_(True),
            exists().where(
                other.release_id == StoryReleaseSource.release_id,
                other.article_id == copy.id,
                other.is_commentary.is_(False),
            ),
        )
        .values(is_commentary=False, topic_similarity=None, event_score=None),
        execution_options={"synchronize_session": False},
    )
    both = select(StoryReleaseSource.release_id).where(StoryReleaseSource.article_id == keeper.id)
    report.published_stories_deduplicated.update(
        session.scalars(
            select(Story.id).where(
                Story.published_release_id.in_(both),
                exists().where(
                    StoryReleaseSource.release_id == Story.published_release_id,
                    StoryReleaseSource.article_id == copy.id,
                ),
            )
        )
    )
    report.release_rows_dropped += _rowcount(
        session.execute(
            delete(StoryReleaseSource).where(
                StoryReleaseSource.article_id == copy.id,
                StoryReleaseSource.release_id.in_(both),
            ),
            execution_options={"synchronize_session": False},
        )
    )
    report.release_rows_repointed += _rowcount(
        session.execute(
            update(StoryReleaseSource)
            .where(StoryReleaseSource.article_id == copy.id)
            .values(article_id=keeper.id),
            execution_options={"synchronize_session": False},
        )
    )

    kept = member_of[keeper.id]
    for story_id, status in member_of.get(copy.id, {}).items():
        report.touched_stories.add(story_id)
        membership = and_(StoryArticle.story_id == story_id, StoryArticle.article_id == copy.id)
        if story_id in kept:
            # Both copies in one story: the story keeps the article, once.
            session.execute(
                delete(StoryArticle).where(membership),
                execution_options={"synchronize_session": False},
            )
        elif status == StoryStatus.MERGED or not _live(kept):
            # The keeper works in no live story, or this one is history, so
            # the keeper takes the copy's place rather than the story losing it.
            session.execute(
                update(StoryArticle).where(membership).values(article_id=keeper.id),
                execution_options={"synchronize_session": False},
            )
            kept[story_id] = status
        else:
            # An article belongs to one live story (decision 0011), and the
            # keeper already has one. This story's working set loses the
            # member; its published release goes on citing the article.
            session.execute(
                delete(StoryArticle).where(membership),
                execution_options={"synchronize_session": False},
            )
            report.stories_losing_a_member[story_id] = session.get_one(Story, story_id).slug

    for model in (StoryCommentary, ClusterMember):
        _move_links(session, model, copy.id, keeper.id)

    if keeper.content is None and copy.content is not None:
        session.execute(
            update(ArticleContent)
            .where(ArticleContent.article_id == copy.id)
            .values(article_id=keeper.id),
            execution_options={"synchronize_session": False},
        )
        keeper.fulltext_status = copy.fulltext_status
        keeper.fetched_at = copy.fetched_at
        keeper.fulltext_attempts = max(keeper.fulltext_attempts, copy.fulltext_attempts)
        keeper.paywalled = copy.paywalled
        session.expire(keeper, ["content"])
        session.expire(copy, ["content"])


def _move_links(session: Session, model: Any, copy_id: uuid.UUID, keeper_id: uuid.UUID) -> None:
    """Re-point a (parent, article) link table, dropping links the keeper has."""
    parent = next(c for c in model.__table__.primary_key.columns if c.name != "article_id")
    kept = aliased(model)
    session.execute(
        delete(model).where(
            model.article_id == copy_id,
            exists().where(
                and_(
                    getattr(kept, parent.name) == getattr(model, parent.name),
                    kept.article_id == keeper_id,
                )
            ),
        ),
        execution_options={"synchronize_session": False},
    )
    session.execute(
        update(model).where(model.article_id == copy_id).values(article_id=keeper_id),
        execution_options={"synchronize_session": False},
    )


def _absorb(keeper: Article, copy: Article) -> None:
    for name in _FILLABLE:
        if not getattr(keeper, name) and getattr(copy, name):
            setattr(keeper, name, getattr(copy, name))
    if keeper.syndication_group_id is None and copy.syndication_group_id is not None:
        keeper.syndication_group_id = copy.syndication_group_id
        keeper.is_syndication_primary = copy.is_syndication_primary


def _rekey(session: Session, article: Article, key: str) -> None:
    # The address the feed gave stays the reader's link until a fetch records
    # a better one; the key is only how the row is recognised.
    if article.canonical_url is None:
        article.canonical_url = article.url
    article.url = key
    session.flush()


def _refresh_counts(session: Session, report: Report) -> None:
    """Denormalised counts for every story whose working set changed.

    Only the three counts, not `clustering.stories.refresh_counts`: that also
    stamps `last_activity_at`, and a story whose coverage did not change must
    not look active because a duplicate was removed from it.
    """
    touched = report.touched_stories
    if not touched:
        return
    session.flush()
    session.expire_all()
    stories = session.scalars(
        select(Story)
        .options(
            selectinload(Story.story_articles)
            .selectinload(StoryArticle.article)
            .selectinload(Article.outlet)
        )
        .where(Story.id.in_(touched))
    ).all()
    for story in stories:
        members = [link.article for link in story.story_articles]
        story.article_count = len(members)
        story.newsroom_count = len(distinct_newsrooms(members))
        story.language_coverage = sorted({a.language.value for a in members})


def _rowcount(result: Any) -> int:
    return int(getattr(result, "rowcount", 0) or 0)
