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

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import structlog
from fastapi import APIRouter, Query
from sqlalchemy.orm import Session

from unbubble_api.corpus import published_corpus
from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_api.mappers import card_outlets, story_card
from unbubble_api.queries import subjects_of
from unbubble_api.schemas import HomePage, Section, Subject, SubjectEntry
from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.follow_ups import reported_at
from unbubble_core.frontpage import (
    BALANCE_CLASSES,
    FRONTPAGE_STORY_CAP,
    LIFTED_SECTIONS,
    SECTION_CAPS,
    SECTION_FLOORS,
    SubjectBlock,
    active_sections,
    balance_class,
    balance_shortfall,
    commentary_lift,
    distribute,
    enforce_floors,
    fill_capacities,
    fits,
    floor_shortfall,
    fresh_pool,
    lift,
    relevance,
    select,
    spec_of,
    subject_blocks,
    unplaced,
    within_reach,
)
from unbubble_core.schemas import StorySummary

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/frontpage", tags=["frontpage"])

#: How often the pool is arranged again after stories joined it for a floor.
#: One round settles it unless a joining story is itself taken by a subject's
#: row, which the next round then makes up for; each round costs one small
#: query, and a subject can only take so many.
FLOOR_ROUNDS = 4


@dataclass(slots=True)
class Assembled:
    """One built front page, kept whole so nothing has to rebuild it.

    The balance dashboard counts what the page *shows*, which is only true if it
    reads the same object the page was rendered from. Recomputing the selection
    beside it would be a second implementation of the ranking, and a second
    implementation is how the newsroom count came to disagree with itself in
    three places (docs/project-status.md 9, Phase 4).
    """

    pool: list[StorySummary]
    lead: StorySummary | None
    subjects: list[Subject]
    sections: list[Section]
    counts: dict[str, int]
    #: Every story the page renders, with its headline in the reader's
    #: language. The ranking above ran on summaries without one.
    rendered: dict[uuid.UUID, StorySummary]

    def shown(self) -> list[StorySummary]:
        """The stories the page renders, lead first, in page order."""
        lead = [self.lead] if self.lead is not None else []
        blocks = [self.rendered[e.story.id] for subject in self.subjects for e in subject.entries]
        return (
            lead
            + blocks
            + [self.rendered[card.id] for section in self.sections for card in section.stories]
        )


