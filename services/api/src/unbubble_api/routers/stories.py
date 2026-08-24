"""Story feed and story detail -- the centrepiece routes."""

import uuid
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_api.coverage import describe, outlet_read, tracked_newsrooms
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_core.config import Settings
from unbubble_core.enums import Language, StoryStatus, SynthesisStatus
from unbubble_core.headlines import is_usable as is_usable_headline
from unbubble_core.models import (
    Article,
    Newsroom,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
    Synthesis,
)
from unbubble_core.ratings import band_of
from unbubble_core.schemas import (
    ArticleTeaser,
    NewsroomRead,
    Page,
    Perspective,
    StoryCommentaryRead,
    StoryDetail,
    StorySource,
    StorySummary,
    SynthesisRead,
)
from unbubble_core.sources import SourceGroup, group_sources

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
) -> Page[StorySummary]:
    """Published stories, newest first.

    ``only_language`` is opt-in and filters by *coverage*, not by the reader's
    interface language. Leaving it unset returns the whole country, which is
    the product thesis rather than an oversight (CLAUDE.md 8.1).
    """
    stmt = _published_stories()
    if only_language is not None:
        stmt = stmt.where(Story.language_coverage.contains([only_language.value]))
    if tag:
        stmt = stmt.where(Story.topic_tags.contains([tag]))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    stories = list(
        db.scalars(
            stmt.options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
                .selectinload(Outlet.newsroom)
                .selectinload(Newsroom.owner),
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
                .selectinload(Outlet.ratings),
            )
            .order_by(Story.first_published_at.desc().nullslast())
            .limit(limit)
            .offset(offset)
        )
    )
    headlines = _headlines(db, [story.id for story in stories], language)
    tracked = tracked_newsrooms(db)
    return Page[StorySummary](
        items=[
            _summary(story, headlines.get(story.id), language, settings, tracked)
            for story in stories
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{slug}", summary="Story detail")
def get_story(
    slug: str, db: DbSession, language: CurrentLanguage, settings: AppSettings
) -> StoryDetail:
    story = db.scalar(
        _published_stories()
        .where(Story.slug == slug)
        .options(
            selectinload(Story.commentary)
            .selectinload(StoryCommentary.article)
            .selectinload(Article.outlet)
            .selectinload(Outlet.newsroom)
            .selectinload(Newsroom.owner),
            selectinload(Story.commentary)
            .selectinload(StoryCommentary.article)
            .selectinload(Article.outlet)
            .selectinload(Outlet.ratings),
            selectinload(Story.story_articles)
            .selectinload(StoryArticle.article)
            .selectinload(Article.outlet)
            .selectinload(Outlet.newsroom)
            .selectinload(Newsroom.owner),
            selectinload(Story.story_articles)
            .selectinload(StoryArticle.article)
            .selectinload(Article.outlet)
            .selectinload(Outlet.ratings),
        )
    )
    if story is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Story not found")

    synthesis = _latest_published_synthesis(db, story.id, language)
    published = (
        (synthesis.headline, _trim((synthesis.sections or {}).get("shared_facts")))
        if synthesis
        else None
    )
    articles = [membership.article for membership in story.story_articles]

    return StoryDetail(
        **_summary(story, published, language, settings, tracked_newsrooms(db)).model_dump(),
        synthesis=_synthesis(synthesis) if synthesis else None,
        sources=[_source(group, language, settings) for group in group_sources(articles)],
        # Never merged into `sources`: the counts are computed from that list and
        # a commentary must not move either of them (CLAUDE.md 6). Strongest
        # subject match first, which is also the order the page renders.
        commentary=[
            _commentary(link, language, settings)
            for link in sorted(
                story.commentary,
                key=lambda link: -(link.topic_similarity or 0.0),
            )
        ],
    )


def _published_stories() -> Select[tuple[Story]]:
    return select(Story).where(Story.status == StoryStatus.PUBLISHED)


def _latest_published_synthesis(
    db: Session, story_id: uuid.UUID, language: Language
) -> Synthesis | None:
    """The newest approved synthesis in this language, or None.

    None is a supported state, not an error: the story page renders from
    extracts and says "Zusammenfassung folgt". A story page never depends on
    the hardest model call having succeeded (CLAUDE.md 7.3).
    """
    return db.scalar(
        select(Synthesis)
        .where(
            Synthesis.story_id == story_id,
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
        )
        .order_by(Synthesis.version.desc())
        .limit(1)
    )


#: Feed abstracts are trimmed to about this, at a sentence boundary.
SUMMARY_CHARS = 190


def _headlines(
    db: Session, story_ids: list[uuid.UUID], language: Language
) -> dict[uuid.UUID, tuple[str, str | None]]:
    """Neutral headline and abstract per story, in the reader's language."""
    if not story_ids:
        return {}
    rows = db.execute(
        select(Synthesis.story_id, Synthesis.headline, Synthesis.sections, Synthesis.version)
        .where(
            Synthesis.story_id.in_(story_ids),
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
        )
        .order_by(Synthesis.story_id, Synthesis.version.desc())
    ).all()
    best: dict[uuid.UUID, tuple[str, str | None]] = {}
    for story_id, headline, sections, _version in rows:
        best.setdefault(story_id, (headline, _trim((sections or {}).get("shared_facts"))))
    return best


def _trim(text: str | None) -> str | None:
    """Cut to a sentence boundary rather than mid-word.

    A summary ending "the federal govern…" reads as broken; one ending at a
    full stop reads as deliberate.
    """
    if not text:
        return None
    cleaned = " ".join(text.split())
    if len(cleaned) <= SUMMARY_CHARS:
        return cleaned
    window = cleaned[: SUMMARY_CHARS + 60]
    cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if cut >= 80:
        return window[: cut + 1]
    space = cleaned.rfind(" ", 0, SUMMARY_CHARS)
    return cleaned[: space if space > 0 else SUMMARY_CHARS].rstrip(" ,;:") + "…"


def _fallback_title(story: Story, language: Language) -> str:
    """A real headline when no synthesis exists in the reader's language yet.

    Not the slug: de-slugifying produced feed entries reading "britische
    medienberichte prinz harry und meghan ziehen zurueck", which is worse than
    borrowing a real headline. Prefers one already in the reader's language, so
    the fallback usually reads naturally.
    """
    articles = [membership.article for membership in story.story_articles]
    if not articles:
        return story.slug.replace("-", " ")
    same_language = [a for a in articles if a.language == language]
    return (same_language or articles)[0].title


def _summary(
    story: Story,
    published: tuple[str, str | None] | None,
    language: Language,
    settings: Settings,
    tracked: Mapping[str, int],
) -> StorySummary:
    headline, abstract = published if published else (None, None)
    outlets: dict[str, Outlet] = {}
    for membership in story.story_articles:
        outlets.setdefault(membership.article.outlet.slug, membership.article.outlet)
    articles = [membership.article for membership in story.story_articles]
    return StorySummary(
        id=story.id,
        slug=story.slug,
        status=story.status,
        title=headline or _fallback_title(story, language),
        summary=abstract,
        article_count=story.article_count,
        newsroom_count=story.newsroom_count,
        # One newsroom and one article, which the gate only ever promotes on
        # purpose: `group()` never emits a single-member cluster, so this shape
        # exists because `clustering.singletons` chose it.
        unique_perspective=(alone := story.newsroom_count == 1 and story.article_count == 1),
        language_coverage=list(story.language_coverage),
        topic_tags=list(story.topic_tags),
        first_published_at=story.first_published_at,
        outlets=[outlet_read(outlet, settings) for outlet in outlets.values()],
        coverage=describe(articles, settings, tracked, unique_perspective=alone),
        preview_image_url=_preview(articles, settings),
    )


def _preview(articles: list[Article], settings: Settings) -> str | None:
    """The first available publisher-nominated image among the members."""
    if not settings.display_preview_images:
        return None
    for article in articles:
        if article.preview_image_url:
            return article.preview_image_url
    return None


def _synthesis(synthesis: Synthesis) -> SynthesisRead:
    sections = synthesis.sections or {}
    return SynthesisRead(
        language=synthesis.language,
        version=synthesis.version,
        headline=synthesis.headline,
        insight=str(sections.get("insight", "")),
        shared_facts=str(sections.get("shared_facts", "")),
        perspectives=[
            Perspective.model_validate(item) for item in sections.get("perspectives", [])
        ],
        blind_spots=str(sections.get("blind_spots", "")),
        claims=synthesis.claims,
        model=synthesis.model,
        created_at=synthesis.created_at,
    )


def _source(group: SourceGroup, language: Language, settings: Settings) -> StorySource:
    """One row of the source list, from the same grouping the counts use."""
    return StorySource(
        newsroom=NewsroomRead.model_validate(group.outlet.newsroom),
        outlet=outlet_read(group.outlet, settings),
        lean=band_of(group.outlet, settings),
        lean_left_max=settings.lean_left_max,
        lean_moderate_left_max=settings.lean_moderate_left_max,
        lean_moderate_right_min=settings.lean_moderate_right_min,
        lean_right_min=settings.lean_right_min,
        article=_teaser(group.article, language, settings, reruns=group.republished),
        more_from_newsroom=[
            _teaser(a, language, settings, reruns=group.republished) for a in group.more
        ],
        syndicated_copies=[_teaser(a, language, settings) for a in group.syndicated],
    )


def _commentary(
    link: StoryCommentary, language: Language, settings: Settings
) -> StoryCommentaryRead:
    """One commentary row. Deliberately shaped like `_source` minus the counts.

    No `more_from_newsroom`, no syndication fields and no republication: those
    exist to make a newsroom's *coverage* legible as one voice, and a commentary
    is not coverage. What it needs is the same identity and lean information, so
    the page can render it in the article list under its own marker.
    """
    return StoryCommentaryRead(
        newsroom=NewsroomRead.model_validate(link.article.outlet.newsroom),
        outlet=outlet_read(link.article.outlet, settings),
        lean=band_of(link.article.outlet, settings),
        article=_teaser(link.article, language, settings),
        topic_similarity=link.topic_similarity,
    )


def _translated_title(article: Article, language: Language) -> str | None:
    """The headline in the reader's language, or None to fall back.

    None for an article already in that language: sending the same string twice
    would have the page render the headline over itself. None also while Stage 1
    has not run yet, which is why the field is optional rather than the page
    waiting on an extraction to show a headline at all.

    The usability test is shared with the pipeline (`unbubble_core.headlines`).
    Filtering on read as well as on write is deliberate: rows written before a
    rule existed keep whatever the model said, and serving a French string as
    the German headline is worse than serving none.
    """
    if article.language == language:
        return None
    stored = (article.title_translations or {}).get(language.value)
    if stored is None or not is_usable_headline(stored, original=article.title, target=language):
        return None
    return stored.strip()


def _teaser(
    article: Article,
    language: Language,
    settings: Settings,
    reruns: dict[uuid.UUID, list[Article]] | None = None,
) -> ArticleTeaser:
    """The article as shown: original headline, plus the reader's language."""
    gists = article.gists or {}
    return ArticleTeaser(
        id=article.id,
        # canonical_url is where a redirector actually landed, so it is the
        # address a reader should be sent to.
        url=article.canonical_url or article.url,
        title=article.title,
        title_translated=_translated_title(article, language),
        teaser=article.teaser,
        language=article.language,
        published_at=article.published_at,
        is_opinion=article.is_opinion,
        paywalled=article.paywalled,
        outlet=outlet_read(article.outlet, settings),
        republished_as=[
            _teaser(other, language, settings) for other in (reruns or {}).get(article.id, [])
        ],
        gist=gists.get(language.value),
        preview_image_url=(article.preview_image_url if settings.display_preview_images else None),
        syndication_group=(
            str(article.syndication_group_id) if article.syndication_group_id else None
        ),
        is_syndication_primary=article.is_syndication_primary,
    )
