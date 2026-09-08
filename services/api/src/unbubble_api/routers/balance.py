"""The self-audit page: what the front page shows, counted.

A product whose thesis is that coverage has measurable bias has no standing to
be unmeasured itself, and CLAUDE.md 8.2b already commits the front page to
printing its own balance counts "because that claim is worth more as a number a
reader can check than as a promise here". This is the whole argument.

The scope is always the current front page. Every graph names whether it counts
stories, linked articles, newsrooms or mastheads, because mixing those units
without saying so made the audit harder to understand than the selection it was
supposed to explain.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy.orm import selectinload

from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_api.routers.home import assemble
from unbubble_api.routers.stories import _published_stories
from unbubble_core.config import Settings
from unbubble_core.models import (
    Article,
    Newsroom,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
)
from unbubble_core.ratings import bucket_of, is_editorial, lean_rating_of
from unbubble_core.schemas import (
    AnalysisBreakdown,
    BalanceReport,
    BalanceScope,
    LeanBreakdown,
    OutletTally,
    RegionBreakdown,
)
from unbubble_core.sources import group_sources, is_confirmed_commentary

router = APIRouter(prefix="/balance", tags=["balance"])


def _scope(stories: list[Story], settings: Settings, tracked: dict[str, int]) -> BalanceScope:
    """Count one population of stories.

    Articles are counted per *article*, newsrooms per newsroom with syndication
    collapsed -- the same distinction the story page prints as "7 Artikel, 3
    Redaktionen", and the one that makes media concentration visible rather than
    reading it as plural coverage (CLAUDE.md 1.2).
    """
    articles_by_outlet: dict[str, int] = defaultdict(int)
    stories_by_outlet: dict[str, set[str]] = defaultdict(set)
    outlets_seen: dict[str, Outlet] = {}
    newsrooms: set[str] = set()

    # Plain counters, and the schemas built once at the end: `DisplaySchema` is
    # frozen on purpose, which is a good property for something that only ever
    # leaves the process.
    counts: dict[str, int] = defaultdict(int)
    articles_by_region: dict[str, int] = defaultdict(int)
    stories_by_region: dict[str, int] = defaultdict(int)
    only_region: dict[str, int] = defaultdict(int)
    total_articles = 0
    unique_perspective_stories = 0

    for story in stories:
        # Commentary counts, exactly as it now does on the story page and in the
        # front-page ranking. A dashboard whose whole purpose is to let a reader
        # check our balance claim cannot be reading a different set of articles
        # from the pages it is describing -- that is how the three-way
        # disagreement over "how many newsrooms covered this" happened, and the
        # fix then was the same as now: one rule, read by everyone.
        reporting = [m.article for m in story.story_articles]
        commentary = [
            link.article for link in story.commentary if is_confirmed_commentary(link.article)
        ]
        members = reporting + commentary
        sides: set[str | None] = set()
        story_regions: set[str] = set()

        if len(group_sources(reporting)) == 1 and not commentary:
            unique_perspective_stories += 1

        for article in members:
            outlet = article.outlet
            outlets_seen.setdefault(outlet.slug, outlet)
            articles_by_outlet[outlet.slug] += 1
            stories_by_outlet[outlet.slug].add(str(story.id))
            articles_by_region[article.language.value] += 1
            # Per article, not per outlet: the question is how much of what the
            # reader sees rests on our own call, and a high-volume outlet weighs
            # accordingly.
            if is_editorial(lean_rating_of(outlet)):
                counts["editorial_articles"] += 1
            else:
                counts["measured_articles"] += 1
            extraction = article.extraction or {}
            source = extraction.get("input") or {}
            if not extraction:
                counts["unanalysed_articles"] += 1
            elif source.get("scope") == "retrieved_text" and not source.get("truncated", False):
                counts["retrieved_text_articles"] += 1
            else:
                counts["limited_input_articles"] += 1
            if extraction.get("framing_status") == "ready":
                counts["framing_evidence_articles"] += 1
            elif extraction:
                counts["basic_framing_articles"] += 1
            story_regions.add(article.language.value)
            total_articles += 1

        # Newsrooms, syndication collapsed -- the same grouping every story page
        # counts with, so these totals cannot disagree with those.
        for group in group_sources(members):
            newsrooms.add(str(group.outlet.newsroom_id))
            sides.add(bucket_of(group.outlet, settings))

        for code in story_regions:
            stories_by_region[code] += 1
        if len(story_regions) == 1:
            only_region[next(iter(story_regions))] += 1

        left, right = "left" in sides, "right" in sides
        counts["with_left"] += left
        counts["with_right"] += right
        counts["with_centre"] += "centre" in sides
        counts["with_unrated"] += None in sides
        counts["left_not_right"] += left and not right
        counts["right_not_left"] += right and not left
        counts["both_sides"] += left and right
        counts["neither_side"] += not left and not right

    tallies = [
        OutletTally(
            slug=slug,
            name=outlet.name,
            lean=bucket_of(outlet, settings),
            language=outlet.language.value,
            articles=articles_by_outlet[slug],
            stories=len(stories_by_outlet[slug]),
        )
        for slug, outlet in outlets_seen.items()
    ]
    tallies.sort(key=lambda t: (-t.articles, t.slug))

    return BalanceScope(
        stories=len(stories),
        articles=total_articles,
        newsrooms=len(newsrooms),
        editorial_articles=counts.pop("editorial_articles", 0),
        measured_articles=counts.pop("measured_articles", 0),
        analysis=AnalysisBreakdown(
            retrieved_text_articles=counts.pop("retrieved_text_articles", 0),
            limited_input_articles=counts.pop("limited_input_articles", 0),
            unanalysed_articles=counts.pop("unanalysed_articles", 0),
            framing_evidence_articles=counts.pop("framing_evidence_articles", 0),
            basic_framing_articles=counts.pop("basic_framing_articles", 0),
        ),
        unique_perspective_stories=unique_perspective_stories,
        multiple_perspective_stories=len(stories) - unique_perspective_stories,
        lean=LeanBreakdown(stories=len(stories), **counts),
        regions=RegionBreakdown(
            articles=dict(sorted(articles_by_region.items())),
            stories=dict(sorted(stories_by_region.items())),
            only=dict(sorted(only_region.items())),
            newsrooms_tracked=dict(tracked),
        ),
        outlets=tallies,
    )


@router.get("", summary="How balanced the front page actually is")
def balance(
    db: DbSession,
    language: CurrentLanguage,
    settings: AppSettings,
    per_section: Annotated[int, Query(ge=1, le=12)] = 12,
) -> BalanceReport:
    published = list(
        db.scalars(
            _published_stories().options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
                .selectinload(Outlet.newsroom)
                .selectinload(Newsroom.owner),
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
                .selectinload(Outlet.ratings),
                selectinload(Story.commentary)
                .selectinload(StoryCommentary.article)
                .selectinload(Article.outlet)
                .selectinload(Outlet.newsroom)
                .selectinload(Newsroom.owner),
                selectinload(Story.commentary)
                .selectinload(StoryCommentary.article)
                .selectinload(Article.outlet)
                .selectinload(Outlet.ratings),
            )
        )
    )
    tracked = tracked_newsrooms(db)
    now = datetime.now(UTC)
    if not published:
        return BalanceReport(generated_at=now)

    # The page is whatever `assemble` built, read back rather than recomputed:
    # the dashboard's only claim is "this is what we show", which stops being
    # true the moment it ranks anything itself.
    built = assemble(db, language, settings, min(per_section, settings.frontpage_section_cap))
    shown: set[str] = set()
    classes: dict[str, int] = {}
    if built is not None:
        classes = built.counts
        if built.lead is not None:
            shown.add(str(built.lead.id))
        shown.update(str(row.id) for section in built.sections for row in section.stories)

    by_id = {str(story.id): story for story in published}
    # No guard: a story the page shows but the published set lacks is an invariant
    # violation, and the self-audit under-counting silently is worse than a 500.
    on_page = [by_id[key] for key in shown]

    return BalanceReport(
        page=_scope(on_page, settings, tracked),
        balance_classes=classes,
        generated_at=now,
    )
