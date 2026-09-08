"""The front page, assembled server-side.

One request rather than eight, and the ranking logic lives in Python where it
can be read and tested instead of being scattered across components.

The sections deliberately are not "editor's picks". Each one is a factual
question about coverage that the data can answer:

* what did the most newsrooms cover
* what is the left not covering, and what is the right not covering
* where do the covering outlets disagree most about framing
* what does each language region care about
* what did the public broadcaster carry that private publishers did not

That last group is worth noting: language region and public-versus-private are
complete for every outlet, while left-right is not -- fög measured no
Italian-language title. So the region and ownership sections are always sound,
and the political ones say how many newsrooms they rest on.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Query
from sqlalchemy.orm import Session, selectinload

from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_api.routers.stories import _headlines, _published_stories, _summary
from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.frontpage import (
    BALANCE_CLASSES,
    FRONTPAGE_STORY_CAP,
    SECTION_CAPS,
    SECTION_FLOORS,
    active_sections,
    balance_class,
    balance_shortfall,
    distribute,
    enforce_floors,
    fill_capacities,
    fits,
    fresh_pool,
    relevance,
    select,
    unplaced,
)
from unbubble_core.models import (
    Article,
    Newsroom,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
)
from unbubble_core.schemas import DisplaySchema, StorySummary

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/home", tags=["home"])


class Section(DisplaySchema):
    """A titled list of stories, plus why these stories are in it."""

    key: str
    stories: list[StorySummary] = []
    #: Populated only for sections that depend on fög ratings, so the UI can say
    #: what the claim rests on instead of implying completeness.
    rated_newsrooms: int | None = None
    #: How many stories were placed here before the display cap. The UI shows
    #: it beside "alle anzeigen", so a capped row says so rather than looking
    #: like the whole answer.
    total: int = 0
    #: How the row is rendered. Horizontal rows scroll with arrows; the vertical
    #: one paginates. A layout hint rather than a component name, because the
    #: decision is editorial -- a blind-spot row is meant to be scanned, the
    #: newest list to be read down.
    layout: Literal["carousel", "list"] = "carousel"


class HomePage(DisplaySchema):
    """The front page as a uniform list, not a fixed set of named slots.

    It used to be one field per section, each a different shape -- `Section` here,
    a bare list there, a dict of lists for the regions. That forced the frontend
    to know every section by name and hard-code its own copy of the ordering, and
    it made "add a section" a change in three files. A list the page loops over
    also means every row gets the same carousel, cap and "show all" behaviour for
    free.
    """

    #: The single most relevant story, rendered as the hero and excluded from
    #: every section below so it is never shown twice.
    lead: StorySummary | None = None
    sections: list[Section] = []
    #: How many of each balance class the page is showing. Surfaced rather than
    #: kept internal: the whole reason `select` round-robins is that publication
    #: volume must not become editorial weighting, and a number the reader can
    #: see is a stronger claim than a promise in a methodology page.
    balance: dict[str, int] = {}


#: Which rows read vertically. Everything else is a horizontal carousel.
_VERTICAL: frozenset[str] = frozenset({"for_the_left", "for_the_right", "latest"})


@dataclass(slots=True)
class Assembled:
    """One built front page, kept whole so nothing has to rebuild it.

    The balance dashboard counts what the page *shows*, which is only true if it
    reads the same object the page was rendered from. Recomputing the selection
    beside it would be a second implementation of the ranking, and a second
    implementation is how the newsroom count came to disagree with itself in
    three places (CLAUDE.md 9, Phase 4).
    """

    summaries: list[StorySummary]
    pool: list[StorySummary]
    lead: StorySummary | None
    sections: list[Section]
    counts: dict[str, int]


def assemble(
    db: Session,
    language: Language,
    settings: Settings,
    cap: int,
) -> Assembled | None:
    """Select, rank and place every published story. None when there are none."""
    stories = list(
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
                # `_summary` reads commentary into the coverage buckets, so the
                # front page must load it or every story costs a lazy round trip
                # -- and the ranking below reads those buckets for every story
                # on the page.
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
    if not stories:
        return None

    headlines = _headlines(db, [story.id for story in stories], language)
    tracked = tracked_newsrooms(db)
    summaries = [
        _summary(story, headlines.get(story.id), language, settings, tracked) for story in stories
    ]

    now = datetime.now(UTC)

    # Today's sections: the fixed skeleton plus one facet, rotating daily
    # (frontpage.FACETS). The page budget follows from what actually renders,
    # so a facet with big caps does not inflate the pool on days it is absent.
    active = active_sections(now.date())
    budget = min(
        FRONTPAGE_STORY_CAP,
        sum(min(cap, SECTION_CAPS.get(name, cap)) for name in active) + 1,  # +1 hero
    )

    # Step zero: only stories young enough to compete. A hard window (72h,
    # 7 days for blind-spot and single-voice stories) with a floor: a quiet day
    # falls back to the newest stories rather than an empty page.
    candidates = fresh_pool(summaries, now=now, settings=settings)

    # Step one: which stories reach the page at all. Balanced across left-only,
    # right-only, mixed and unrated coverage, and within each class ranked by
    # relevance -- recency, the best quality score among its outlets, and how
    # broadly it was covered -- plus a small day-seeded jitter so comparable
    # candidates rotate between days.
    #
    # The balancing is the point. The Weltwoche publishes on all seven weekdays
    # and the WOZ on one, so ranking purely by relevance fills the page with
    # right-only stories -- not because they matter more, but because there are
    # more of them. A product about media bias cannot let the highest-volume
    # outlet set its agenda by volume.
    pool = select(
        candidates,
        limit=budget,
        now=now,
        settings=settings,
    )

    # The blind spots are the page's centrepiece (owner, 2026-09-02): each
    # side is guaranteed SECTION_FLOORS stories whenever that many qualify
    # anywhere in the published corpus. The balanced selection has no notion
    # of section fit, so a day whose round-robin happens to skip the
    # qualifying stories would leave the pair thin however rich the corpus --
    # here the missing qualifiers join the pool, most relevant first, and
    # `enforce_floors` below makes sure distribution actually seats them.
    #
    # The search widens in two rings: the fresh candidates first, then the
    # whole corpus regardless of age. A blind spot does not stop being one
    # after a week -- the sections feed on weekly cadences (the WOZ publishes
    # on Thursdays), and an older one-sided story is a truer example of the
    # heading than an empty column (same reasoning as the scarce window and
    # `singleton_window_days`).
    candidate_fits = {c.id: fits(c, now=now, settings=settings) for c in candidates}
    pooled = {summary.id for summary in pool}

    def section_fit(summary: StorySummary, section: str) -> float:
        if summary.id not in candidate_fits:
            candidate_fits[summary.id] = fits(summary, now=now, settings=settings)
        return candidate_fits[summary.id].get(section, 0.0)

    for section, floor in SECTION_FLOORS.items():
        have = sum(1 for summary in pool if section_fit(summary, section) > 0.0)
        for ring in (candidates, summaries):
            if have >= floor:
                break
            missing = sorted(
                (s for s in ring if s.id not in pooled and section_fit(s, section) > 0.0),
                key=lambda s: (-relevance(s, now=now, settings=settings), str(s.id)),
            )
            for extra in missing[: floor - have]:
                pool.append(extra)
                pooled.add(extra.id)
                have += 1

    # The hero is the most relevant story in the balanced pool, and it is removed
    # before placement so it cannot also appear inside a row.
    ranked = sorted(pool, key=lambda s: (-relevance(s, now=now, settings=settings), str(s.id)))
    # Strong *and* recent. Relevance alone can lead the page with a four-day-old
    # story -- prestige and breadth outlive recency by design, so the decay term
    # loses to them eventually -- and a front page headed by last week reads as
    # abandoned however good the story is. Falling back to the best of any age
    # rather than leaving the hero empty: a quiet news day is not an error.
    fresh = [
        summary
        for summary in ranked
        if summary.first_published_at
        and (now - summary.first_published_at)
        <= timedelta(hours=settings.frontpage_lead_max_age_hours)
    ]
    preferred = fresh or ranked
    lead = preferred[0] if preferred else None
    rest = [summary for summary in ranked if lead is None or summary.id != lead.id]

    # Step two: where each story goes. Fit scores per section, then an even
    # distribution that keeps stories in sections they score well for.
    by_id = {summary.id: summary for summary in rest}
    matrix = {summary.id: candidate_fits[summary.id] for summary in rest}
    freshness = {summary.id: -relevance(summary, now=now, settings=settings) for summary in rest}
    placed = distribute(
        matrix, sections=active, order=lambda story_id: freshness.get(story_id, 0.0)
    )
    # Distribution seats a blind-spot story wherever it fits best, which is
    # often a generic row; the floor pass moves the cheapest qualifying
    # stories back until each blind-spot side holds its minimum (or nothing
    # more qualifies -- zero fit stays a hard exclusion).
    placed = enforce_floors(
        placed, matrix, SECTION_FLOORS, order=lambda story_id: freshness.get(story_id, 0.0)
    )

    capacities = {key: min(cap, SECTION_CAPS.get(key, cap)) for key in active}
    placed = fill_capacities(
        placed,
        matrix,
        capacities,
        order=lambda story_id: freshness.get(story_id, 0.0),
    )

    stranded = unplaced(matrix, placed)
    if stranded:
        # `latest` scores every story above zero, so this cannot happen unless a
        # scorer regressed. Logged rather than swallowed: a silent drop is how a
        # scoring gap stays invisible.
        log.warning("frontpage.unplaced", count=len(stranded))

    def section_cap(key: str) -> int:
        return capacities[key]

    sections = [
        Section(
            key=key,
            stories=[by_id[row.story_id] for row in rows[: section_cap(key)]],
            total=len(rows),
            layout="list" if key in _VERTICAL else "carousel",
            rated_newsrooms=(
                sum(
                    1
                    for summary in (by_id[row.story_id] for row in rows[: section_cap(key)])
                    if summary.coverage.lean_spread is not None
                )
                if key in _RATED_SECTIONS
                else None
            ),
        )
        for key, rows in ((name, placed.get(name, [])) for name in active)
    ]

    counts: dict[str, int] = dict.fromkeys(BALANCE_CLASSES, 0)
    for summary in pool:
        counts[balance_class(summary)] += 1

    # What was available before the symmetric cap, so an operator can tell "we
    # showed two left-only stories" from "two was all there was". Only the second
    # says whether to source another left-of-cut title.
    available = balance_shortfall(summaries)
    withheld = {
        name: available[name] - counts[name]
        for name in ("left_only", "right_only")
        if available[name] > counts[name]
    }
    if withheld:
        log.info("frontpage.balance_withheld", available=available, shown=counts, withheld=withheld)

    return Assembled(summaries=summaries, pool=pool, lead=lead, sections=sections, counts=counts)


@router.get("", summary="Front page")
def home(
    db: DbSession,
    language: CurrentLanguage,
    settings: AppSettings,
    # 12, the same default `/balance` uses: the dashboard must count the page
    # readers actually get, and the frontend requests 12.
    per_section: Annotated[int, Query(ge=1, le=12)] = 12,
) -> HomePage:
    built = assemble(db, language, settings, min(per_section, settings.frontpage_section_cap))
    if built is None:
        return HomePage()
    return HomePage(lead=built.lead, sections=built.sections, balance=built.counts)


#: Sections whose heading rests on a fög rating, so the UI can say how many
#: rated newsrooms the claim covers rather than implying completeness.
_RATED_SECTIONS: frozenset[str] = frozenset({"for_the_left", "for_the_right", "most_contested"})
