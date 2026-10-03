"""The front-page distribution: every story once, sections evenly, fits honoured."""

import uuid

from unbubble_core.frontpage import (
    FACETS,
    LIFTED_SECTIONS,
    SECTION_CAPS,
    SKELETON,
    Placement,
    by_section,
    distribute,
    fill_capacities,
    lift,
    loads,
    unplaced,
)

SECTIONS = ("for_the_left", "opinions", "top", "latest")


def _ids(n: int) -> list[uuid.UUID]:
    # Fixed ids so a tie-break bug shows as a stable failure rather than a flake.
    return [uuid.UUID(int=i) for i in range(1, n + 1)]


def test_every_story_is_placed_exactly_once() -> None:
    ids = _ids(12)
    fits = {i: {"top": 0.5, "latest": 0.4} for i in ids}
    placed = distribute(fits, sections=SECTIONS)
    assert by_section(placed).keys() == set(ids)
    assert not unplaced(fits, placed)


def test_a_zero_is_an_exclusion_not_a_low_score() -> None:
    """A story the left *did* cover must never appear under "the left is not
    covering this", however empty that section is. Zero has to be a hard
    boundary or the section's own claim becomes false."""
    ids = _ids(4)
    fits = {i: {"for_the_left": 0.0, "latest": 0.3} for i in ids}
    placed = distribute(fits, sections=SECTIONS)
    assert placed["for_the_left"] == []
    assert len(placed["latest"]) == 4


def test_sections_fill_evenly_when_fits_allow() -> None:
    """The whole point of least-loaded-first: with everything fitting
    everywhere, twelve stories across four sections is three each, not twelve in
    whichever section came first."""
    ids = _ids(12)
    fits = {i: dict.fromkeys(SECTIONS, 0.5) for i in ids}
    placed = distribute(fits, sections=SECTIONS)
    assert sorted(loads(placed).values()) == [3, 3, 3, 3]


def test_rare_sections_are_not_starved() -> None:
    """A blind spot is rare by construction, and emptiness-first is what saves
    it without a special case: a section at zero is picked before a generic one
    at three, so its two candidates reach it rather than being absorbed by
    whichever generic section happened to be emptier."""
    ids = _ids(10)
    fits = {i: {"top": 0.6, "latest": 0.5} for i in ids}
    # Only two stories are blind spots at all.
    fits[ids[0]]["for_the_left"] = 0.9
    fits[ids[1]]["for_the_left"] = 0.8
    placed = distribute(fits, sections=SECTIONS)
    assert [p.story_id for p in placed["for_the_left"]] == [ids[0], ids[1]]


def test_a_story_lands_where_it_fits_best_when_that_is_free() -> None:
    ids = _ids(2)
    fits = {
        ids[0]: {"top": 0.2, "latest": 0.9},
        ids[1]: {"top": 0.9, "latest": 0.2},
    }
    placed = distribute(fits, sections=SECTIONS)
    assert by_section(placed)[ids[0]] == "latest"
    assert by_section(placed)[ids[1]] == "top"


def test_within_a_section_the_best_fit_leads() -> None:
    ids = _ids(3)
    fits = {
        ids[0]: {"top": 0.3},
        ids[1]: {"top": 0.9},
        ids[2]: {"top": 0.6},
    }
    placed = distribute(fits, sections=("top",))
    assert [p.story_id for p in placed["top"]] == [ids[1], ids[2], ids[0]]


def test_the_result_does_not_depend_on_dict_order() -> None:
    """Ties are broken on the caller's ordering and then the id, never on
    iteration order -- otherwise the front page reshuffles between identical
    requests and nothing about it is reproducible."""
    ids = _ids(8)
    fits = {i: dict.fromkeys(SECTIONS, 0.5) for i in ids}
    first = distribute(fits, sections=SECTIONS)
    shuffled = {i: fits[i] for i in reversed(ids)}
    second = distribute(shuffled, sections=SECTIONS)
    assert by_section(first) == by_section(second)


def test_nothing_fits_nothing_placed() -> None:
    ids = _ids(3)
    fits = {i: dict.fromkeys(SECTIONS, 0.0) for i in ids}
    placed = distribute(fits, sections=SECTIONS)
    assert loads(placed) == dict.fromkeys(SECTIONS, 0)


