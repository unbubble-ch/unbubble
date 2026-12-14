"""Story feed and story detail -- the centrepiece routes.

Only the HTTP concerns live here: which parameters a caller may send, which
status codes come back, and the order the pieces are assembled in. Which rows
to load is `queries`; what they look like once served is `mappers`.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from unbubble_api.archive import day_of
from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_api.errors import NOT_FOUND, not_found
from unbubble_api.mappers import (
    story_card,
    story_commentary,
    story_source,
    story_summary,
    synthesis_read,
    translated_title,
)
from unbubble_api.queries import (
    latest_published_synthesis,
    merged_into,
    published_headlines,
    published_stories,
    release_loads,
    released_sources,
)
from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.follow_ups import related_stories, reported_at
from unbubble_core.models import Story, StoryRelease
from unbubble_core.schemas import Page, RelatedStory, StoryCard, StoryDetail
from unbubble_core.sources import group_sources

router = APIRouter(prefix="/stories", tags=["stories"])


@router.get("", summary="Story feed")
def list_stories(
    db: DbSession,
    language: CurrentLanguage,
    settings: AppSettings,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    only_language: Annotated[Language | None, Query()] = None,
    tag: Annotated[str | None, Query(max_length=60)] = None,
) -> Page[StoryCard]:
    """Published stories, newest first, as cards.

    Cards rather than summaries: every consumer of this list (the sitemap,
    `llms.txt`, the Markdown front page) reads a title, a slug, a count and a
    date, and the full outlet shape per card made a page of twenty 295 KB.
    `outlet_slugs` resolves against `/v1/outlets`.

    ``only_language`` is opt-in and filters by *coverage*, not by the reader's
    interface language. Leaving it unset returns the whole country, which is
    the product thesis rather than an oversight (docs/product.md 8.1).
    """
    stmt = published_stories()
    if only_language is not None:
        stmt = stmt.where(StoryRelease.language_coverage.contains([only_language.value]))
    if tag:
        stmt = stmt.where(StoryRelease.topic_tags.contains([tag]))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    return Page[StoryCard](
        items=story_cards(
            db,
            stmt.order_by(Story.first_published_at.desc().nullslast()).limit(limit).offset(offset),
            language,
            settings,
        ),
        total=total,
        limit=limit,
        offset=offset,
    )


def story_cards(
    db: Session, stmt: Select[Story], language: Language, settings: Settings
) -> list[StoryCard]:
    """The cards for the stories ``stmt`` selects, in its order.

    Every list of cards is built here, the feed and the archive alike, so a
    story's card reads the same wherever it is listed: one headline lookup for
    the whole list, and the same summary the story page extends.
    """
    stories = list(db.scalars(stmt.options(*release_loads())))
    headlines = published_headlines(db, [story.id for story in stories], language)
    tracked = tracked_newsrooms(db)
    return [
        story_card(story_summary(story, headlines.get(story.id), language, settings, tracked))
        for story in stories
    ]


@router.get("/{slug}", summary="Story detail", responses=NOT_FOUND)
def get_story(
    slug: str, db: DbSession, language: CurrentLanguage, settings: AppSettings
) -> StoryDetail:
    story = db.scalar(published_stories().where(Story.slug == slug).options(*release_loads()))
    if story is None:
        # A merged story's slug stays a working address: it answers with the
        # story it was folded into, and the page redirects to that slug
        # (docs/decisions/0011). Followed through a chain of merges, bounded so
        # a cycle written by hand cannot loop.
        keeper = merged_into(db, slug)
        if keeper is not None:
            story = db.scalar(
                published_stories().where(Story.id == keeper).options(*release_loads())
            )
    if story is None:
        raise not_found("story")

    synthesis = latest_published_synthesis(db, story.id, language)
    published = (
        (synthesis.headline, (synthesis.sections or {}).get("shared_facts")) if synthesis else None
    )
    reporting, commentary = released_sources(story)
    articles = [link.article for link in reporting]

    return StoryDetail(
        **story_summary(story, published, language, settings, tracked_newsrooms(db)).model_dump(),
        synthesis=synthesis_read(synthesis) if synthesis else None,
        # A card is shown only once its headline exists in the reader's
        # language (or the article is in that language). The alternative was a
        # French headline on a German page with the promise of a translation;
        # the owner's rule of 2026-08-28 is that what is not finished is not
        # shown. The story's counts above stay as they are: they state coverage,
        # and coverage is not smaller because a translation is late.
        sources=[
            story_source(group, language, settings)
            for group in group_sources(articles)
            if group.article.language == language
            or translated_title(group.article, language) is not None
        ],
        # Never merged into `sources`: the counts are computed from that list and
        # a commentary must not move either of them (docs/ARCHITECTURE.md 6). Strongest
        # subject match first, which is also the order the page renders.
        commentary=[
            story_commentary(link, language, settings)
            for link in sorted(commentary, key=lambda link: -(link.topic_similarity or 0.0))
        ],
        **related_fields(db, story.id, language),
        archive_date=day_of(story.first_published_at) if story.first_published_at else None,
    )


def related_fields(db: DbSession, story_id: uuid.UUID, language: Language) -> dict[str, Any]:
    """The earlier story this one follows and the later ones that follow it.

    Named by their public headline in the reader's language. A story without
    one there is left out rather than shown under another language's
    headline: what is not finished is not shown (rule 8), and a published
    story has all three, so this drops nothing in practice.
    """
    related = related_stories(db, story_id)
    ids = [s for s in (related.before, *related.after) if s is not None]
    if not ids:
        return {}
    headlines = published_headlines(db, ids, language)
    slugs = dict(db.execute(select(Story.id, Story.slug).where(Story.id.in_(ids))).all())
    dates = reported_at(db, ids)

    def named(story: uuid.UUID) -> RelatedStory | None:
        if story not in headlines or story not in slugs:
            return None
        return RelatedStory(
            slug=slugs[story], title=headlines[story][0], reported_at=dates.get(story)
        )

    follows = named(related.before) if related.before is not None else None
    followed_by = [r for s in related.after if (r := named(s)) is not None]
    return {"follows": follows, "followed_by": followed_by}
