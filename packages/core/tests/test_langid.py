"""The DE/FR/IT detector that stops a synthesis lying about its language."""

import pytest

from unbubble_core.enums import Language
from unbubble_core.llm.langid import detect

SAMPLES = {
    Language.DE: (
        "Die Löscharbeiten dauerten bis zum Morgen, und das Treppenhaus ist "
        "eingestürzt. Fünf Personen werden noch vermisst."
    ),
    Language.FR: (
        "Les travaux d'extinction ont duré jusqu'au matin et la cage d'escalier "
        "s'est effondrée. Cinq personnes sont portées disparues."
    ),
    Language.IT: (
        "I lavori di spegnimento sono durati fino al mattino e la tromba delle "
        "scale è crollata. Cinque persone sono ancora disperse."
    ),
}


@pytest.mark.parametrize(("language", "text"), SAMPLES.items())
def test_each_language_is_recognised(language: Language, text: str) -> None:
    assert detect(text) == language


def test_the_real_failure_is_caught() -> None:
    """Apertus returned this with language declared as 'it'."""
    german = (
        "Grossbrand in einem Restaurant in Thusis mit fünf Vermissten. "
        "Die Löscharbeiten dauerten bis zum Morgen und das Treppenhaus ist eingestürzt."
    )
    assert detect(german) == Language.DE


def test_thin_evidence_yields_no_verdict() -> None:
    """Better silent than wrong: a false accusation rejects a good synthesis."""
    for text in ("Sofia", "", "Thusis GR", "Noah 2025"):
        assert detect(text) is None


def test_shared_proper_nouns_do_not_decide() -> None:
    """Swiss news shares names across all three languages by construction, so
    only function words may carry the signal."""
    assert detect("Bundesrat Cassis Thusis Graubünden SRG Travail.Suisse") is None
