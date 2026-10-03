"""Given a fit matrix, place every story in exactly one section.

Deliberately generic: nothing here knows what a blind spot is or why `latest`
always scores. It takes scores keyed by section, an optional ordering for
tie-breaks, and the caps and floors, and returns an assignment. That is what
makes the placement testable with a dozen hand-written numbers, and it is why
the two designs recorded below could be compared at all.

Three passes run in this order, and each exists because the one before it
cannot do its job:

1. `distribute` -- best fit, then even out.
2. `enforce_floors` -- pull qualifying stories back into a scarce section that
   the first two steps left under its minimum.
3. `fill_capacities` -- move rows hidden past a display cap into a visible
   vacancy somewhere they also truthfully belong.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from unbubble_core.frontpage.sections import SECTIONS

__all__ = [
    "Placement",
    "admits",
    "by_section",
    "distribute",
    "enforce_floors",
    "fill_capacities",
    "lift",
    "loads",
    "unplaced",
]

#: How a caller orders stories that score identically. Lower comes first.
Order = Callable[[uuid.UUID], float]

FitMatrix = Mapping[uuid.UUID, Mapping[str, float]]


@dataclass(frozen=True)
class Placement:
    """Where one story landed, and how well it fitted."""

    story_id: uuid.UUID
    section: str
    score: float


def fit_of(fits: FitMatrix, story: uuid.UUID, section: str) -> float:
    """This story's score for one section. Absent and zero mean the same thing."""
    return fits[story].get(section, 0.0)


def admits(fits: FitMatrix, story: uuid.UUID, section: str) -> bool:
    """Whether `section` may hold `story` at all.

    **Zero is a hard exclusion, never a low score.** A story the left did cover
    can never appear under "the left is not covering this", however empty that
    section is -- the heading is a claim about the contents, and an empty
    section is a far smaller failure than a false one.

    Every pass asks this one question instead of writing `> 0.0` itself, so the
    boundary cannot be relaxed in the rebalancer while the placer keeps it. Two
    rules in this codebase drifted exactly that way when they were derived in
    more than one place (`ratings.is_blind_spot`, the served lean threshold),
    and this one is load-bearing for a section heading's truth.
    """
    return fit_of(fits, story, section) > 0.0


def _cheapest_donation(
    fits: FitMatrix,
    placed: Mapping[str, list[uuid.UUID]],
    *,
    donors: Sequence[str],
    into: str,
    target: int,
    rank: Order,
) -> tuple[str, uuid.UUID] | None:
    """The least damaging story to move into `into`, or None if nothing may.

    Drawn from *any* section holding at least two more than `into`, not only the
    fullest. That restriction left a section empty while a story that fitted it
    sat in a middling one: measured over the full candidate corpus, exactly one
    story of 229 could occupy `for_the_right`, best fit put it elsewhere, and
    because that elsewhere was not the single largest section the rebalance never
    looked at it. An empty row on a page carrying 121 stories reads as broken,
    and it was.

    Ranked by how much fit the move costs, then by draining the *fuller* source.
    That second term is not cosmetic: without it a tie drained the scarce
    section, because a story fitting a rare section and a generic one equally
    well would be taken out of the rare one on an id tie-break -- the exact
    starvation this whole design is meant to prevent, arriving through the
    rebalancer instead of the placer.
    """
    best: tuple[tuple[float, int, float, str], str, uuid.UUID] | None = None
    for name in donors:
        if name == into or len(placed[name]) - target < 2:
            continue
        for story in placed[name]:
            if not admits(fits, story, into):
                continue
            key = (
                fit_of(fits, story, name) - fit_of(fits, story, into),
                -len(placed[name]),
                rank(story),
                str(story),
            )
            if best is None or key < best[0]:
                best = (key, name, story)
    if best is None:
        return None
    _key, source, story = best
    return source, story