def test_a_scarce_story_is_not_taken_by_a_generic_section_on_a_tie() -> None:
    """The failure the flexibility tie-break exists for, stated directly.

    Ten stories all fit "top" equally well. Two of them are also the only
    candidates for a blind-spot section. Without the tie-break, "top" takes
    whichever won the id ordering, and if that is one of the two, the blind spot
    ends up with one story instead of two -- content decided by a coin flip.
    """
    ids = _ids(10)
    fits = {i: {"top": 0.6, "latest": 0.5} for i in ids}
    for scarce in ids[:2]:
        fits[scarce]["for_the_left"] = 0.6  # deliberately *tied* with "top"
    placed = distribute(fits, sections=SECTIONS)
    assert {p.story_id for p in placed["for_the_left"]} == set(ids[:2])


def test_fit_still_beats_scarcity() -> None:
    """The tie-break must stay a tie-break. A story that is genuinely the best
    example of a section belongs there even when a rarer section also wants it;
    placing it badly to fill a niche is the failure this design replaced."""
    ids = _ids(3)
    fits = {
        ids[0]: {"top": 0.95, "for_the_left": 0.3},
        ids[1]: {"top": 0.2, "for_the_left": 0.2},
        ids[2]: {"top": 0.2, "for_the_left": 0.2},
    }
    placed = distribute(fits, sections=SECTIONS)
    assert by_section(placed)[ids[0]] == "top"


def test_an_empty_section_draws_from_a_middling_one_not_only_the_fullest() -> None:
    """Measured over the full candidate corpus, exactly one story of 229 could
    occupy `for_the_right`. Best fit placed it elsewhere, and because that
    elsewhere was not the single largest section, a rebalance that only drained
    the fullest never looked at it -- so the row stayed empty on a page carrying
    121 stories, which reads as broken because it is.
    """
    ids = _ids(9)
    fits = {i: {"top": 0.6, "latest": 0.5} for i in ids}
    # One story also fits the rare section, and sits in a section that will end
    # up middling rather than largest.
    fits[ids[0]]["for_the_left"] = 0.55
    placed = distribute(fits, sections=SECTIONS)
    assert [p.story_id for p in placed["for_the_left"]] == [ids[0]]


def test_a_section_nothing_fits_is_left_empty_rather_than_spun_on() -> None:
    """Some sections have no eligible story at all. That is not a failure state
    and must not become an infinite search."""
    ids = _ids(6)
    fits = {i: {"top": 0.6, "latest": 0.5} for i in ids}
    placed = distribute(fits, sections=SECTIONS)
    assert placed["for_the_left"] == []
    assert placed["opinions"] == []
    assert sum(len(rows) for rows in placed.values()) == len(ids)


def test_unique_perspectives_are_on_every_homepage() -> None:
    """The niche voice is a core product promise, not occasional furniture."""
    assert "unique_perspective" in SKELETON
    assert all("unique_perspective" not in facet for facet in FACETS)


def test_latest_can_absorb_an_empty_rotating_facet() -> None:
    """An empty four-card facet should make the news list longer, not the page shorter."""
    assert SECTION_CAPS["latest"] == 12


def test_hidden_overflow_fills_a_visible_vacancy() -> None:
    """A selected story should not disappear past one row's display cap while
    another truthful row still has room -- the live homepage lost five this way.
    """
    a, b, c, d = _ids(4)
    fits = {
        a: {"top": 0.9, "latest": 0.2},
        b: {"top": 0.8, "latest": 0.3},
        c: {"top": 0.7, "latest": 0.4},
        d: {"latest": 0.9},
    }
    placed = {
        "top": [
            Placement(a, "top", 0.9),
            Placement(b, "top", 0.8),
            Placement(c, "top", 0.7),
        ],
        "latest": [Placement(d, "latest", 0.9)],
    }
    filled = fill_capacities(placed, fits, {"top": 2, "latest": 3})

    assert len(filled["top"][:2]) == 2
    assert len(filled["latest"][:3]) == 2
    assert by_section(filled)[c] == "latest"
    assert set(by_section(filled)) == {a, b, c, d}


