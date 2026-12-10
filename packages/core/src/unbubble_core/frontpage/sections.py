"""The page's layout vocabulary: which sections exist, and what each one is.

Every section used to be a bare string repeated across seven parallel
structures -- the reading order, the always-on skeleton, the facet groups, the
blocks a reader counts, the display caps, the blind-spot floors, and the keys
inside the fit scorer. Nothing tied them together, so a rename or an addition
meant editing seven places and a missed one failed quietly rather than loudly:
a section with no cap silently inherits the request's, one in no block is
rendered but uncounted (or counted and never rendered, which is how the
methodology page came to claim seven blocks over a six-block page), and one
with no scorer is excluded from every page without a word.

One table instead. `Section` is the vocabulary, `SectionSpec` holds everything
the page needs to know about one of them, and every structure below is derived
from `SECTION_SPECS`. Adding a section is one entry; `fit.py` refuses to import
if that entry has no scorer.

The enum *values* are contract, not labels: the API serves them as
`Section.key` and `apps/web/app/pages/index.vue` matches on them by name. A
heading can be reworded freely; a value cannot change without the frontend
changing with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

__all__ = [
    "FACETS",
    "FRONTPAGE_STORY_CAP",
    "LANGUAGES",
    "LIFTED_SECTIONS",
    "PAGE_BLOCKS",
    "SECTIONS",
    "SECTION_CAPS",
    "SECTION_FLOORS",
    "SECTION_SPECS",
    "SKELETON",
    "Block",
    "Section",
    "SectionSpec",
    "active_sections",
    "spec_of",
]


class Section(StrEnum):
    """The sections, in the order they appear in the page's vocabulary.

    Declaration order is reading order, and it is also the tie-break whenever
    two sections want the same story equally: placement is decided by the fit
    scores, but where those are level the page's own order decides rather than
    a hash.
    """

    TOP = "top"
    FOR_THE_LEFT = "for_the_left"
    FOR_THE_RIGHT = "for_the_right"
    UNIQUE_PERSPECTIVE = "unique_perspective"
    #: Debate stories only (docs/decisions/0012): opinion pieces from several
    #: newsrooms on one subject, no event. Replaced `most_contested`, which
    #: ranked event stories by fög lean spread; the spread stays a flag on the
    #: story page, the section became this one.
    OPINIONS = "opinions"
    ALL_THREE_LANGUAGES = "all_three_languages"
    REGION_DE = "region_de"
    REGION_FR = "region_fr"
    REGION_IT = "region_it"
    LATEST = "latest"


class Block(StrEnum):
    """How the sections group into the blocks a reader actually counts.

    Declaration order is render order, and it is deliberately not the section
    order above: the two blind spots render side by side rather than stacked
    (docs/product.md 8.2b -- "level with each other they are the comparison this
    product exists to make"), and the four language sections share one tinted
    ground. So ten sections show as six blocks, which is the number the
    methodology page states.
    """

    LEAD = "lead"
    VOICES = "voices"
    BLIND_SPOTS = "blind_spots"
    OPINIONS = "opinions"
    LANGUAGES = "languages"
    LATEST = "latest"


@dataclass(frozen=True, slots=True)
class SectionSpec:
    """One section, and everything any part of the product needs to know about it.

    Holding the presentation fields here rather than beside the router is what
    makes "a new section is one entry" true end to end: `layout` and
    `rated_claim` lived in the API as two more frozensets of bare strings, so a
    section added to the vocabulary rendered as a carousel and claimed nothing,
    both by omission.
    """

    key: Section
    #: Stories the row shows before "alle anzeigen". The request's `per_section`
    #: can lower this, never raise it.
    cap: int
    block: Block
    #: Sections outside the skeleton. The skeleton is the product thesis -- the
    #: hero, the two blind spots, the single voice and the catch-all -- and every
    #: facet renders beside it every day (owner, 2026-09-10, reverting the
    #: one-facet-per-day rotation): a section appearing one day in three hid
    #: stories that fitted it perfectly, and a French- or Italian-only story
    #: fell through to `latest` on any day its facet was not drawn, which is the
    #: front page working against the cross-language differentiator
    #: (docs/product.md 1.1, 1.4).
    facet: bool = False
    #: Stories the section is guaranteed whenever that many qualify within
    #: reach (owner, 2026-09-02, for the blind spots). A floor, not a quota: a
    #: zero fit stays a hard exclusion, so a corpus without two qualifying
    #: stories leaves the floor unmet rather than the heading false.
    #:
    #: The floor is also the only way a story older than the daily window
    #: reaches the page (`selection.floor_shortfall`, docs/decisions/0037), so
    #: every section whose pool refills more slowly than daily has one: the
    #: blind spots, the single voices, and the debates, which are dated by
    #: their first piece and up to two weeks old the day they form.
    floor: int = 0
    #: Horizontal rows scroll with arrows; the vertical ones paginate. Editorial
    #: rather than technical -- a blind-spot row is meant to be scanned, the
    #: newest list to be read down.
    layout: Literal["carousel", "list"] = "carousel"
    #: Whether the heading rests on a fög rating, so the UI can say how many
    #: rated newsrooms the claim covers instead of implying completeness.
    rated_claim: bool = False
    #: Whether a story with commentary labelled «Einordnung» moves up this row
    #: (`scoring.commentary_lift`, docs/decisions/0029). Off where the row's
    #: order is what the row says. «Neueste» is newest first, and a lifted
    #: older story above a newer one would make the heading false. A region
    #: row ranks by the region's share of the coverage, which is how it shows
    #: what that region reads that the others do not. Lifted, Russia's move
    #: against Nestlé (6 of its 7 newsrooms German-language) passed six
    #: stories only German-language newsrooms carried, on the production page
    #: of 2026-10-03.
    lifted: bool = True


#: The one table. Order is `Section` order, which is reading order.
SECTION_SPECS: tuple[SectionSpec, ...] = (
    SectionSpec(Section.TOP, cap=6, block=Block.LEAD),
    SectionSpec(
        Section.FOR_THE_LEFT,
        cap=3,
        block=Block.BLIND_SPOTS,
        floor=2,
        layout="list",
        rated_claim=True,
    ),
    SectionSpec(
        Section.FOR_THE_RIGHT,
        cap=3,
        block=Block.BLIND_SPOTS,
        floor=2,
        layout="list",
        rated_claim=True,
    ),
    SectionSpec(Section.UNIQUE_PERSPECTIVE, cap=4, block=Block.VOICES, floor=2),
    SectionSpec(Section.OPINIONS, cap=4, block=Block.OPINIONS, floor=2),
    SectionSpec(Section.ALL_THREE_LANGUAGES, cap=3, block=Block.LANGUAGES, facet=True),
    SectionSpec(Section.REGION_DE, cap=2, block=Block.LANGUAGES, facet=True, lifted=False),
    SectionSpec(Section.REGION_FR, cap=2, block=Block.LANGUAGES, facet=True, lifted=False),
    SectionSpec(Section.REGION_IT, cap=2, block=Block.LANGUAGES, facet=True, lifted=False),
    SectionSpec(Section.LATEST, cap=12, block=Block.LATEST, layout="list", lifted=False),
)

_BY_KEY: dict[Section, SectionSpec] = {spec.key: spec for spec in SECTION_SPECS}

_undeclared = [section for section in Section if section not in _BY_KEY]
if _undeclared:
    # Loud at import rather than empty at render: a section in the vocabulary
    # with no row in the table would be placed into and then never displayed.
    raise RuntimeError(f"sections with no spec: {_undeclared}")


def spec_of(key: str) -> SectionSpec:
    """The table row for one section. Raises rather than guessing a default."""
    return _BY_KEY[Section(key)]


def _grouped(specs: tuple[SectionSpec, ...]) -> tuple[tuple[str, ...], ...]:
    """Those specs as blocks, blocks in render order, sections in reading order."""
    return tuple(
        tuple(spec.key for spec in specs if spec.block is block)
        for block in Block
        if any(spec.block is block for spec in specs)
    )


def _ints(field: str, *, drop_zero: bool = False) -> dict[str, int]:
    """One integer column of the table, keyed by section.

    Typed on `str` rather than `Section` so every existing caller and test can
    go on asking with a plain string: a `StrEnum` member hashes and compares as
    its own value, so the two are the same key.
    """
    out: dict[str, int] = {}
    for spec in SECTION_SPECS:
        value: int = getattr(spec, field)
        if value or not drop_zero:
            out[spec.key] = value
    return out


#: Sections in reading order. Order no longer decides placement -- the fit
#: scores do -- but it still decides the order the API serves them in and the
#: tie-break when two sections score a story equally.
SECTIONS: tuple[str, ...] = tuple(spec.key for spec in SECTION_SPECS)

#: The sections every page carries whatever else happens: the product thesis.
#: The hero and the broad stories are why a reader comes, the two blind spots
#: are the claim no competitor makes, a single voice and the debates are the
#: pieces the event ranking would otherwise never show, and `latest` is the
#: catch-all that guarantees placement.
SKELETON: tuple[str, ...] = tuple(spec.key for spec in SECTION_SPECS if not spec.facet)

#: The facet blocks. All of them render every day; `FACETS` stays a list of
#: groups rather than folding into `SKELETON` because the language group is one
#: block on one tinted ground in the frontend, and `len(FACETS)` still means
#: "how many facet blocks".
FACETS: tuple[tuple[str, ...], ...] = _grouped(tuple(s for s in SECTION_SPECS if s.facet))

#: The blocks a reader counts, in render order.
#: `apps/web/app/pages/index.vue` renders exactly this.
PAGE_BLOCKS: tuple[tuple[str, ...], ...] = _grouped(SECTION_SPECS)

#: Stories each section shows by default, bounded by ``FRONTPAGE_STORY_CAP``.
#: Twelve for `latest` lets the catch-all absorb a facet section with no
#: qualifying stories that day instead of shortening the page.
SECTION_CAPS: dict[str, int] = _ints("cap")

#: The blind spots are the section this product is named for, so each side has
#: a minimum rather than only a maximum. Sections without one are absent, which
#: is what lets `enforce_floors` read "a floored section" off the mapping.
SECTION_FLOORS: dict[str, int] = _ints("floor", drop_zero=True)

#: Rows whose order a story's commentary may change.
LIFTED_SECTIONS: frozenset[str] = frozenset(spec.key for spec in SECTION_SPECS if spec.lifted)

#: The homepage is deliberately finite, but should take more than one quick
#: scroll. Derived from the caps rather than pinned beside them, because the two
#: numbers only ever meant one thing -- the page holds what its rows can show,
#: plus the hero -- and pinning it separately is how a new section would be
#: selected for and then have nowhere to go.
FRONTPAGE_STORY_CAP: int = sum(SECTION_CAPS.values()) + 1

#: The language regions, read off the region sections rather than restated, so
#: that adding a fourth region is the same one entry as any other section.
LANGUAGES: tuple[str, ...] = tuple(
    spec.key.removeprefix("region_") for spec in SECTION_SPECS if spec.key.startswith("region_")
)


def active_sections() -> tuple[str, ...]:
    """The sections every page renders: the skeleton plus every facet.

    Used to rotate one facet per calendar day; reverted (owner, 2026-09-10) so
    the page's structure never changes -- see `SectionSpec.facet`. Kept as a
    function rather than collapsed into `SECTIONS` because "what renders today"
    and "what exists" are different questions, and the callers that ask the
    first one should not have to be rewritten if the answer ever narrows again.
    """
    return SECTIONS
