"""Story feed and story detail -- the centrepiece routes."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from perspekt_api.deps import CurrentLanguage, DbSession
from perspekt_core.enums import Language, StoryStatus, SynthesisStatus
from perspekt_core.models import Article, Story, StoryArticle, Synthesis
from perspekt_core.schemas import (
    ArticleTeaser,
    Page,
    StoryDetail,
    StorySummary,
    SynthesisRead,
)

router = APIRouter(prefix="/stories", tags=["stories"])


@router.get("", summary="Story feed")
def list_stories(
    db: DbSession,
    language: CurrentLanguage,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    #: Opt-in only. Leaving this unset returns the whole country on purpose.
    only_language: Annotated[Language | None, Query()] = None,
    tag: Annotated[str | None, Query(max_length=60)] = None,
) -> Page[StorySummary]:
    del language, only_language, tag  # wired up in Phase 4
    stmt = (
        select(Story)
        .where(Story.status == StoryStatus.PUBLISHED)
        .order_by(Story.first_published_at.desc())
        .limit(limit)
        .offset(offset)
    )
    stories = list(db.scalars(stmt))
    return Page[StorySummary](
        items=[_summary(story) for story in stories],
        total=len(stories),
        limit=limit,
        offset=offset,
    )


@router.get("/{slug}", summary="Story detail")
def get_story(slug: str, db: DbSession, language: CurrentLanguage) -> StoryDetail:
    story = db.scalar(
        select(Story)
        .where(Story.slug == slug, Story.status == StoryStatus.PUBLISHED)
        .options(selectinload(Story.story_articles).selectinload(StoryArticle.article))
    )
    if story is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Story not found")

    synthesis = db.scalar(
        select(Synthesis)
        .where(
            Synthesis.story_id == story.id,
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
        )
        .order_by(Synthesis.version.desc())
        .limit(1)
    )

    return StoryDetail(
        **_summary(story).model_dump(),
        # None here is a supported state, not an error: the page renders from
        # extracts and shows "Zusammenfassung folgt" (CLAUDE.md 7.3).
        synthesis=SynthesisRead.model_validate(synthesis) if synthesis else None,
        articles=[_teaser(membership.article, language) for membership in story.story_articles],
    )


def _summary(story: Story) -> StorySummary:
    return StorySummary(
        id=story.id,
        slug=story.slug,
        status=story.status,
        title=story.slug.replace("-", " "),  # replaced by the synthesis title in Phase 4
        article_count=story.article_count,
        newsroom_count=story.newsroom_count,
        language_coverage=list(story.language_coverage),
        topic_tags=list(story.topic_tags),
        first_published_at=story.first_published_at,
        outlets=[],
    )


def _teaser(article: Article, language: Language) -> ArticleTeaser:
    """Original headline, untranslated, with a gist in the reader's language."""
    gists = article.gists or {}
    return ArticleTeaser(
        id=article.id,
        url=article.url,
        title=article.title,
        teaser=article.teaser,
        language=article.language,
        published_at=article.published_at,
        is_opinion=article.is_opinion,
        paywalled=article.paywalled,
        outlet=article.outlet,
        gist=gists.get(language.value),
    )
