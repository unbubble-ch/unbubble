"""The entity rule ingestion and the teaser migrations share."""

import pytest

from unbubble_core.markup import MAX_DECODE_PASSES, decode_entities


def test_decodes_a_double_escaped_entity() -> None:
    """The Le Temps teaser that one pass left reading «50&nbsp;km»."""
    assert decode_entities("Lokolama, 50&amp;nbsp;km au sud") == "Lokolama, 50\xa0km au sud"
    assert decode_entities("von&amp;#8230; Der") == "von… Der"


@pytest.mark.parametrize(
    "text",
    [
        "M&A",
        "Procter & Gamble",
        "Q&A zu Pflege und Gesundheit",
        "Brighton & Hove Albion",
        "AT&T-Aktie",
        "Kein Entity hier",
    ],
)
def test_leaves_a_literal_ampersand_alone(text: str) -> None:
    assert decode_entities(text) == text


def test_stops_after_the_bounded_number_of_passes() -> None:
    nested = "&" + "amp;" * (MAX_DECODE_PASSES + 1) + "nbsp;"
    assert decode_entities(nested) == "&amp;nbsp;"
