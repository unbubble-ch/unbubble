"""Guardrails on generated syntheses (CLAUDE.md 7.3)."""

import pytest

from unbubble_core.enums import Language
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis, SynthesisClaim
from unbubble_core.llm.validation import validate_synthesis

#: Keyed by outlet slug: a quote must be found in the extract of the outlet it
#: is attributed to, not merely somewhere in the pooled sources.
SOURCES = {
    "nzz": "Die Vorlage kostet den Bund jährlich rund zwei Milliarden Franken.",
    "le-temps": "Cette réforme engage la Suisse dans un bras de fer avec Bruxelles.",
}


def make(**overrides: object) -> StorySynthesis:
    payload: dict[str, object] = {
        "language": Language.DE,
        "headline": "Parlament verabschiedet die Vorlage",
        "shared_facts": (
            "Das Parlament hat die Vorlage verabschiedet, und die Kosten sind umstritten."
        ),
        "perspectives": [
            PerspectiveParagraph(
                outlet_slug="nzz",
                text="Die NZZ rahmt die Vorlage als Kostenfrage.",
                quote="Die Vorlage kostet den Bund jährlich rund zwei Milliarden Franken.",
            ),
            PerspectiveParagraph(
                outlet_slug="le-temps",
                text="Le Temps stellt die Europapolitik ins Zentrum.",
                quote=None,
            ),
        ],
        "blind_spots": "Aus der italienischsprachigen Schweiz liegt keine Berichterstattung vor.",
        "claims": [],
    }
    payload.update(overrides)
    return StorySynthesis(**payload)  # type: ignore[arg-type]


def validate(synthesis: StorySynthesis, **kwargs: object):  # type: ignore[no-untyped-def]
    defaults = {
        "requested_language": Language.DE,
        "sources": SOURCES,
    }
    defaults.update(kwargs)
    return validate_synthesis(synthesis, **defaults)  # type: ignore[arg-type]


def test_clean_synthesis_passes() -> None:
    assert validate(make()).ok


def test_hallucinated_outlet_is_rejected() -> None:
    """The worst possible failure mode: "Blick schreibt..." about an article
    Blick never wrote."""
    synthesis = make(
        perspectives=[
            PerspectiveParagraph(outlet_slug="blick", text="Blick schreibt …", quote=None)
        ]
    )
    report = validate(synthesis)
    assert not report.ok
    assert any("blick" in error for error in report.errors)


def test_a_quote_moved_between_outlets_is_rejected() -> None:
    """Apertus did this on the first live run: it attributed an RTS quote, in
    French, to SRF. The quote was real, just not that outlet's."""
    synthesis = make(
        perspectives=[
            PerspectiveParagraph(
                outlet_slug="nzz",
                text="…",
                quote="Cette réforme engage la Suisse dans un bras de fer avec Bruxelles.",
            )
        ]
    )
    report = validate(synthesis)
    assert not report.ok
    assert any("actually belongs to 'le-temps'" in error for error in report.errors)


def test_invented_quote_is_rejected() -> None:
    synthesis = make(
        perspectives=[
            PerspectiveParagraph(outlet_slug="nzz", text="…", quote="Ein Satz, der nirgends steht.")
        ]
    )
    report = validate(synthesis)
    assert not report.ok
    assert any("not found in its own extract" in error for error in report.errors)


def test_overlong_quote_is_rejected() -> None:
    long_quote = " ".join(["wort"] * 30)
    report = validate(
        make(perspectives=[PerspectiveParagraph(outlet_slug="nzz", text="…", quote=long_quote)]),
        sources={**SOURCES, "nzz": SOURCES["nzz"] + " " + long_quote},
    )
    assert not report.ok
    assert any("exceeds 25 words" in error for error in report.errors)


def test_wrong_output_language_is_rejected() -> None:
    report = validate(make(), requested_language=Language.FR)
    assert not report.ok
    assert any("language" in error for error in report.errors)


