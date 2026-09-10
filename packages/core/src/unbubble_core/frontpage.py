"""Scoring every story for every front-page section, then distributing them.

The front page used to fill a fixed number of slots in priority order, each
section claiming what earlier ones had not taken. That produces two problems at
once. With a small corpus the later sections come back empty, because the
specific ones consumed everything; with a large one, priority order decides
placement even when a story is a far better example of a lower section than of
the one that grabbed it -- "newest" is true of everything, so whatever it reaches
first it keeps.

So placement is a two-step decision, and the two steps answer different
questions:

1. **Fit.** For each (story, section) pair, how good an example of that section
   is this story? Zero means "not an example at all" and is a hard exclusion, not
   a low score -- a story the left *did* cover can never appear under "the left
   is not covering this", however empty that section is.
2. **Distribution.** Given the fit matrix, place every story exactly once,
   filling the sections as evenly as the fits allow while keeping stories in
   sections they score well for.

Keeping them apart is what makes the result explainable: a section's contents are
"the stories that fit it, minus those another section needed more", and both
halves of that sentence are inspectable.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.ratings import MIN_RATED_FOR_LEAN_CLAIM, is_blind_spot
from unbubble_core.schemas.story import StorySummary

#: Top of each quality study's own scale, so an outlet measured out of 10 is
#: comparable with one measured out of 100. The studies are never blended into a
#: single published number (CLAUDE.md 3.2); this is display normalisation, used
#: only for ranking.
QUALITY_SCALE_MAX: dict[str, float] = {"mqr_0_100": 100.0, "foeg_qualitaetsscore_0_10": 10.0}

#: Sections, in the order they appear on the page. Order no longer decides
#: placement -- the fit scores do -- but it still decides reading order, and a
#: reader meets the product's own claims before the generic ones.
SECTIONS: tuple[str, ...] = (
    "top",
    "for_the_left",
    "for_the_right",
    "unique_perspective",
    "most_contested",
    "all_three_languages",
    "region_de",
    "region_fr",
    "region_it",
    "latest",
)

#: The sections every page carries: the product thesis. The hero and the broad
#: stories are why a reader comes, the two blind spots are the claim no
#: competitor makes, a single voice is the niche the broad-coverage ranking
#: would otherwise suppress, and `latest` is the catch-all that guarantees
#: placement.
SKELETON: tuple[str, ...] = (
    "top",
    "for_the_left",
    "for_the_right",
    "unique_perspective",
    "latest",
)

#: The facet blocks. All of them render every day (owner's decision,
#: 2026-09-10, reverting the 2026-09-02 rotation): a section that only
#: appears one day in three hid the language-region stories from a reader who
#: expected them on every visit, and a French- or Italian-only story with a
#: near-perfect `region_fr`/`region_it` fit fell through to `latest` on any
#: day that facet was not the day's pick -- the front page's own structure
#: was working against the cross-language differentiator (CLAUDE.md 1.1, 1.4).
#: A consistent, non-rotating structure was judged more important than the
#: shorter page rotation bought. `FACETS` stays a list of groups (rather than
#: folding straight into `SKELETON`) because the language group still renders
#: as one block on one tinted ground in the frontend, and `len(FACETS)`
#: still means "how many facet blocks" for the methodology page.
FACETS: tuple[tuple[str, ...], ...] = (
    ("most_contested",),
    ("all_three_languages", "region_de", "region_fr", "region_it"),
)

#: How the sections group into the blocks a reader actually counts. The two
#: blind spots render side by side as one comparison rather than stacked
#: (CLAUDE.md 8.2b: "level with each other they are the comparison this product
#: exists to make"), and the language sections share one tinted ground. So the
#: page shows six blocks over ten sections, and the methodology page must say
#: six -- `len(SKELETON) + len(FACETS)` said seven, counting the blind-spot pair
#: twice. `apps/web/app/pages/index.vue` renders exactly this order.
PAGE_BLOCKS: tuple[tuple[str, ...], ...] = (
    ("top",),
    ("unique_perspective",),
    ("for_the_left", "for_the_right"),
    ("most_contested",),
    ("all_three_languages", "region_de", "region_fr", "region_it"),
    ("latest",),
)

#: The homepage is deliberately finite, but should take more than one quick
#: scroll. With every facet always active the section capacities total 41;
#: bounding the selection here keeps the page from growing past that on a rich
#: day while still letting every section fill (owner's decision, 2026-09-10).
FRONTPAGE_STORY_CAP = 42

#: Stories each section shows by default: 1 hero + 6 broad + 3 + 3 blind spots
#: + 4 unique voices + 4 most contested + 9 language (3 all-three, 2 per
#: region) + up to 12 latest,
#: bounded by ``FRONTPAGE_STORY_CAP``. Twelve lets the catch-all absorb a
#: facet section with no qualifying stories that day instead of shortening
#: the page. The request's `per_section` can lower these, never raise them.
SECTION_CAPS: dict[str, int] = {
    "top": 6,
    "for_the_left": 3,
    "for_the_right": 3,
    "most_contested": 4,
    "unique_perspective": 4,
    "all_three_languages": 3,
    "region_de": 2,
    "region_fr": 2,
    "region_it": 2,
    "latest": 12,
}


def active_sections() -> tuple[str, ...]:
    """The sections every page renders: the skeleton plus every facet.

    Used to rotate one facet per calendar day; reverted (owner, 2026-09-10) so
    the page's structure never changes -- see the note on `FACETS`. Returned
    in `SECTIONS` order because reading order is decided there, not here.
    """
    chosen: set[str] = set(SKELETON)
    for facet in FACETS:
        chosen.update(facet)
    return tuple(name for name in SECTIONS if name in chosen)


def daily_jitter(story_id: uuid.UUID, day: date) -> float:
    """Deterministic pseudo-random value in [0, 1) for one story on one day.

    Hashed rather than drawn, so the page is reproducible: the same request on
    the same day ranks identically, and the next day every story gets a fresh
    draw. This is what rotates comparable candidates through the page without
    the server remembering what it showed yesterday.
    """
    digest = hashlib.sha256(f"{story_id}:{day.isoformat()}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


@dataclass(frozen=True)
class Placement:
    """Where one story landed, and how well it fitted."""

    story_id: uuid.UUID
    section: str
    score: float


def distribute(
    fits: Mapping[uuid.UUID, Mapping[str, float]],
    *,
    sections: Sequence[str] = SECTIONS,
    order: Callable[[uuid.UUID], float] | None = None,
) -> dict[str, list[Placement]]:
    """Place every story in exactly one section: best fit first, then even out.

    Two passes, because the two goals genuinely conflict and doing them at once
    kept producing a plausible algorithm that failed one of them.

    **Pass one, best fit.** Every story goes to the section it scores highest
    for. This alone satisfies "stories land where they rank high" perfectly and
    balance not at all -- with every fit equal, everything piles into one
    section.

    **Pass two, rebalance.** While some section holds at least two more stories
    than another, move one story across, choosing the story that *loses the
    least* fit by moving. Each move strictly reduces the gap, so it terminates,
    and it never moves a story that would lose a lot when one that loses little
    is available.

    The discarded attempts are worth recording, because both looked right:

    * *Priority order, each section claiming what earlier ones left.* Empties the
      later sections on a small corpus, and lets "newest" -- true of everything --
      keep whatever it reaches first.
    * *Least-loaded section first, taking its best remaining story.* Balances
      well and places badly: a rare section, being empty, gets first pick and
      takes a story that fitted a later section far better. Measured on a case
      with one story at 0.95 for "top" and 0.3 for a blind-spot section, it went
      to the blind spot -- total fit 0.5 where the other assignment scores 1.15.

    Ties break on `order` (lower first) and then the id, never on dictionary
    iteration order, so the page does not reshuffle between identical requests.
    """
    rank = order or (lambda story_id: 0.0)
    placed: dict[str, list[uuid.UUID]] = {section: [] for section in sections}

    def fit(story: uuid.UUID, section: str) -> float:
        return fits[story].get(section, 0.0)

    # Pass one: everybody to their best section. Ties go to the section earlier
    # in SECTIONS, so the page's own reading order decides rather than a hash.
    for story in sorted(fits, key=lambda s: (rank(s), str(s))):
        options = [name for name in sections if fit(story, name) > 0.0]
        if not options:
            continue
        placed[min(options, key=lambda name: (-fit(story, name), sections.index(name)))].append(
            story
        )

    # Pass two: even out. A gap of one is left alone -- eleven stories across
    # four sections cannot be level, and chasing it would shuffle stories for
    # nothing.
    #
    # `stuck` holds sections that cannot be filled any further because nothing
    # in the fullest section is eligible for them. Tracked in a set rather than
    # by editing `sections`, which an earlier version did: mutating the argument
    # mid-loop also changed the tie-break ordering used above it, so the output
    # depended on how many rebalancing rounds had run.
    stuck: set[str] = set()
    while True:
        candidates = [name for name in sections if name not in stuck]
        if len(candidates) < 2:
            break
        emptiest = min(candidates, key=lambda name: (len(placed[name]), sections.index(name)))
        target = len(placed[emptiest])

        # Draw from *any* section holding at least two more, not only the
        # fullest. That restriction left a section empty while a story that fitted
        # it sat in a middling one: measured over the full candidate corpus,
        # exactly one story of 229 could occupy `for_the_right`, best fit put it
        # elsewhere, and because that elsewhere was not the single largest
        # section the rebalance never looked at it. An empty row on a page with
        # 121 stories on it reads as broken, and it was.
        # Ranked by how much fit the move costs, then by draining the *fuller*
        # source. That second term is not cosmetic: without it a tie drained the
        # scarce section, because a story fitting a rare section and a generic one
        # equally well would be taken out of the rare one on an id tie-break --
        # the exact starvation this whole design is meant to prevent, arriving
        # through the rebalancer instead of the placer.
        best: tuple[tuple[float, int, float, str], str, uuid.UUID] | None = None
        for name in candidates:
            if name == emptiest or len(placed[name]) - target < 2:
                continue
            for story in placed[name]:
                if fit(story, emptiest) <= 0.0:
                    continue
                key = (
                    fit(story, name) - fit(story, emptiest),
                    -len(placed[name]),
                    rank(story),
                    str(story),
                )
                if best is None or key < best[0]:
                    best = (key, name, story)
        if best is None:
            # Nothing anywhere can fill it. Not a failure -- some sections have no
            # eligible story at all -- so stop trying and let it stay empty
            # rather than spin.
            stuck.add(emptiest)
            continue
        _key, source, story = best
        placed[source].remove(story)
        placed[emptiest].append(story)

    out: dict[str, list[Placement]] = {}
    for section in placed:
        rows = [
            Placement(story_id=story, section=section, score=fit(story, section))
            for story in placed[section]
        ]
        # Within a section, the best examples first: distribution decided *which*
        # stories, this decides what the reader sees at the head of the row.
        rows.sort(key=lambda p: (-p.score, rank(p.story_id), str(p.story_id)))
        out[section] = rows
    return out


#: The blind spots are the section the product is named for (owner,
#: 2026-09-02): each side should hold at least this many stories whenever
#: that many qualify anywhere on the page. A floor, not a quota -- zero fits
#: stay hard exclusions, so a corpus without two qualifying stories leaves
#: the floor unmet rather than the heading false.
SECTION_FLOORS: dict[str, int] = {"for_the_left": 2, "for_the_right": 2}


def enforce_floors(
    placed: dict[str, list[Placement]],
    fits: Mapping[uuid.UUID, Mapping[str, float]],
    floors: Mapping[str, int],
    *,
    order: Callable[[uuid.UUID], float] | None = None,
) -> dict[str, list[Placement]]:
    """Move qualifying stories into under-floor sections, cheapest move first.

    `distribute` seats every story where it fits best and then evens out, and
    both steps can leave a scarce section under its floor while stories that
    *qualify* for it sit in generic rows -- a blind-spot story is usually also
    a decent `latest` entry. This pass runs after distribution: while a
    floored section holds fewer than its floor, take the placed story that
    loses the least fit by moving, among those with a positive fit for the
    section. Nothing is admitted on a zero fit (the heading stays true), and
    no floored section is drained below its own floor to fill another.

    This is the safe form of "scarce sections choose first" (CLAUDE.md 1.4):
    protection stays protection because entry is still gated by the hard
    exclusion, not by need.
    """
    rank = order or (lambda story_id: 0.0)
    for section in floors:
        placed.setdefault(section, [])
    for section, floor in floors.items():
        while len(placed[section]) < floor:
            best: tuple[tuple[float, float, str], str, Placement] | None = None
            for source, rows in placed.items():
                if source == section:
                    continue
                if len(rows) <= floors.get(source, 0):
                    continue
                for row in rows:
                    gain = fits[row.story_id].get(section, 0.0)
                    if gain <= 0.0:
                        continue
                    key = (row.score - gain, rank(row.story_id), str(row.story_id))
                    if best is None or key < best[0]:
                        best = (key, source, row)
            if best is None:
                break
            _key, source, row = best
            placed[source].remove(row)
            placed[section].append(
                Placement(
                    story_id=row.story_id,
                    section=section,
                    score=fits[row.story_id].get(section, 0.0),
                )
            )
        placed[section].sort(key=lambda p: (-p.score, rank(p.story_id), str(p.story_id)))
    return placed


def fill_capacities(
    placed: dict[str, list[Placement]],
    fits: Mapping[uuid.UUID, Mapping[str, float]],
    capacities: Mapping[str, int],
    *,
    order: Callable[[uuid.UUID], float] | None = None,
) -> dict[str, list[Placement]]:
    """Move hidden overflow into visible vacancies when the fit is truthful.

    Selection budgets against the sum of the section caps, but distribution is
    intentionally about fit and balance rather than presentation capacity.  On
    the live page that left 24 stories distributed as 7/5/5/0/7: five sat past
    their row caps while the eight-slot latest row had a vacancy, and the empty
    rotating facet made the page stop at 20 visible stories.

    Only rows already beyond their source's display cap may move.  Visible rows
    therefore keep their order and the blind-spot floors stay intact.  A move
    still requires positive fit; an empty factual section remains preferable to
    putting a false example under its heading.
    """
    rank = order or (lambda story_id: 0.0)
    overflow: list[tuple[str, Placement]] = []

    for section, rows in placed.items():
        cap = capacities.get(section, len(rows))
        overflow.extend((section, row) for row in rows[cap:])
        placed[section] = rows[:cap]

    while overflow:
        best: tuple[tuple[float, float, str, int], int, str] | None = None
        for index, (source, row) in enumerate(overflow):
            for target, cap in capacities.items():
                if target == source or len(placed.setdefault(target, [])) >= cap:
                    continue
                target_fit = fits[row.story_id].get(target, 0.0)
                if target_fit <= 0.0:
                    continue
                key = (
                    row.score - target_fit,
                    rank(row.story_id),
                    str(row.story_id),
                    list(capacities).index(target),
                )
                if best is None or key < best[0]:
                    best = (key, index, target)
        if best is None:
            break
        _key, index, target = best
        _source, row = overflow.pop(index)
        placed[target].append(
            Placement(
                story_id=row.story_id,
                section=target,
                score=fits[row.story_id].get(target, 0.0),
            )
        )

    # Rows with nowhere truthful to go remain recorded after the visible cap.
    # `Section.total` can then explain that more existed, and `unplaced` keeps
    # its invariant that selection never silently loses a story.
    for source, row in overflow:
        placed[source].append(row)
    for rows in placed.values():
        rows.sort(key=lambda p: (-p.score, rank(p.story_id), str(p.story_id)))
    return placed


def loads(placed: Mapping[str, Sequence[Placement]]) -> dict[str, int]:
    """How many stories each section ended up with. For logging and tests."""
    return {section: len(rows) for section, rows in placed.items()}


def unplaced(
    fits: Mapping[uuid.UUID, Mapping[str, float]], placed: Mapping[str, Sequence[Placement]]
) -> set[uuid.UUID]:
    """Stories that fit no section at all.

    Surfaced rather than swallowed: a story reaching the front page and matching
    nothing means the scorers have a gap, and a silent drop is how that stays
    invisible. `latest` scores every story above zero, so in practice this is
    empty -- which is exactly why it is worth asserting.
    """
    seen = {row.story_id for rows in placed.values() for row in rows}
    return set(fits) - seen


def by_section(
    placed: Mapping[str, Sequence[Placement]],
) -> dict[uuid.UUID, str]:
    """Reverse index, for asserting that nothing was placed twice."""
    out: dict[uuid.UUID, str] = {}
    counts: dict[uuid.UUID, int] = defaultdict(int)
    for section, rows in placed.items():
        for row in rows:
            out[row.story_id] = section
            counts[row.story_id] += 1
    duplicated = {story for story, n in counts.items() if n > 1}
    if duplicated:
        raise AssertionError(f"placed more than once: {duplicated}")
    return out


__all__ = [
    "BALANCE_CLASSES",
    "FACETS",
    "FRONTPAGE_STORY_CAP",
    "MIN_RATED_FOR_LEAN_CLAIM",
    "QUALITY_SCALE_MAX",
    "SECTIONS",
    "SECTION_CAPS",
    "SECTION_FLOORS",
    "SKELETON",
    "Placement",
    "active_sections",
    "balance_class",
    "balance_shortfall",
    "by_section",
    "daily_jitter",
    "distribute",
    "enforce_floors",
    "fill_capacities",
    "fits",
    "fresh_pool",
    "loads",
    "prestige",
    "reach",
    "recency",
    "relevance",
    "select",
    "unplaced",
]


# ---------------------------------------------------------------------------
# Relevance, and why the front page cannot simply take the top N
# ---------------------------------------------------------------------------


def recency(published: datetime | None, *, now: datetime, half_life_hours: float) -> float:
    """Exponential decay, 1.0 for something published this instant.

    Decay rather than a cut-off so the page can change every hour without
    discarding a strong story the moment a weaker newer one arrives: at a 36-hour
    half-life yesterday's news is still worth half of today's, and something
    genuinely broad can outrank a fresh thin story for a day or two.
    """
    if published is None:
        return 0.0
    hours = max(0.0, (now - published).total_seconds() / 3600.0)
    return float(0.5 ** (hours / half_life_hours))


def prestige(summary: StorySummary, settings: Settings) -> float:
    """The best quality score among the outlets that covered this, 0-1.

    The *maximum*, not the mean, and that is deliberate: one deeply reported
    piece is what makes a story worth a reader's click, and averaging lets a
    swarm of commodity coverage drag down a story the NZZ and Le Temps also
    carried. It reads "was this taken seriously by anyone good", which is the
    question CLAUDE.md 1.3 says to reward.

    Normalised by each study's own scale, so an outlet measured out of 10 is
    comparable with one measured out of 100 -- and an outlet no study rated
    contributes a neutral value rather than a zero.
    """
    best = 0.0
    for outlet in summary.outlets:
        share = None
        for rating in outlet.ratings:
            # `value` is optional now that a rating may be a classification with
            # no number. Quality ratings always carry one -- both studies are
            # numeric -- so this guard is about the type, not a real case.
            if rating.dimension == RatingDimension.QUALITY and rating.value is not None:
                if rating.scale not in QUALITY_SCALE_MAX:
                    # 79/100 normalised by a guessed 10 is "maximum prestige"; a
                    # renamed scale must fail, not promote.
                    raise ValueError(f"unknown quality scale {rating.scale!r}")
                top = QUALITY_SCALE_MAX[rating.scale]
                share = min(1.0, max(0.0, rating.value / top))
        best = max(best, settings.frontpage_quality_when_unrated if share is None else share)
    return best


def reach(summary: StorySummary, settings: Settings) -> float:
    """How broadly this was covered, 0-1, saturating at `frontpage_reach_full`.

    Saturating rather than linear: the difference between one newsroom and four
    is the difference between a niche item and a national story, while the
    difference between eight and eleven is noise.
    """
    full = max(1, settings.frontpage_reach_full)
    return min(1.0, summary.newsroom_count / full)


def relevance(summary: StorySummary, *, now: datetime, settings: Settings) -> float:
    """Recency, prestige and breadth in one number.

    Used to decide *which* stories reach the front page, never where they go --
    section placement is the fit scores' job. Keeping the two apart is what lets
    a one-sided story with modest reach still hold its blind-spot slot: it
    competes for entry against other one-sided stories, not against the day's
    biggest event.
    """
    return (
        settings.frontpage_weight_recency
        * recency(
            summary.first_published_at,
            now=now,
            half_life_hours=settings.frontpage_recency_half_life_hours,
        )
        + settings.frontpage_weight_quality * prestige(summary, settings)
        + settings.frontpage_weight_reach * reach(summary, settings)
    )


#: The classes the front page balances across.
#:
#: Deliberately political only. Standing alone is a different axis: any outlet
#: can publish a piece that lands far from every established story, and a WOZ
#: essay nobody else carried is *both* niche and left-only coverage. Making
#: "unique" a balance class forced a choice between those two facts and emptied
#: the left-only pool, which is the pool that needs filling.
BALANCE_CLASSES: tuple[str, ...] = (
    "all_sides",
    "left_lean",
    "right_lean",
    "left_only",
    "right_only",
    "centre_only",
    "unrated",
)


def balance_class(summary: StorySummary) -> str:
    """Which side of the spectrum covered this, as a class to balance across.

    This exists because publication volume would otherwise become editorial
    weighting, silently. The Weltwoche publishes on all seven weekdays and the
    WOZ on one; ranking stories purely by relevance therefore fills the page
    with right-only stories not because the right-only ones matter more but
    because there are more of them. A media-criticism product cannot let the
    loudest outlet set its agenda by volume -- that is the thing it exists to
    point out.

    Unrated coverage neither establishes nor breaks a side, as at the gate.

    **A single `mixed` class was the bug this replaces, and it hid a 3:1 tilt.**
    The old rule collapsed centre+right, centre+left and centre+left+right into
    one bucket, so the round-robin below balanced `left_only` against `mixed` --
    which is not balancing left against right at all. Measured on 2026-08-25 over
    166 published stories: centre+right 100, centre+left 2, all three sides 13,
    left-only 18, centre-only 33, right-only 0. Every one of those 115 mixed
    stories was interchangeable to the selector, so the generic sections filled
    on relevance, relevance follows volume, and the page came out with **60
    right-bearing stories against 20 left-bearing** -- the exact failure the
    class system exists to prevent, committed inside it.

    Splitting `mixed` by which sides are actually present is what lets the
    selector see the difference. Note the asymmetry it exposes is real and not
    ours: the right almost never appears without the centre (100 centre+right,
    0 right-only), while the left, when it appears at all, is usually alone (18
    left-only, 2 centre+left). Those are different phenomena and a page that
    calls them both "mixed" cannot reason about either.
    """
    left = summary.coverage.left.newsrooms
    right = summary.coverage.right.newsrooms
    centre = summary.coverage.centre.newsrooms
    if left and right:
        return "all_sides"
    if left:
        return "left_lean" if centre else "left_only"
    if right:
        return "right_lean" if centre else "right_only"
    if centre:
        return "centre_only"
    return "unrated"


def fresh_pool(
    summaries: Sequence[StorySummary],
    *,
    now: datetime,
    settings: Settings,
) -> list[StorySummary]:
    """The stories still young enough to compete for today's page.

    A hard window, applied before selection, because the decay term alone
    cannot retire anything: prestige and breadth outlive recency by design, so
    once a week runs quiet the sections back-fill with two-week-old stories and
    the page reads as abandoned -- which is exactly what it looked like when
    this was written.

    The window does not apply to stories that feed the scarce sections -- a
    measured blind spot, or a single voice nobody else carried. Those pools
    refill on weekly cadences at best, and measurement showed the age limit was
    not what was emptying them: at any age the corpus holds ~50 single-voice
    and ~45 right-blind-spot candidates, while a seven-day window left one of
    each. A section that cannot fill states something false by omission -- "the
    right is not covering this" is worth reading whenever it is true, not only
    when it became true this week -- so scarcity beats recency here.

    The general window still governs everything else, because the decay term
    cannot retire anything on its own.

    If fewer than `frontpage_min_pool` stories survive, the newest stories fill
    the pool back up to that floor regardless of age: a pipeline outage or a
    quiet weekend degrades to slightly older news, never to an empty page.
    """
    general = settings.frontpage_max_age_hours

    def is_scarce(summary: StorySummary) -> bool:
        return bool(
            summary.unique_perspective
            or _blind_spot(summary, "left") > 0.0
            or _blind_spot(summary, "right") > 0.0
        )

    def age_hours(summary: StorySummary) -> float:
        if summary.first_published_at is None:
            return float("inf")
        return (now - summary.first_published_at).total_seconds() / 3600.0

    kept = [s for s in summaries if is_scarce(s) or age_hours(s) <= general]
    floor = settings.frontpage_min_pool
    if len(kept) < floor:
        have = {s.id for s in kept}
        by_age = sorted(
            (s for s in summaries if s.id not in have),
            key=lambda s: (age_hours(s), str(s.id)),
        )
        kept.extend(by_age[: floor - len(kept)])
    return kept


def select(
    summaries: Sequence[StorySummary],
    *,
    limit: int,
    now: datetime,
    settings: Settings,
) -> list[StorySummary]:
    """The stories that reach the front page, balanced across coverage classes.

    Round-robin across the classes, most relevant unpicked story from each in
    turn, so within a class the ranking is pure relevance and publication volume
    decides *which* story appears rather than how many. A class that runs dry
    donates its slots; balance is a target, not a quota enforced against reality.

    **The polarised classes are deliberately not capped against each other.** An
    earlier version limited both to `min(left_only, right_only)`, which sounds
    even-handed and is not: `for_the_left` is fed by stories the centre and right
    both carried, and the centre carries a great deal, while `for_the_right` needs
    left coverage the centre skipped. Capping to the smaller therefore suppressed
    left-hand content because of what *centrist* media chose to cover -- a story
    the left reported alone being withheld for want of a right-only counterpart it
    has nothing to do with.

    Symmetry belongs at the section level instead: comparable numbers of articles
    *for* each side, reached by filling both rather than by trimming one. Both are
    fillable -- 80 stories qualify for `for_the_left` and the WOZ has 37 eligible
    single-source pieces for `for_the_right`.
    """
    pools: dict[str, list[StorySummary]] = {name: [] for name in BALANCE_CLASSES}
    for summary in summaries:
        pools[balance_class(summary)].append(summary)

    # The day-seeded jitter is what makes tomorrow's page differ from today's
    # even when the corpus barely moved: among candidates of comparable
    # relevance a different subset wins each day, deterministically within the
    # day. It perturbs *entry* only -- section fit and the hero stay unjittered,
    # so the biggest story of the day is still the biggest story.
    day = now.date()
    jitter = settings.frontpage_daily_jitter

    def rank(summary: StorySummary) -> tuple[float, str]:
        score = relevance(summary, now=now, settings=settings)
        if jitter:
            score += jitter * daily_jitter(summary.id, day)
        return (-score, str(summary.id))

    for rows in pools.values():
        rows.sort(key=rank)

    chosen: list[StorySummary] = []
    cursors = dict.fromkeys(BALANCE_CLASSES, 0)

    # Round-robin over all seven classes, and deliberately *no* cap of one side
    # against the other. Capping was tried twice and is wrong both times:
    #
    #   * `min(left_only, right_only)` was the first attempt, and it suppressed
    #     left content because of what the *centre* covered -- a story the left
    #     reported alone withheld for want of a right-only counterpart it has
    #     nothing to do with (see the class docstring above).
    #   * Matching all left-bearing against all right-bearing was the second, on
    #     2026-08-25. It reads as strict fairness and does the same damage from
    #     the other end: on a corpus of 9 left-only and 2 right-only it cut the
    #     left to 3. The scarcer side setting the pace means the scarcer side
    #     gets *censored* whenever it is the one in supply.
    #
    # Splitting `mixed` is what actually moved the number, and it needed no cap
    # at all. Giving `all_sides`, `left_lean`, `right_lean` and `centre_only`
    # their own streams stops the largest of them monopolising the early rounds,
    # so a page of 106 draws 13 + 2 + 18 + 33 from the other classes before
    # `right_lean` fills the remainder -- rather than `right_lean` taking a
    # quarter of every round from the start. Nothing is withheld on account of
    # another class's supply; the scarce classes simply get their turn first.
    taken: dict[str, int] = dict.fromkeys(BALANCE_CLASSES, 0)
    ratio = settings.frontpage_lean_ratio

    def lean_allowed(name: str) -> bool:
        """Whether one more centre-plus-one-side story keeps the page honest.

        The allowance is the *opposing side's* whole contribution so far, lean
        and only alike, times the configured ratio -- plus one, so a side is
        never zeroed by an empty counterpart. Without that floor a corpus with
        no left coverage would show no centre+right news either, which asserts
        that one wing has blind spots and the other does not on an asymmetry
        that is really about which titles we track.
        """
        if name == "right_lean":
            opposing = taken["left_lean"] + taken["left_only"]
        elif name == "left_lean":
            opposing = taken["right_lean"] + taken["right_only"]
        else:
            return True
        return taken[name] < max(1.0, opposing * ratio)

    while len(chosen) < limit:
        progressed = False
        for name in BALANCE_CLASSES:
            if len(chosen) >= limit:
                break
            index = cursors[name]
            if index < len(pools[name]) and lean_allowed(name):
                chosen.append(pools[name][index])
                cursors[name] = index + 1
                taken[name] += 1
                progressed = True
        if not progressed:
            break

    # The lean gate shapes the page's composition while supply lasts; it must
    # not convert one side's scarcity into an empty page. With the freshness
    # window in front of this (fresh_pool), a quiet day can leave the pool
    # lopsided -- mostly centre+right -- and the gate then stalls the round-robin
    # with most of the page budget unspent, which showed as a ten-story front
    # page. So once the balanced pass has taken everything it may, the rest of
    # the budget fills openly, still in round-robin relevance order. The
    # balance footer prints what resulted, which is the honest form of the
    # constraint: a visible tilt beats an empty page claiming balance.
    while len(chosen) < limit:
        progressed = False
        for name in BALANCE_CLASSES:
            if len(chosen) >= limit:
                break
            index = cursors[name]
            if index < len(pools[name]):
                chosen.append(pools[name][index])
                cursors[name] = index + 1
                taken[name] += 1
                progressed = True
        if not progressed:
            break
    # Relevance correctly rewards broad, high-quality coverage, but those two
    # durable terms can let yesterday's strong stories fill almost the whole
    # page. A news front page also has to show that the corpus is moving. When
    # enough released stories from the last day exist, reserve a visible share
    # for the strongest of them by replacing the weakest older generic entries.
    # Scarce stories stay protected: the blind-spot and unique-perspective rows
    # refill on weekly publication cadences and are the product's core promise.
    fresh_cutoff = now - timedelta(hours=settings.frontpage_fresh_max_age_hours)

    def is_fresh(summary: StorySummary) -> bool:
        return bool(summary.first_published_at and summary.first_published_at >= fresh_cutoff)

    def is_scarce(summary: StorySummary) -> bool:
        return bool(
            summary.unique_perspective
            or _blind_spot(summary, "left") > 0.0
            or _blind_spot(summary, "right") > 0.0
        )

    available_fresh = sorted((s for s in summaries if is_fresh(s)), key=rank)
    target = min(limit, settings.frontpage_fresh_min, len(available_fresh))
    have = sum(1 for s in chosen if is_fresh(s))
    if have < target:
        chosen_ids = {s.id for s in chosen}
        incoming = [s for s in available_fresh if s.id not in chosen_ids]
        replaceable = sorted(
            (s for s in chosen if not is_fresh(s) and not is_scarce(s)),
            key=rank,
            reverse=True,
        )
        for fresh_story, old_story in zip(incoming[: target - have], replaceable, strict=False):
            chosen[chosen.index(old_story)] = fresh_story
    return chosen


def balance_shortfall(
    summaries: Sequence[StorySummary],
) -> dict[str, int]:
    """How many stories each class had available, before the symmetric cap.

    Logged rather than inferred from the result: "we showed two left-only
    stories" and "two were all there were" are different facts, and only the
    second one tells an operator whether to source another left-of-cut title.
    """
    counts = dict.fromkeys(BALANCE_CLASSES, 0)
    for summary in summaries:
        counts[balance_class(summary)] += 1
    return counts


# ---------------------------------------------------------------------------
# Fit: how good an example of each section a story is
# ---------------------------------------------------------------------------


def _blind_spot(summary: StorySummary, side: str) -> float:
    """Score for "the `side` of the spectrum is not covering this".

    Zero unless that side has *no* covering newsroom and the other side has at
    least two rated ones -- a hard exclusion, because a story the left did cover
    appearing under "the left is not covering this" would make the section's own
    heading false.

    Above that floor the score rises with how loudly the other side covered it,
    and one-sided coverage scores highest of all. That ordering is the point: a
    story two right-rated titles carried and nobody else is the strongest form
    of the claim this section makes, and it is exactly what the ordinary
    three-newsroom gate used to suppress.
    """
    coverage = summary.coverage
    other = "right" if side == "left" else "left"
    opposite = getattr(coverage, other).newsrooms
    centre = coverage.centre.newsrooms
    # One rule, one place. The API's card badge derived this independently and
    # drifted -- see `ratings.is_blind_spot`.
    if not is_blind_spot(
        side=getattr(coverage, side).newsrooms,
        opposite=opposite,
        centre=centre,
        unique_perspective=bool(summary.unique_perspective),
    ):
        return 0.0
    # Loudness counts the other *side* only. Centre newsrooms make the claim
    # sayable -- they are rated coverage -- but they are not what makes it
    # interesting, and counting them let a story with one right-rated title and
    # three centrist ones outrank one carried by two right-rated titles.
    loudness = min(1.0, opposite / 3.0)
    # One-sided coverage is the sharpest version of this section's claim, so it
    # outranks a story the centre also carried at equal volume.
    purity = 1.0 if not centre else 0.6
    return float(round(0.4 + 0.6 * loudness * purity, 4))


def fits(
    summary: StorySummary,
    *,
    now: datetime,
    settings: Settings,
    languages: Sequence[str] = ("de", "fr", "it"),
) -> dict[str, float]:
    """How good an example of each section this story is, 0 meaning "not one".

    Zero is a hard exclusion everywhere, never a low score: a section's heading
    is a claim about its contents, and an empty section is a smaller failure
    than a false one.

    `latest` scores every story above zero, which is what guarantees the
    distribution can always place everything -- and is why `unplaced()` returning
    anything is a bug worth asserting on rather than a state to handle.
    """
    coverage = summary.coverage
    scores: dict[str, float] = {
        "for_the_left": _blind_spot(summary, "left"),
        "for_the_right": _blind_spot(summary, "right"),
        # Widest measured gap between two covering outlets, normalised over the
        # study's full -100..+100 range. Not "most controversial": we measure the
        # spread of measured positions, not the tone of the coverage.
        "most_contested": (
            round(min(1.0, (coverage.lean_spread or 0.0) / 140.0), 4)
            if coverage.lean_spread is not None
            else 0.0
        ),
        # The cross-language dimension, weighted by how evenly the languages
        # share it: a story with one token French article is trilingual on a
        # technicality, and the section is about coverage crossing the border.
        "all_three_languages": (
            round(
                min(
                    1.0,
                    min(coverage.by_language.get(code, 0) for code in languages)
                    / max(1, max(coverage.by_language.values() or [1])),
                )
                * 0.5
                + 0.5,
                4,
            )
            if len(summary.language_coverage) == len(languages)
            else 0.0
        ),
        # Mainstream and well-reported: prestige and breadth, no recency, because
        # "latest" already answers that question.
        # Nobody else we track covered this. Scored as a *moderate* fit on
        # purpose, below what a blind-spot section pays a rated single-source
        # story: a WOZ piece belongs under "the right is not covering this",
        # which says more, while an unrated one -- Republik has no fög position --
        # scores zero there and lands here instead. Set it to 1.0 and every
        # single-source story would pile in here and leave the blind-spot row
        # empty.
        #
        # It also exists because without it these stories cannot win any section
        # at all. Every other row weights reach, and a single-source story has one
        # newsroom: measured, it scores about 0.31 for `top` against 0.6-0.9 for
        # multi-newsroom stories. It would be produced, synthesised, reviewed and
        # then never displayed.
        "unique_perspective": 0.45 if summary.unique_perspective else 0.0,
        "top": round(0.5 * prestige(summary, settings) + 0.5 * reach(summary, settings), 4),
        # The catch-all, and the reason nothing is ever unplaceable.
        "latest": round(
            max(
                0.01,
                recency(
                    summary.first_published_at,
                    now=now,
                    half_life_hours=settings.frontpage_recency_half_life_hours,
                ),
            ),
            4,
        ),
    }
    # Regional sections score by the *share* of covering newsrooms from that
    # region, not by presence. Presence alone made all three identical, because
    # a big Swiss story is carried everywhere -- which answers "what is Romandie
    # reading" with "the same as everyone else".
    total = sum(coverage.by_language.values()) or 1
    for code in languages:
        here = coverage.by_language.get(code, 0)
        scores[f"region_{code}"] = round(here / total, 4) if here else 0.0
    return scores
