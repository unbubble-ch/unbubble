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

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

#: Sections, in the order they appear on the page. Order no longer decides
#: placement -- the fit scores do -- but it still decides reading order, and a
#: reader meets the product's own claims before the generic ones.
SECTIONS: tuple[str, ...] = (
    "for_the_left",
    "for_the_right",
    "one_sided",
    "most_contested",
    "all_three_languages",
    "public_only",
    "region_de",
    "region_fr",
    "region_it",
    "top",
    "latest",
)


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
        fullest = max(candidates, key=lambda name: (len(placed[name]), -sections.index(name)))
        emptiest = min(candidates, key=lambda name: (len(placed[name]), sections.index(name)))
        if len(placed[fullest]) - len(placed[emptiest]) < 2:
            break
        movable = [story for story in placed[fullest] if fit(story, emptiest) > 0.0]
        if not movable:
            stuck.add(emptiest)
            continue
        story = min(
            movable,
            key=lambda s: (fit(s, fullest) - fit(s, emptiest), rank(s), str(s)),
        )
        placed[fullest].remove(story)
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
    "SECTIONS",
    "Placement",
    "by_section",
    "distribute",
    "loads",
    "unplaced",
]