def test_empty_blind_spots_is_rejected() -> None:
    """The blind-spots section is what makes this unbubble, not an aggregator."""
    report = validate(make(blind_spots="   "))
    assert not report.ok
    assert any("blind_spots" in error for error in report.errors)


def test_typographic_quotes_still_match() -> None:
    """Models normalise punctuation; the guardrail must not fail on that."""
    report = validate(
        make(
            perspectives=[
                PerspectiveParagraph(
                    outlet_slug="nzz",
                    text="…",
                    quote="„Die Vorlage kostet den Bund jährlich rund zwei Milliarden Franken.“",
                )
            ]
        )
    )
    assert report.ok, report.errors


def test_two_quotes_from_one_newsroom_is_rejected() -> None:
    report = validate(
        make(
            claims=[
                SynthesisClaim(
                    claim="Kosten",
                    outlet_slugs=["nzz"],
                    quote="Die Vorlage kostet den Bund jährlich rund zwei Milliarden Franken.",
                    quote_outlet_slug="nzz",
                )
            ]
        )
    )
    assert not report.ok
    assert any("more than one quote" in error for error in report.errors)


#: The guardrails now check that the text is written in the declared language,
#: so each case needs real text in that language rather than German throughout.
IN_LANGUAGE = {
    Language.DE: (
        "Parlament verabschiedet die Vorlage",
        "Das Parlament hat die Vorlage verabschiedet, und die Kosten sind umstritten.",
    ),
    Language.FR: (
        "Le Parlement adopte le projet de loi",
        "Le Parlement a adopté le projet et les coûts sont contestés par les partis.",
    ),
    Language.IT: (
        "Il Parlamento approva il progetto di legge",
        "Il Parlamento ha approvato il progetto e i costi sono contestati dai partiti.",
    ),
}


@pytest.mark.parametrize("language", list(Language))
def test_every_language_is_accepted(language: Language) -> None:
    headline, body = IN_LANGUAGE[language]
    report = validate(
        make(
            language=language,
            headline=headline,
            shared_facts=body,
            blind_spots=body,
            perspectives=[
                PerspectiveParagraph(outlet_slug="nzz", text=body, quote=None),
            ],
        ),
        requested_language=language,
    )
    assert report.ok, report.errors


#: Real German text naming the Romandie as uncovered, for the region checks
#: below. Kept separate from IN_LANGUAGE because these tests need the phrase
#: to survive validation's own language check.
ROMANDIE_BLIND_SPOT_DE = "Aus der Romandie liegt keine Berichterstattung vor."


def test_a_false_zero_coverage_claim_is_rejected() -> None:
    """The bug this check exists for: RTS Info covered the story, and the
    synthesis said the Romandie had no coverage at all."""
    synthesis = make(blind_spots=ROMANDIE_BLIND_SPOT_DE)
    report = validate(synthesis, covered_languages={"de", "fr"})
    assert not report.ok
    assert any("no coverage from 'fr'" in error for error in report.errors)


def test_the_same_claim_passes_when_the_region_truly_has_no_coverage() -> None:
    """Without covered_languages including 'fr', the claim is true and must
    not be flagged -- the check only fires on a contradiction."""
    synthesis = make(blind_spots=ROMANDIE_BLIND_SPOT_DE)
    report = validate(synthesis, covered_languages={"de"})
    assert report.ok, report.errors


def test_thin_coverage_is_not_treated_as_a_false_claim() -> None:
    """Saying a region was covered only thinly is a legitimate blind spot, not
    a false "zero" claim, even when that region is in covered_languages."""
    synthesis = make(blind_spots="Aus der Romandie liegt nur duenne Berichterstattung vor.")
    report = validate(synthesis, covered_languages={"de", "fr"})
    assert report.ok, report.errors


def test_zero_coverage_claim_about_an_uncovered_region_is_fine() -> None:
    """Only the *actually covered* regions are checked against; a true blind
    spot must still be sayable."""
    synthesis = make(
        blind_spots="Aus der italienischsprachigen Schweiz liegt keine Berichterstattung vor."
    )
    report = validate(synthesis, covered_languages={"de", "fr"})
    assert report.ok, report.errors