def distribute(
    fits: FitMatrix,
    *,
    sections: Sequence[str] = SECTIONS,
    order: Order | None = None,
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

    # Pass one: everybody to their best section. Ties go to the section earlier
    # in SECTIONS, so the page's own reading order decides rather than a hash.
    for story in sorted(fits, key=lambda s: (rank(s), str(s))):
        options = [name for name in sections if admits(fits, story, name)]
        if not options:
            continue
        best_section = min(
            options, key=lambda name: (-fit_of(fits, story, name), sections.index(name))
        )
        placed[best_section].append(story)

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
        donation = _cheapest_donation(
            fits,
            placed,
            donors=candidates,
            into=emptiest,
            target=len(placed[emptiest]),
            rank=rank,
        )
        if donation is None:
            # Nothing anywhere can fill it. Not a failure -- some sections have no
            # eligible story at all -- so stop trying and let it stay empty
            # rather than spin.
            stuck.add(emptiest)
            continue
        source, story = donation
        placed[source].remove(story)
        placed[emptiest].append(story)

    out: dict[str, list[Placement]] = {}
    for section in placed:
        rows = [
            Placement(story_id=story, section=section, score=fit_of(fits, story, section))
            for story in placed[section]
        ]
        # Within a section, the best examples first: distribution decided *which*
        # stories, this decides what the reader sees at the head of the row.
        rows.sort(key=lambda p: (-p.score, rank(p.story_id), str(p.story_id)))
        out[section] = rows
    return out


def _cheapest_promotion(
    placed: Mapping[str, list[Placement]],
    fits: FitMatrix,
    floors: Mapping[str, int],
    *,
    into: str,
    rank: Order,
) -> tuple[str, Placement] | None:
    """The placed story that loses the least fit by moving into `into`.

    Two sources are off limits whatever they hold: `into` itself, and any
    section already at or below its own floor -- filling one protected row by
    emptying another is not progress. Nothing is admitted on a zero fit, so a
    row that cannot be filled truthfully stays short.
    """
    best: tuple[tuple[float, float, str], str, Placement] | None = None
    for source, rows in placed.items():
        if source == into:
            continue
        if len(rows) <= floors.get(source, 0):
            continue
        for row in rows:
            if not admits(fits, row.story_id, into):
                continue
            gain = fit_of(fits, row.story_id, into)
            key = (row.score - gain, rank(row.story_id), str(row.story_id))
            if best is None or key < best[0]:
                best = (key, source, row)
    if best is None:
        return None
    _key, source, row = best
    return source, row


def enforce_floors(
    placed: dict[str, list[Placement]],
    fits: FitMatrix,
    floors: Mapping[str, int],
    *,
    order: Order | None = None,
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

    This is the safe form of "scarce sections choose first" (docs/product.md 1.4):
    protection stays protection because entry is still gated by the hard
    exclusion, not by need.
    """
    rank = order or (lambda story_id: 0.0)
    for section in floors:
        placed.setdefault(section, [])
    for section, floor in floors.items():
        while len(placed[section]) < floor:
            move = _cheapest_promotion(placed, fits, floors, into=section, rank=rank)
            if move is None:
                break
            source, row = move
            placed[source].remove(row)
            placed[section].append(
                Placement(
                    story_id=row.story_id,
                    section=section,
                    score=fit_of(fits, row.story_id, section),
                )
            )
        placed[section].sort(key=lambda p: (-p.score, rank(p.story_id), str(p.story_id)))
    return placed


def _cheapest_vacancy(
    overflow: Sequence[tuple[str, Placement]],
    placed: dict[str, list[Placement]],
    fits: FitMatrix,
    capacities: Mapping[str, int],
    *,
    rank: Order,
) -> tuple[int, str] | None:
    """Which hidden row moves into which vacancy at the smallest loss of fit.

    Answers with the row's index in `overflow` and the section it may go to, or
    None when no hidden row has a truthful home with room left. The final tie
    term is the section's position in `capacities`, so the choice does not
    depend on the iteration order of `placed`.
    """
    best: tuple[tuple[float, float, str, int], int, str] | None = None
    for index, (source, row) in enumerate(overflow):
        for target, cap in capacities.items():
            if target == source or len(placed.setdefault(target, [])) >= cap:
                continue
            if not admits(fits, row.story_id, target):
                continue
            key = (
                row.score - fit_of(fits, row.story_id, target),
                rank(row.story_id),
                str(row.story_id),
                list(capacities).index(target),
            )
            if best is None or key < best[0]:
                best = (key, index, target)
    if best is None:
        return None
    _key, index, target = best
    return index, target


def fill_capacities(
    placed: dict[str, list[Placement]],
    fits: FitMatrix,
    capacities: Mapping[str, int],
    *,
    order: Order | None = None,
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
        move = _cheapest_vacancy(overflow, placed, fits, capacities, rank=rank)
        if move is None:
            break
        index, target = move
        _source, row = overflow.pop(index)
        placed[target].append(
            Placement(
                story_id=row.story_id,
                section=target,
                score=fit_of(fits, row.story_id, target),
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


def lift(
    placed: dict[str, list[Placement]],
    factors: Mapping[uuid.UUID, float],
    sections: Collection[str],
    *,
    order: Order | None = None,
) -> dict[str, list[Placement]]:
    """Re-order the rows of `sections` by fit times each story's factor.

    The last pass, and only an ordering: every story stays in the section
    the passes above put it in, so a zero fit stays a hard exclusion and the
    floors stay met. What it can change is which stories of a row are shown
    before the display cap, because the cap takes the head of the row.

    `Placement.score` keeps the unlifted fit: it states how good an example
    of the section the story is, and that does not change with commentary.
    A story without a factor counts 1.0. Ties break as everywhere else, on
    `order` and then the id.
    """
    rank = order or (lambda story_id: 0.0)
    for section in sections:
        rows = placed.get(section)
        if rows:
            rows.sort(
                key=lambda p: (
                    -p.score * factors.get(p.story_id, 1.0),
                    rank(p.story_id),
                    str(p.story_id),
                )
            )
    return placed


def loads(placed: Mapping[str, Sequence[Placement]]) -> dict[str, int]:
    """How many stories each section ended up with. For logging and tests."""
    return {section: len(rows) for section, rows in placed.items()}


def unplaced(fits: FitMatrix, placed: Mapping[str, Sequence[Placement]]) -> set[uuid.UUID]:
    """Stories that fit no section at all.

    Surfaced rather than swallowed: a story reaching the front page and matching
    nothing means the scorers have a gap, and a silent drop is how that stays
    invisible. `latest` scores every story above zero, so in practice this is
    empty -- which is exactly why it is worth asserting.
    """
    seen = {row.story_id for rows in placed.values() for row in rows}
    return set(fits) - seen


def by_section(placed: Mapping[str, Sequence[Placement]]) -> dict[uuid.UUID, str]:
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
