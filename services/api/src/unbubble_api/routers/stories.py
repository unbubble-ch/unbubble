"""Story feed and story detail -- the centrepiece routes."""

import json
import uuid
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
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
    SynthesisReview,
)
from unbubble_core.ratings import bucket_of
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
from unbubble_core.sources import SourceGroup, group_sources, is_confirmed_commentary

router = APIRouter(prefix="/stories", tags=["stories"])


class AlphaFeedback(BaseModel):
    language: Language
    version: int = Field(ge=1)
    note: str = Field(min_length=3, max_length=2000)


@router.post("/{slug}/feedback", status_code=201)
def flag_story(
    slug: str,
    body: AlphaFeedback,
    db: DbSession,
    settings: AppSettings,
    x_alpha_feedback: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Private tester feedback, pinned to the version actually read.

    Caddy authenticates the entire origin. The custom header rejects cross-site
    form submissions using a browser's ambient Basic credentials. CORS does not
    permit cross-origin POSTs. This route cannot publish or unpublish anything.
    """
    if settings.release_policy != "private_alpha":
        raise HTTPException(404, "Not found")
    if x_alpha_feedback != "1":
        raise HTTPException(403, "Feedback header required")
    if not body.note.strip():
        raise HTTPException(422, "Please describe the issue")
    synthesis = db.scalar(
        select(Synthesis)
        .join(Story)
        .where(
            Story.slug == slug,
            Story.status == StoryStatus.PUBLISHED,
            Synthesis.language == body.language,
            Synthesis.version == body.version,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.source_revision == Story.source_revision,
        )
    )
    if synthesis is None:
        raise HTTPException(404, "Published version not found")
    db.add(
        SynthesisReview(
            synthesis_id=synthesis.id,
            reviewer="alpha:feedback",
            verdict="raise",
            notes=json.dumps(
                {
                    "note": body.note.strip(),
                    "language": body.language.value,
                    "version": body.version,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()
    return {"status": "recorded"}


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
        # A card is shown only once its headline exists in the reader's
        # language (or the article is in that language). The alternative was a
        # French headline on a German page with the promise of a translation;
        # the owner's rule of 2026-08-28 is that what is not finished is not
        # shown. The story's counts above stay as they are: they state coverage,
        # and coverage is not smaller because a translation is late.
        sources=[
            _source(group, language, settings)
            for group in group_sources(articles)
            if group.article.language == language
            or _translated_title(group.article, language) is not None
        ],
        # Never merged into `sources`: the counts are computed from that list and
        # a commentary must not move either of them (CLAUDE.md 6). Strongest
        # subject match first, which is also the order the page renders.
        commentary=[
            _commentary(link, language, settings)
            for link in sorted(
                (link for link in story.commentary if is_confirmed_commentary(link.article)),
                key=lambda link: -(link.topic_similarity or 0.0),
            )
        ],
    )


def _published_stories() -> Select[tuple[Story]]:
    """Stories a reader may see: past the gate *and* carrying an approved synthesis.

    Owner's decision, 2026-08-28: a story page without its synthesis offers
    nothing an aggregator does not, so it is not shown at all rather than shown
    with "Zusammenfassung folgt". Approval publishes all three languages at
    once, so one published synthesis means the page works in every locale. The
    same predicate serves the feed, the front page, the balance report and the
    detail route, because a story that is absent from the list must also be
    absent from its URL.
    """
    # Complete means: a published synthesis in every language, each with its
    # insight in place. The insight is the paragraph that is unbubble's own;
    # validation clears it when it fails its quality bar, and a story page
    # without it is an abstract over a list of links. Owner's rule of
    # 2026-08-28: what is not finished is not shown.
    complete = (
        select(func.count(func.distinct(Synthesis.language)))
        .where(
            Synthesis.story_id == Story.id,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.source_revision == Story.source_revision,
            func.coalesce(Synthesis.sections["insight"].astext, "") != "",
        )
        .scalar_subquery()
    )
    return select(Story).where(
        Story.status == StoryStatus.PUBLISHED,
        complete >= len(Language),
    )


def _latest_published_synthesis(
    db: Session, story_id: uuid.UUID, language: Language
) -> Synthesis | None:
    """The newest approved synthesis for the story's current source set."""
    return db.scalar(
        select(Synthesis)
        .join(Story, Story.id == Synthesis.story_id)
        .where(
            Synthesis.story_id == story_id,
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.source_revision == Story.source_revision,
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
        .join(Story, Story.id == Synthesis.story_id)
        .where(
            Synthesis.story_id.in_(story_ids),
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.source_revision == Story.source_revision,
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
        # The gate cannot promote a story with no members; this is a broken row,
        # and a de-slugified title would dress it up as content.
        raise RuntimeError(f"published story {story.slug} has no member articles")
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
    # Commentary is a perspective, so it belongs in the coverage picture.
    #
    # It used to be excluded here, and the page contradicted itself in front of
    # the reader: the Neutralitätsinitiative story rendered Watson and SRF cards
    # under "Mitte" and a Corriere del Ticino card in Italian, while the panel
    # beside them read "Rechts: nzz, weltwoche · R 100%" and the region list
    # said `0/2 Svizzera italiana`. Both halves were computed correctly from
    # different sets, which is the failure mode `unbubble_core.sources` was
    # written to end -- one rule, read by everyone.
    #
    # An argument about a story reveals a newsroom's position at least as well
    # as another report of the event does, and the outlets that write mostly
    # commentary are the measured poles -- exactly the voices a lean bucket that
    # ignored them would systematically miss.
    #
    # `article_count` and `newsroom_count` above are deliberately untouched.
    # They answer "how many newsrooms reported this event", which is the
    # syndication-transparency figure and the gate's own arithmetic (CLAUDE.md
    # 6); a commentary genuinely did not report the event.
    covering = [membership.article for membership in story.story_articles]
    covering += [link.article for link in story.commentary if is_confirmed_commentary(link.article)]
    outlets: dict[str, Outlet] = {}
    for article in covering:
        outlets.setdefault(article.outlet.slug, article.outlet)
    articles = covering
    return StorySummary(
        id=story.id,
        slug=story.slug,
        status=story.status,
        title=headline or _fallback_title(story, language),
        summary=abstract,
        # Derived at read time from the members, not the denormalised columns:
        # a stale 0 beside a populated source list is the contradiction
        # `unbubble_core.sources` exists to end. Members only, on purpose -- this
        # is the gate's "X Artikel, Y Redaktionen", and a commentary did not report.
        article_count=len(story.story_articles),
        newsroom_count=len(group_sources([m.article for m in story.story_articles])),
        # One newsroom and one article, which the gate only ever promotes on
        # purpose: `group()` never emits a single-member cluster, so this shape
        # exists because `clustering.singletons` chose it.
        #
        # Counted over `covering`, so a commentary breaks it. The badge claims
        # nobody else went near the subject, and once commentary renders as
        # coverage that claim is checkable by eye: a story with one Republik
        # article and one NZZ commentary was still labelled "Einzigartige
        # Perspektive" with the NZZ card sitting directly beneath it. The gate's
        # own arithmetic is untouched -- `newsroom_count` and `article_count`
        # above still count members, because they answer how many newsrooms
        # *reported the event*. This answers a different question: whether the
        # reader is looking at a lone voice.
        unique_perspective=(
            alone := len({a.outlet.newsroom_id for a in covering}) == 1 and len(covering) == 1
        ),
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
    sections = synthesis.sections
    # A *published* synthesis passed validation and review; a missing section is
    # schema drift or a partial write, not a display case. Rendering it as an
    # empty paragraph would be indistinguishable from a legitimately short one.
    required = ("insight", "shared_facts", "perspectives", "blind_spots")
    if not sections or any(key not in sections for key in required):
        raise RuntimeError(
            f"published synthesis {synthesis.id} is missing sections: {sorted(sections or {})}"
        )
    return SynthesisRead(
        language=synthesis.language,
        version=synthesis.version,
        headline=synthesis.headline,
        insight=str(sections["insight"]),
        shared_facts=str(sections["shared_facts"]),
        perspectives=[Perspective.model_validate(item) for item in sections["perspectives"]],
        blind_spots=str(sections["blind_spots"]),
        claims=synthesis.claims,
        model=synthesis.model,
        created_at=synthesis.created_at,
    )


def _source(group: SourceGroup, language: Language, settings: Settings) -> StorySource:
    """One row of the source list, from the same grouping the counts use."""
    return StorySource(
        newsroom=NewsroomRead.model_validate(group.outlet.newsroom),
        outlet=outlet_read(group.outlet, settings),
        lean=bucket_of(group.outlet, settings),
        lean_left_max=settings.lean_left_max,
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
        lean=bucket_of(link.article.outlet, settings),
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