def assemble(
    db: Session,
    language: Language,
    settings: Settings,
    cap: int,
    *,
    tracked: Mapping[str, int] | None = None,
) -> Assembled | None:
    """Select, rank and place every published story. None when there are none.

    The summaries come from `unbubble_api.corpus`, which keeps them between
    requests and holds every story young enough to reach the page. They carry
    no headline: ranking reads coverage and dates, and the headline is fetched
    below for the stories that reached the page.

    `tracked` lets a caller that has already counted the tracked newsrooms hand
    the count over.
    """
    if tracked is None:
        tracked = tracked_newsrooms(db)
    now = datetime.now(UTC)
    corpus = published_corpus(db, settings, tracked, now)
    if not corpus:
        return None
    summaries = corpus.summaries
    # The outer age limit, before anything picks a story. `summaries` itself
    # stays whole for the subject rows further down, which show a subject's
    # earlier steps however old they are.
    reachable = within_reach(summaries, now=now, settings=settings)

    # Every section renders every day (no more daily facet rotation,
    # frontpage.FACETS). The page budget follows from what actually renders.
    active = active_sections()
    budget = min(
        FRONTPAGE_STORY_CAP,
        sum(min(cap, SECTION_CAPS.get(name, cap)) for name in active) + 1,  # +1 hero
    )

    # Step zero: only stories young enough to compete. A hard window (72h)
    # with a floor: a quiet day falls back to the newest stories rather than
    # an empty page.
    candidates = fresh_pool(reachable, now=now, settings=settings)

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

    def by_relevance(summary: StorySummary) -> tuple[float, str]:
        return (-relevance(summary, now=now, settings=settings), str(summary.id))

    # Subjects that keep producing stories render as one row of a band
    # (docs/decisions/0032). A subject is anchored on any of its steps that
    # reached the page, and its row shows the subject's latest steps, those
    # that did not win a place of their own included (0034): a subject's
    # steps were competing against each other for the same slots.
    subject_of, labels = subjects_of(db, [summary.id for summary in summaries], language)
    members: dict[uuid.UUID, list[uuid.UUID]] = {}
    for story_id, thread_id in subject_of.items():
        members.setdefault(thread_id, []).append(story_id)

    def arrange() -> tuple[
        StorySummary | None,
        list[SubjectBlock],
        dict[uuid.UUID, datetime],
        list[StorySummary],
    ]:
        """The pool as the page uses it: its lead, its subject rows, and the rest by relevance."""
        # The hero is the most relevant story in the balanced pool, and it is
        # removed before placement so it cannot also appear inside a row.
        ranked = sorted(pool, key=by_relevance)
        # Strong *and* recent. Relevance alone can lead the page with a
        # four-day-old story -- prestige and breadth outlive recency by design,
        # so the decay term loses to them eventually -- and a front page headed
        # by last week reads as abandoned however good the story is. Falling
        # back to the best of any age rather than leaving the hero empty: a
        # quiet news day is not an error. Recent means recently *covered*
        # (`active_at`): the day a treaty is signed, the story about its
        # announcement four days earlier is today's news again.
        fresh = [
            summary
            for summary in ranked
            if summary.active_at
            and (now - summary.active_at) <= timedelta(hours=settings.frontpage_lead_max_age_hours)
        ]
        preferred = fresh or ranked
        lead = preferred[0] if preferred else None
        anchored = {subject_of[s.id] for s in ranked if s.id in subject_of}
        reported = reported_at(db, [s for thread in anchored for s in members.get(thread, [])])
        blocks = subject_blocks(
            [summary.id for summary in ranked],
            subject_of,
            members,
            reported,
            exclude=lead.id if lead is not None else None,
        )
        absorbed = {s for block in blocks for s in block.absorbed}
        rest = [
            summary
            for summary in ranked
            if (lead is None or summary.id != lead.id) and summary.id not in absorbed
        ]
        return lead, blocks, reported, rest

    # The scarce sections are the page's centrepiece (owner, 2026-09-02): each
    # is guaranteed SECTION_FLOORS stories whenever that many qualify within
    # reach. The balanced selection has no notion of section fit, so a day
    # whose round-robin happens to skip the qualifying stories would leave
    # them thin however rich the corpus -- here the missing qualifiers join
    # the pool, most relevant first, and `enforce_floors` below makes sure
    # distribution actually seats them.
    #
    # This is the only way an old story reaches the page (docs/decisions/0037).
    # The search widens in two rings: the fresh candidates first, then every
    # story within reach, so this week's blind spot is taken before last
    # month's and an older one only when there is no newer. A blind spot does
    # not stop being one after a week -- the sections feed on weekly cadences
    # (the WOZ publishes on Thursdays) -- but it enters to fill its own row,
    # not through the selection above, where it took a class's whole turn.
    #
    # What counts towards a floor is what can still be seated: a qualifying
    # story that leads the page or sits in a subject's row fills no section
    # (`floor_shortfall`). A story added here can itself turn out to be one of
    # those, so the pool is arranged again after each round, a bounded number
    # of times.
    lead, blocks, reported, rest = arrange()
    for _ in range(FLOOR_ROUNDS):
        extras = floor_shortfall(
            rest,
            (candidates, reachable),
            floors=SECTION_FLOORS,
            taken={summary.id for summary in pool},
            now=now,
            settings=settings,
        )
        if not extras:
            break
        pool.extend(extras)
        lead, blocks, reported, rest = arrange()
    by_any_id = {summary.id: summary for summary in summaries}

    # Step two: where each story goes. Fit scores per section, then an even
    # distribution that keeps stories in sections they score well for.
    matrix = {summary.id: fits(summary, now=now, settings=settings) for summary in rest}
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

    # Last, and only an order: within a row, a story whose page lists
    # commentary labelled «Einordnung» counts its fit `1 + frontpage_commentary_lift`
    # times. Which section it is in and whether it reached the page are
    # decided above and do not move (docs/decisions/0029).
    placed = lift(
        placed,
        {summary.id: commentary_lift(summary, settings) for summary in rest},
        LIFTED_SECTIONS,
        order=lambda story_id: freshness.get(story_id, 0.0),
    )

    stranded = unplaced(matrix, placed)
    if stranded:
        # `latest` scores every story above zero, so this cannot happen unless a
        # scorer regressed. Logged rather than swallowed: a silent drop is how a
        # scoring gap stays invisible.
        log.warning("frontpage.unplaced", count=len(stranded))

    seated = {key: placed.get(key, [])[: capacities[key]] for key in active}

    # Headlines last, and only for what the page renders: a few dozen stories
    # out of every published one.
    rendered = corpus.headed(
        db,
        [
            *([lead.id] if lead is not None else []),
            *(s for block in blocks for s in block.story_ids),
            *(row.story_id for rows in seated.values() for row in rows),
        ],
        language,
    )
    subjects = [
        Subject(
            id=block.thread_id,
            label=labels[block.thread_id],
            entries=[
                SubjectEntry(story=story_card(rendered[s]), reported_at=reported.get(s))
                for s in block.story_ids
            ],
            total=block.total,
        )
        for block in blocks
    ]
    sections = [
        Section(
            key=key,
            stories=[story_card(rendered[row.story_id]) for row in seated[key]],
            total=len(placed.get(key, [])),
            layout=spec_of(key).layout,
            rated_newsrooms=(
                sum(
                    1
                    for row in seated[key]
                    if rendered[row.story_id].coverage.lean_spread is not None
                )
                if spec_of(key).rated_claim
                else None
            ),
        )
        for key in active
    ]

    # What the page shows, by whose coverage it is: the selected pool and the
    # earlier steps a subject row brought onto the page with it (0034), or the
    # balance printed on the page would leave out stories it shows.
    pooled_ids = {summary.id for summary in pool}
    brought = [by_any_id[s] for block in blocks for s in block.story_ids if s not in pooled_ids]
    counts: dict[str, int] = dict.fromkeys(BALANCE_CLASSES, 0)
    for summary in [*pool, *brought]:
        counts[balance_class(summary)] += 1

    # What was available before the symmetric cap, so an operator can tell "we
    # showed two left-only stories" from "two was all there was". Only the second
    # says whether to source another left-of-cut title.
    available = balance_shortfall(reachable)
    withheld = {
        name: available[name] - counts[name]
        for name in ("left_only", "right_only")
        if available[name] > counts[name]
    }
    if withheld:
        log.info("frontpage.balance_withheld", available=available, shown=counts, withheld=withheld)

    return Assembled(
        pool=pool,
        lead=rendered[lead.id] if lead is not None else None,
        subjects=subjects,
        sections=sections,
        counts=counts,
        rendered=rendered,
    )


@router.get("", summary="Front page")
def get_front_page(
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
    return HomePage(
        lead=story_card(built.lead) if built.lead is not None else None,
        subjects=built.subjects,
        sections=built.sections,
        balance=built.counts,
        outlets=card_outlets(built.shown()),
    )
