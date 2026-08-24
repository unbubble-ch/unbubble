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
    SECTIONS,
    balance_class,
    balance_shortfall,
    distribute,
    fits,
    relevance,
    select,
    unplaced,
)
from unbubble_core.models import Article, Newsroom, Outlet, Story, StoryArticle
from unbubble_core.schemas import DisplaySchema, StorySummary

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/home", tags=["home"])

#: A section needs at least this many rated newsrooms before a claim about
#: political coverage is worth making at all.
MIN_RATED_FOR_LEAN_CLAIM = 2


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

    # Step one: which stories reach the page at all. Balanced across left-only,
    # right-only, mixed and unrated coverage, and within each class ranked by
    # relevance -- recency, the best quality score among its outlets, and how
    # broadly it was covered.
    #
    # The balancing is the point. The Weltwoche publishes on all seven weekdays
    # and the WOZ on one, so ranking purely by relevance fills the page with
    # right-only stories -- not because they matter more, but because there are
    # more of them. A product about media bias cannot let the highest-volume
    # outlet set its agenda by volume.
    pool = select(
        summaries,
        limit=len(SECTIONS) * cap + 1,  # +1 for the hero
        now=now,
        settings=settings,
    )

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
    matrix = {summary.id: fits(summary, now=now, settings=settings) for summary in rest}
    freshness = {summary.id: -relevance(summary, now=now, settings=settings) for summary in rest}
    placed = distribute(matrix, order=lambda story_id: freshness.get(story_id, 0.0))

    stranded = unplaced(matrix, placed)
    if stranded:
        # `latest` scores every story above zero, so this cannot happen unless a
        # scorer regressed. Logged rather than swallowed: a silent drop is how a
        # scoring gap stays invisible.
        log.warning("frontpage.unplaced", count=len(stranded))

    sections = [
        Section(
            key=key,
            stories=[by_id[row.story_id] for row in rows[:cap]],
            total=len(rows),
            layout="list" if key in _VERTICAL else "carousel",
            rated_newsrooms=(
                sum(
                    1
                    for summary in (by_id[row.story_id] for row in rows[:cap])
                    if summary.coverage.lean_spread is not None
                )
                if key in _RATED_SECTIONS
                else None
            ),
        )
        for key, rows in ((name, placed.get(name, [])) for name in SECTIONS)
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
    per_section: Annotated[int, Query(ge=1, le=12)] = 4,
) -> HomePage:
    built = assemble(db, language, settings, min(per_section, settings.frontpage_section_cap))
    if built is None:
        return HomePage()
    return HomePage(lead=built.lead, sections=built.sections, balance=built.counts)


#: Sections whose heading rests on a fög rating, so the UI can say how many
#: rated newsrooms the claim covers rather than implying completeness.
_RATED_SECTIONS: frozenset[str] = frozenset({"for_the_left", "for_the_right", "most_contested"})


def _section(key: str, stories: list[StorySummary]) -> Section:
    return Section(
        key=key,
        stories=stories,
        rated_newsrooms=sum(s.coverage.rated_newsrooms for s in stories) or None,
    )


def _regional(summaries: list[StorySummary], code: str) -> list[StorySummary]:
    """Stories a language region covered most heavily, that region first.

    Sorted by the share of covering newsrooms from that region, then by the
    absolute count, so a story carried by four Romandie newsrooms and one
    German one outranks one carried everywhere.
    """
    scored: list[tuple[float, int, StorySummary]] = []
    for summary in summaries:
        counts = summary.coverage.by_language
        here = counts.get(code, 0)
        if not here:
            continue
        total = sum(counts.values()) or 1
        scored.append((here / total, here, summary))
    scored.sort(key=lambda row: (-row[0], -row[1]))
    return [summary for _, _, summary in scored]


def _age_key(summary: StorySummary) -> float:
    published = summary.first_published_at
    return -published.timestamp() if published else 0.0


def _missing_side(summaries: list[StorySummary], side: str) -> list[StorySummary]:
    """Stories the given side of the spectrum did not cover.

    Requires at least two *rated* newsrooms on the other side before saying
    anything: "the left is not covering this" inferred from one measured outlet
    would be an unsourced claim, which is the one thing this product must not
    make (CLAUDE.md 1.3).
    """
    other = "right" if side == "left" else "left"
    selected: list[StorySummary] = []
    for summary in summaries:
        coverage = summary.coverage
        missing = getattr(coverage, side).newsrooms == 0
        opposite = getattr(coverage, other).newsrooms
        if not missing:
            continue
        if opposite + coverage.centre.newsrooms < MIN_RATED_FOR_LEAN_CLAIM:
            continue
        selected.append(summary)

    selected.sort(key=lambda s: (-(getattr(s.coverage, other).newsrooms), -s.newsroom_count))
    return selected


def _contested(summaries: list[StorySummary]) -> list[StorySummary]:
    """Widest measured gap between covering outlets.

    Not "most controversial": we measure the spread of the outlets' positions,
    not the tone of the coverage. A story carried by WOZ and Weltwoche scores
    high because those two sit at the poles of the study's scale.
    """
    rated = [s for s in summaries if s.coverage.lean_spread is not None]
    rated.sort(key=lambda s: -(s.coverage.lean_spread or 0.0))
    return rated


__all__ = ["HomePage", "Section", "router"]
