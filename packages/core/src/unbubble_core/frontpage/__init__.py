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

The package splits along those seams, so that a change to one has a single file
to change and a single suite to run:

* `sections` -- the layout vocabulary. One table; every other structure the page
  needs is derived from it.
* `scoring` -- activity, recency, prestige, reach, relevance and the daily seed. Knows
  nothing about sections.
* `selection` -- which stories reach the page at all, balanced across coverage
  classes. Knows nothing about sections either.
* `fit` -- one scorer per section, the only place that knows what a section
  means.
* `distribution` -- the assignment algorithm, generic over whatever sections and
  scores it is handed.

Importing from `unbubble_core.frontpage` directly is the supported way in; the
submodules are an arrangement, not five separate interfaces.
"""

from unbubble_core.frontpage.distribution import (
    Placement,
    admits,
    by_section,
    distribute,
    enforce_floors,
    fill_capacities,
    lift,
    loads,
    unplaced,
)
from unbubble_core.frontpage.fit import fits
from unbubble_core.frontpage.scoring import (
    QUALITY_SCALE_MAX,
    active_at,
    commentary_lift,
    daily_jitter,
    prestige,
    reach,
    recency,
    relevance,
)
from unbubble_core.frontpage.sections import (
    FACETS,
    FRONTPAGE_STORY_CAP,
    LIFTED_SECTIONS,
    PAGE_BLOCKS,
    SECTION_CAPS,
    SECTION_FLOORS,
    SECTION_SPECS,
    SECTIONS,
    SKELETON,
    Block,
    Section,
    SectionSpec,
    active_sections,
    spec_of,
)
from unbubble_core.frontpage.selection import (
    BALANCE_CLASSES,
    balance_class,
    balance_shortfall,
    floor_shortfall,
    fresh_pool,
    reach_cutoff,
    select,
    within_reach,
)
from unbubble_core.frontpage.threads import (
    MAX_BLOCK_STORIES,
    MAX_SUBJECT_BLOCKS,
    SubjectBlock,
    subject_blocks,
)

# Re-exported rather than left to its own module because the blind-spot fit and
# the API's card badge are the two callers of the same predicate, and this is
# where the front page's half of that pair lives (`ratings.is_blind_spot`).
from unbubble_core.ratings import MIN_RATED_FOR_LEAN_CLAIM

__all__ = [
    "BALANCE_CLASSES",
    "FACETS",
    "FRONTPAGE_STORY_CAP",
    "LIFTED_SECTIONS",
    "MAX_BLOCK_STORIES",
    "MAX_SUBJECT_BLOCKS",
    "MIN_RATED_FOR_LEAN_CLAIM",
    "PAGE_BLOCKS",
    "QUALITY_SCALE_MAX",
    "SECTIONS",
    "SECTION_CAPS",
    "SECTION_FLOORS",
    "SECTION_SPECS",
    "SKELETON",
    "Block",
    "Placement",
    "Section",
    "SectionSpec",
    "SubjectBlock",
    "active_at",
    "active_sections",
    "admits",
    "balance_class",
    "balance_shortfall",
    "by_section",
    "commentary_lift",
    "daily_jitter",
    "distribute",
    "enforce_floors",
    "fill_capacities",
    "fits",
    "floor_shortfall",
    "fresh_pool",
    "lift",
    "loads",
    "prestige",
    "reach",
    "reach_cutoff",
    "recency",
    "relevance",
    "select",
    "spec_of",
    "subject_blocks",
    "unplaced",
    "within_reach",
]