# -- section floors ----------------------------------------------------------
#
# The blind spots are the page's centrepiece (owner, 2026-09-02): each side is
# guaranteed a minimum whenever enough stories qualify. Entry stays gated by
# the hard exclusion -- a floor never makes the heading false.


def _placed(fits: dict, sections=None):
    from unbubble_core.frontpage import distribute

    return distribute(fits, sections=sections or ("for_the_left", "for_the_right", "top", "latest"))


def test_a_floor_pulls_qualifying_stories_out_of_generic_sections() -> None:
    from unbubble_core.frontpage import enforce_floors, loads

    a, b, c, d = _ids(4)
    fits = {
        # Two stories that qualify for the left blind spot but fit `top` better.
        a: {"for_the_left": 0.4, "top": 0.9, "latest": 0.1},
        b: {"for_the_left": 0.5, "top": 0.8, "latest": 0.1},
        # Filler so the generic sections are not floored sources themselves.
        c: {"top": 0.7, "latest": 0.2},
        d: {"latest": 0.3},
    }
    placed = enforce_floors(_placed(fits), fits, {"for_the_left": 2})
    assert loads(placed)["for_the_left"] == 2
    assert {p.story_id for p in placed["for_the_left"]} == {a, b}


def test_a_floor_never_admits_a_story_with_zero_fit() -> None:
    """An unmet floor is a smaller failure than a false heading: with only one
    qualifying story anywhere, the section holds one, not two."""
    from unbubble_core.frontpage import enforce_floors, loads

    a, b, c = _ids(3)
    fits = {
        a: {"for_the_left": 0.5, "latest": 0.2},
        b: {"top": 0.9, "latest": 0.1},
        c: {"latest": 0.3},
    }
    placed = enforce_floors(_placed(fits), fits, {"for_the_left": 2})
    assert loads(placed)["for_the_left"] == 1


def test_one_floor_does_not_drain_the_other_below_its_own() -> None:
    """A story qualifying for both sides cannot exist (a blind spot needs the
    other side present), but a floored section must still never be robbed
    below its floor to fill its mirror."""
    from unbubble_core.frontpage import enforce_floors, loads

    a, b, c = _ids(3)
    fits = {
        a: {"for_the_right": 0.5, "latest": 0.1},
        b: {"for_the_right": 0.4, "latest": 0.1},
        c: {"latest": 0.3},
    }
    placed = enforce_floors(_placed(fits), fits, {"for_the_left": 2, "for_the_right": 2})
    counts = loads(placed)
    assert counts["for_the_right"] == 2
    assert counts["for_the_left"] == 0


def test_the_lift_reorders_a_row_and_moves_nobody_out_of_it() -> None:
    """Only an order: membership, the zero exclusion and `score` stay as placed."""
    ids = _ids(3)
    placed = {
        "top": [Placement(ids[0], "top", 0.80), Placement(ids[1], "top", 0.72)],
        "latest": [Placement(ids[2], "latest", 0.5)],
    }

    lift(placed, {ids[1]: 1.15}, {"top"})

    assert [p.story_id for p in placed["top"]] == [ids[1], ids[0]]
    assert [p.score for p in placed["top"]] == [0.72, 0.80], "the fit is not rewritten"
    assert [p.story_id for p in placed["latest"]] == [ids[2]]


def test_the_lift_does_not_overturn_a_wider_gap() -> None:
    """A story with commentary passes a near tie, not a clearly better example."""
    ids = _ids(2)
    placed = {"top": [Placement(ids[0], "top", 0.90), Placement(ids[1], "top", 0.70)]}

    lift(placed, {ids[1]: 1.15}, {"top"})

    assert [p.story_id for p in placed["top"]] == [ids[0], ids[1]]


def test_rows_whose_order_is_their_claim_are_not_lifted() -> None:
    """«Neueste» is newest first and a region row ranks by the region's share."""
    assert "latest" not in LIFTED_SECTIONS
    assert not {"region_de", "region_fr", "region_it"} & LIFTED_SECTIONS
    assert {"top", "for_the_left", "for_the_right", "all_three_languages"} <= LIFTED_SECTIONS
