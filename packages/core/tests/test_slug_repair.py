from __future__ import annotations

from unbubble_core.llm.validation import repair_outlet_slug

KNOWN = [
    "blick",
    "blick-romandie",
    "tages-anzeiger",
    "watson",
    "watson-romandie",
    "srf-news",
    "nzz",
]


def test_normalisation_alone_fixes_case_and_spacing() -> None:
    assert repair_outlet_slug(" Blick Romandie", KNOWN) == "blick-romandie"
    assert repair_outlet_slug("Tages_Anzeiger", KNOWN) == "tages-anzeiger"


def test_a_unique_near_miss_is_repaired() -> None:
    assert repair_outlet_slug("blic", KNOWN) == "blick"
    assert repair_outlet_slug("blic-romandie", KNOWN) == "blick-romandie"
    assert repair_outlet_slug("tagggnes-anzeiger", KNOWN) == "tages-anzeiger"


def test_two_newsrooms_in_one_field_stay_unknown() -> None:
    assert repair_outlet_slug("watson-blick", KNOWN) is None


def test_far_or_ambiguous_ids_stay_unknown() -> None:
    assert repair_outlet_slug("weltwoche", KNOWN) is None
    assert repair_outlet_slug("nz", KNOWN) is None  # too short to guess
