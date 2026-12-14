"""Guardrails on generated syntheses (docs/ARCHITECTURE.md 7.3)."""

import pytest

from unbubble_core.enums import Language
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis, SynthesisClaim
from unbubble_core.llm.validation import ValidationReport, validate_synthesis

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
        # Every synthesis has one now; an empty insight is itself flagged.
        "insight": "Die NZZ rechnet die Vorlage in Franken, Le Temps in Brüssel.",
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
        # Required now -- omitting it used to switch three guardrails off.
        "covering_outlets": {},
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
    # Caught, and the quote is dropped rather than the document. Publishing it
    # would put another newsroom's words in NZZ's mouth, which is the worst
    # thing this product can do -- but deleting it makes the document true, and
    # the framing paragraph never depended on it. Vetoing instead was 265 of 688
    # guardrail failures, the single largest cause.
    assert report.ok, "the prose is sound; only the quotation is not"
    assert report.drop_quotes
    assert any("actually belongs to 'le-temps'" in error for error in report.quote_errors)


def test_invented_quote_is_rejected() -> None:
    synthesis = make(
        perspectives=[
            PerspectiveParagraph(outlet_slug="nzz", text="…", quote="Ein Satz, der nirgends steht.")
        ]
    )
    report = validate(synthesis)
    assert report.drop_quotes
    assert any("not found in its own extract" in error for error in report.quote_errors)


def test_overlong_quote_is_rejected() -> None:
    long_quote = " ".join(["wort"] * 30)
    report = validate(
        make(perspectives=[PerspectiveParagraph(outlet_slug="nzz", text="…", quote=long_quote)]),
        sources={**SOURCES, "nzz": SOURCES["nzz"] + " " + long_quote},
    )
    assert report.drop_quotes
    assert any("exceeds 25 words" in error for error in report.quote_errors)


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
    assert report.drop_quotes
    assert any("more than one quote" in error for error in report.quote_errors)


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
    assert report.drop_blind_spots
    assert any("no coverage from 'fr'" in error for error in report.blind_spot_errors)
    # Scoped to the section: the insight and the perspectives are untouched by
    # one false sentence in "Was fehlt", and withholding them too served the
    # reader a stale synthesis instead.
    assert report.ok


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


def test_a_quotation_mark_in_the_insight_drops_the_insight() -> None:
    """The quote checks can only verify a quote that carries a slug beside it.

    A quoted sentence inside the insight prose has no attribution attached, so
    nothing can confirm who said it -- and the insight is the most prominent
    text on the page, which is the worst place for an unverifiable quote.
    Clearing the field removes the risk, so there is no reason to throw away
    the perspectives and blind spots along with it.
    """
    report = validate(make(insight="Die NZZ nennt es «ein Kostenproblem»."))
    assert report.ok, "a bad insight must not veto the whole synthesis"
    assert report.drop_insight
    assert any("quotation mark" in error for error in report.insight_errors)


def test_an_insight_without_quotes_passes() -> None:
    report = validate(
        make(
            insight=(
                "Das Parlament hat die Vorlage verabschiedet. Die NZZ stellt die Kosten "
                "in den Vordergrund, waehrend Le Temps die Europapolitik betont."
            )
        )
    )
    assert report.ok, report.errors


def test_an_outlet_named_only_in_the_insight_is_still_caught() -> None:
    """The insight names newsrooms by design, which makes it the section where
    naming an uninvolved one does the most damage."""
    report = validate(
        make(insight="Die Weltwoche beschreibt die Vorlage als Kostenfrage."),
        foreign_outlet_names=["Die Weltwoche"],
    )
    assert not report.ok
    assert any("did not cover this story" in error for error in report.errors)


#: Real blind-spots text from live runs. The first three were rejected by the
#: first version of the region check even though each says, correctly, that
#: every region was covered -- the negation belongs to "no region", not to a
#: missing one.
CORRECTLY_SAYS_EVERY_REGION_COVERED = [
    (
        Language.DE,
        "Romandie hat nur eine Redaktion (RTS), Deutschschweiz ist gut abgedeckt, "
        "italienischsprachige Schweiz hat zwei Redaktionen. Keine Sprachregion ist "
        "ohne Berichterstattung.",
    ),
    (
        Language.FR,
        "La Suisse italienne est couverte uniquement par RTS Info, tandis que la Suisse "
        "romande et la Suisse alémanique disposent de plusieurs sources ; aucune région "
        "ne manque de couverture.",
    ),
    (
        Language.IT,
        "Romandie e italianità hanno solo una redazione ciascuna, quindi la copertura è "
        "limitata; nessuna testata fornisce analisi dettagliate sui costi.",
    ),
]


@pytest.mark.parametrize(("language", "blind_spots"), CORRECTLY_SAYS_EVERY_REGION_COVERED)
def test_saying_every_region_is_covered_is_not_a_blind_spot_claim(
    language: Language, blind_spots: str
) -> None:
    """A guardrail that rejects the most accurate phrasing available is worse
    than no guardrail: it teaches you to ignore it."""
    headline, body = IN_LANGUAGE[language]
    report = validate(
        make(
            language=language,
            headline=headline,
            shared_facts=body,
            blind_spots=blind_spots,
            perspectives=[PerspectiveParagraph(outlet_slug="nzz", text=body, quote=None)],
        ),
        requested_language=language,
        covered_languages={"de", "fr", "it"},
    )
    assert report.ok, report.errors


def test_a_negation_about_content_is_not_a_coverage_claim() -> None:
    """ "No newsroom gives cost estimates" is a statement about what was
    written, not about whether a region reported at all."""
    report = validate(
        make(
            blind_spots=(
                "Aus der Romandie liegen mehrere Berichte vor, aber keine Redaktion "
                "nennt die Kosten."
            )
        ),
        covered_languages={"de", "fr"},
    )
    assert report.ok, report.errors


def test_the_known_miss_is_documented_not_accidental() -> None:
    """ "Keine Redaktion aus der Romandie hat berichtet" is a real zero-coverage
    claim that this check does not catch.

    The word "Redaktion" was removed from the coverage nouns on purpose: with
    it in, "keine Redaktion nennt die Kosten" -- a claim about content -- was
    indistinguishable from a claim about silence, and rejected correct output.
    This test exists so the trade-off is a decision on the record rather than a
    surprise to whoever reads the errors next.
    """
    report = validate(
        make(blind_spots="Keine Redaktion aus der Romandie hat darüber berichtet."),
        covered_languages={"de", "fr"},
    )
    assert report.ok, "unexpected: the check got stricter without the tests being revisited"


COVERING = {"nzz": "Neue Zürcher Zeitung", "le-temps": "Le Temps"}


def test_an_insight_that_names_no_newsroom_is_flagged_for_a_retry() -> None:
    """Its whole job is to show who framed the story which way, so "die
    deutschsprachigen Redaktionen betonen die politische Dimension" earns
    another attempt -- but it is not *false*, and deleting it left the page
    with no analysis at all, which is a worse answer than a general one."""
    report = validate(
        make(
            insight=(
                "Das Parlament hat die Vorlage verabschiedet. Die deutschsprachigen "
                "Redaktionen betonen die Kosten, die uebrigen die Europapolitik."
            )
        ),
        covering_outlets=COVERING,
    )
    assert report.ok, "a weak insight must not veto the whole synthesis"
    assert not report.drop_insight, "a nameless insight is weak, not false; keep it"
    assert report.wants_retry
    assert any("covering newsrooms" in warning for warning in report.insight_warnings)


def test_an_insight_naming_two_newsrooms_passes() -> None:
    report = validate(
        make(
            insight=(
                "Das Parlament hat die Vorlage verabschiedet. Die Neue Zürcher Zeitung "
                "stellt die Kosten in den Vordergrund, Le Temps die Europapolitik."
            )
        ),
        covering_outlets=COVERING,
    )
    assert report.ok, report.errors


def test_naming_is_not_required_of_a_single_newsroom_story() -> None:
    """With one newsroom there is no divide to attribute, so demanding two
    names would be demanding a second newsroom that does not exist."""
    report = validate(
        make(insight="Das Parlament hat die Vorlage verabschiedet."),
        covering_outlets={"nzz": "Neue Zürcher Zeitung"},
    )
    assert report.ok, report.errors


#: The short forms a model writing decent prose actually uses. Requiring the
#: exact display name rejected a live Italian synthesis that named four
#: newsrooms perfectly clearly.
NATURAL_SHORT_FORMS = {
    "rsi-news": "RSI News",
    "rts-info": "RTS Info",
    "tages-anzeiger": "Tages-Anzeiger",
    "weltwoche": "Die Weltwoche",
}


def test_natural_short_forms_count_as_naming() -> None:
    report = validate(
        make(
            insight=(
                "Ein Ex-Minister fordert Wahlen. RSI und RTS konzentrieren sich auf die "
                "Rechtslage, waehrend Tages-Anzeiger und Weltwoche die politische "
                "Konfrontation betonen."
            )
        ),
        covering_outlets=NATURAL_SHORT_FORMS,
    )
    assert report.ok, report.errors


def test_a_generic_word_alone_does_not_count_as_naming() -> None:
    """Otherwise any sentence containing "News" would count as naming SRF News,
    RTS Info and RSI News simultaneously."""
    report = validate(
        make(insight="Die News aus der Region berichten ueber die Vorlage."),
        covering_outlets={"srf-news": "SRF News", "rsi-news": "RSI News"},
    )
    assert report.wants_retry
    assert any("covering newsrooms" in warning for warning in report.insight_warnings)


def test_an_outlet_hallucinated_in_the_insight_still_vetoes_everything() -> None:
    """The split is between "not good enough" and "false". Naming a newsroom
    that never covered the story is false, so it is not survivable by dropping
    one field -- the same name may appear elsewhere in the document."""
    report = validate(
        make(insight="Die Weltwoche beschreibt die Vorlage als Kostenfrage."),
        foreign_outlet_names=["Die Weltwoche"],
        covering_outlets=COVERING,
    )
    assert not report.ok
    assert any("did not cover this story" in error for error in report.errors)


def test_slug_short_forms_count_as_naming() -> None:
    """ "SRF und RTS berichten ..." names two newsrooms. The first version of
    this check did not recognise either, because it only knew "SRF News" and
    "RTS Info" -- so it demanded names while refusing the ones a fluent writer
    uses, and cleared the insight it had just asked for."""
    report = validate(
        make(
            insight=(
                "Zwei Initiativen kommen zur Abstimmung. SRF und RTS betonen die "
                "Umfragewerte, waehrend Blick die Parteienspaltung hervorhebt."
            )
        ),
        covering_outlets={
            "srf-news": "SRF News",
            "rts-info": "RTS Info",
            "blick": "Blick",
        },
    )
    assert report.ok, report.errors
    assert not report.drop_insight, report.insight_errors


def test_a_single_section_in_the_wrong_language_is_caught() -> None:
    """A live Italian synthesis shipped with German blind spots: "Keine
    Berichterstattung aus der französischsprachigen Schweiz" rendered under
    COSA MANCA on the Italian page. The pooled language check passed it,
    because the rest of the document was Italian and the vote is a majority."""
    headline, body = IN_LANGUAGE[Language.IT]
    report = validate(
        make(
            language=Language.IT,
            headline=headline,
            shared_facts=body,
            blind_spots="Keine Berichterstattung aus der franzoesischsprachigen Schweiz.",
            perspectives=[PerspectiveParagraph(outlet_slug="nzz", text=body, quote=None)],
        ),
        requested_language=Language.IT,
    )
    # Caught, but as a section failure rather than a veto: an untranslated
    # paragraph is unreadable, not untrue, so the section is cleared and the
    # rest of the document publishes. Vetoing instead accounted for 14 of 17
    # Italian rejections under the August 2026 synthesis prompt, over a section
    # the page no longer displays -- which is how Italian readers ended up
    # served text from a long-superseded prompt.
    assert report.ok, "the document itself is sound; only one section is not"
    assert report.drop_blind_spots
    assert any("blind_spots is written in 'de'" in error for error in report.blind_spot_errors)
    assert report.wants_retry, "one retry is still worth trying before clearing it"


def test_a_wrong_language_abstract_still_vetoes() -> None:
    """`shared_facts` leads the page and cannot be cleared -- there would be
    nothing left to publish -- so this one stays a hard failure."""
    headline, body = IN_LANGUAGE[Language.IT]
    report = validate(
        make(
            language=Language.IT,
            headline=headline,
            shared_facts="Der Bundesrat rechnet fuer das kommende Jahr mit einem Ueberschuss.",
            blind_spots="",
            perspectives=[PerspectiveParagraph(outlet_slug="nzz", text=body, quote=None)],
        ),
        requested_language=Language.IT,
    )
    assert not report.ok
    assert any("shared_facts is written in 'de'" in error for error in report.errors)


def test_a_wrong_language_document_still_vetoes() -> None:
    """The "French article got German summary" case (docs/ARCHITECTURE.md 5). Clearing
    sections cannot rescue a document that is wholly in the wrong language."""
    _headline, german = IN_LANGUAGE[Language.DE]
    report = validate(
        make(
            language=Language.IT,
            headline="Grossbrand in einem Restaurant in Thusis",
            shared_facts=german,
            blind_spots=german,
            perspectives=[PerspectiveParagraph(outlet_slug="nzz", text=german, quote=None)],
        ),
        requested_language=Language.IT,
    )
    assert not report.ok


def test_dropping_quotes_removes_every_one_of_them() -> None:
    """All of them, not just the offending one.

    The guardrail knows which quote failed, but a document that misattributed
    one sentence has shown it is guessing, and the survivors passed a substring
    check rather than an authorship check.
    """
    from unbubble_pipeline.synthesis.guardrails import without_quotes

    synthesis = make(
        perspectives=[
            PerspectiveParagraph(
                outlet_slug="nzz",
                text="NZZ rahmt die Vorlage als Kostenfrage.",
                quote="Die Vorlage kostet den Bund jährlich rund zwei Milliarden Franken.",
            ),
            PerspectiveParagraph(
                outlet_slug="le-temps", text="Le Temps betont Europa.", quote=None
            ),
        ],
        claims=[
            SynthesisClaim(
                claim="Kosten",
                outlet_slugs=["nzz"],
                quote="Die Vorlage kostet den Bund jährlich rund zwei Milliarden Franken.",
                quote_outlet_slug="nzz",
            )
        ],
    )
    stripped = without_quotes(synthesis)
    assert all(p.quote is None for p in stripped.perspectives)
    assert all(c.quote is None and c.quote_outlet_slug is None for c in stripped.claims)
    # The prose is what the section is for, and it survives untouched.
    assert [p.text for p in stripped.perspectives] == [p.text for p in synthesis.perspectives]


def test_a_quote_failure_alone_does_not_buy_a_retry() -> None:
    """Cost regression caught by the quality report an hour after shipping.

    Routing quote failures out of the veto bucket also put them into
    `wants_retry`, and the retry rate jumped from 30% to 100% of quote-affected
    syntheses -- roughly doubling Stage 2 spend for another attempt at a garnish
    whose fallback is simply to omit it.
    """
    report = validate(
        make(
            perspectives=[
                PerspectiveParagraph(
                    outlet_slug="nzz", text="…", quote="Ein Satz, der nirgends steht."
                )
            ]
        )
    )
    assert report.drop_quotes
    assert not report.wants_retry


def test_an_insight_failure_still_buys_a_retry() -> None:
    """The distinction: the insight is a section a reader reads, so one more
    attempt is worth its price."""
    report = ValidationReport()
    report.fail_insight("insight named nobody")
    assert report.wants_retry


class TestPlaceholders:
    """An unfilled template slot is visibly unfinished text, not a subtle error.

    Nine *published* syntheses carried "Die Entscheidung wurde am [Datum]
    bekanntgegeben." before this check existed: the prose was read only to hunt
    for outlet names and quotes, so a bracketed blank passed every guardrail.
    Nothing in `prompts/` contains the word -- the model invented a slot it could
    not fill instead of dropping the sentence, which is precisely the failure
    mode mechanical validation exists to catch (docs/ARCHITECTURE.md 7.3).
    """

    def test_an_unfilled_placeholder_fails(self) -> None:
        from unbubble_core.llm.validation import PLACEHOLDER

        assert PLACEHOLDER.search("Die Entscheidung wurde am [Datum] bekanntgegeben.")
        assert PLACEHOLDER.search("announced on [Date]")
        assert PLACEHOLDER.search("[NAME] erklärte")

    def test_ordinary_editorial_brackets_survive(self) -> None:
        """Rejecting every bracketed span would reject good output. `[sic]` is a
        real editorial mark, and an inserted clarification inside a quotation is
        normally several words -- neither looks like a field name."""
        from unbubble_core.llm.validation import PLACEHOLDER

        assert not PLACEHOLDER.search("er sagte [sic] das Gegenteil")
        assert not PLACEHOLDER.search("«sie [die Initiative] sei nicht nötig»")


class TestStripLeanClaims:
    """A misstated lean costs the sentence, not the synthesis."""

    def _synthesis(self, insight: str):  # type: ignore[no-untyped-def]
        from unbubble_core.llm.schemas import StorySynthesis

        return StorySynthesis(
            language=Language.DE,
            headline="Bundesrat lehnt Vorlage ab",
            insight=insight,
            shared_facts="Der Bundesrat hat die Vorlage abgelehnt.",
            perspectives=[],
            blind_spots="",
            claims=[],
        )

    def test_only_the_offending_sentence_goes(self) -> None:
        from unbubble_core.llm.validation import strip_lean_claims

        text = (
            "Die als rechts eingestufte Weltwoche warnt vor der EU. "
            "Die als links eingestufte NZZ bleibt sachlich. "
            "Beide berichten über die Abstimmung."
        )
        out = strip_lean_claims(
            self._synthesis(text),
            language=Language.DE,
            covering_outlets={"weltwoche": "Weltwoche", "nzz": "NZZ"},
            outlet_leans={"weltwoche": "right", "nzz": "right"},
        )
        assert "NZZ" not in out.insight, out.insight
        assert "Weltwoche warnt" in out.insight
        assert "Beide berichten" in out.insight

    def test_clean_text_is_untouched(self) -> None:
        from unbubble_core.llm.validation import strip_lean_claims

        text = "Die als rechts eingestufte Weltwoche warnt vor der EU."
        out = strip_lean_claims(
            self._synthesis(text),
            language=Language.DE,
            covering_outlets={"weltwoche": "Weltwoche"},
            outlet_leans={"weltwoche": "right"},
        )
        assert out.insight == text

    def test_only_lean_failures_is_strict(self) -> None:
        from unbubble_core.llm.validation import ValidationReport, only_lean_failures

        r = ValidationReport()
        assert not only_lean_failures(r)
        r.fail("calls 'NZZ' links where fög measures it right")
        assert only_lean_failures(r)
        r.fail("names 'Blick', which did not cover this story")
        assert not only_lean_failures(r)


def test_a_lean_claim_stops_at_the_end_of_its_sentence() -> None:
    """The false positive of 2026-08-28: three centre titles filed as rechts
    because the window after the NZZ sentence ran into the next one."""
    from unbubble_core.enums import Language
    from unbubble_core.llm.validation import misstated_leans

    prose = (
        "Die Perspektiven reichen von der Mitte bis zur rechts gemessenen Neuen Zürcher "
        "Zeitung. In der Deutschschweiz geben SRF News, Blick und Watson den Tod in einem "
        "kurzen Nachruf wieder."
    )
    names = {
        "nzz": "Neue Zürcher Zeitung",
        "srf-news": "SRF News",
        "blick": "Blick",
        "watson": "Watson",
    }
    leans = {"nzz": "right", "srf-news": "centre", "blick": "centre", "watson": "centre"}
    assert misstated_leans(prose, Language.DE, names, leans) == []
    # The same claim inside one sentence is still caught.
    wrong = "Die rechts gemessenen Redaktionen wie SRF News und Blick berichten knapp."
    assert len(misstated_leans(wrong, Language.DE, names, leans)) == 2


def test_an_insight_that_retells_the_abstract_is_flagged() -> None:
    from unbubble_core.llm.validation import restates_abstract

    abstract = (
        "Am 23. August 2017 löste sich eine Gesteinsmasse vom Pizzo Cengalo und forderte acht "
        "Todesopfer. Neun Jahre später beginnt in Pontresina der Prozess gegen fünf Angeklagte."
    )
    retelling = (
        "Neun Jahre nach dem Bergsturz am Pizzo Cengalo, der im August 2017 acht Wanderer das "
        "Leben kostete, beginnt in Pontresina der Strafprozess gegen fünf Beschuldigte. Die NZZ "
        "stellt die Schuldfrage in den Vordergrund."
    )
    divide_first = (
        "Die NZZ stellt die Schuldfrage und die Verteidigung Giacomettis in den Vordergrund, "
        "während SRF News und der Tages-Anzeiger die juristischen Details der Anklage betonen."
    )
    assert restates_abstract(retelling, abstract) > 0.6
    assert restates_abstract(divide_first, abstract) < 0.4


def test_a_repetition_loop_fails_the_perspective_schema() -> None:
    import pydantic

    from unbubble_core.llm.schemas import ArticlePerspective, repeated_sentences

    para = (
        "Der Artikel führt mit der Urteilsmitteilung und berichtet über bedingte Freiheitsstrafen. "
        "Er nennt keine Zahlen oder Details zum Vorfall und verzichtet auf Zitate. "
    )
    assert repeated_sentences(para) == []
    looped = para + para
    assert repeated_sentences(looped)
    try:
        ArticlePerspective(text=looped, quote=None)
    except pydantic.ValidationError as exc:
        assert "repeats itself" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("a looped perspective must not validate")


def test_an_overlong_or_cut_off_perspective_fails_the_schema() -> None:
    import pydantic

    from unbubble_core.llm.schemas import ArticlePerspective

    overlong = ("Der Artikel nennt die beschlossenen Massnahmen und ihre Folgen. " * 20).strip()
    for text, expected in (
        (overlong, "write 2 to 3 sentences"),
        (
            "Der Artikel nennt die beschlossenen Massnahmen und beschreibt ihre Folgen",
            "mid-sentence",
        ),
    ):
        try:
            ArticlePerspective(text=text, quote=None)
        except pydantic.ValidationError as exc:
            assert expected in str(exc)
        else:  # pragma: no cover
            raise AssertionError("an overlong or cut-off perspective must not validate")


# -- quoted terms -------------------------------------------------------------

#: What Stage 1 proved against each article, as `prompting.quotable_terms` hands it on.
TERMS = {"nzz": ["Kostenexplosion"], "le-temps": ["bras de fer"]}
COVERING = {"nzz": "NZZ", "le-temps": "Le Temps"}


def _insight(text: str) -> ValidationReport:
    return validate(make(insight=text), covering_outlets=COVERING, quotable_terms=TERMS)


def test_a_verified_term_may_be_quoted_with_its_translation() -> None:
    """The case this exists for: a German reader told what a French word means."""
    report = _insight(
        "Le Temps spricht von einem «bras de fer» (Kräftemessen) mit Brüssel, "
        "während die NZZ von einer «Kostenexplosion» schreibt."
    )
    assert not report.insight_errors


def test_a_quoted_word_nobody_verified_clears_the_insight() -> None:
    report = _insight("Die NZZ nennt die Vorlage «unbezahlbar», Le Temps bleibt sachlich.")
    assert report.ok, "a bad insight must not veto the whole synthesis"
    assert report.drop_insight
    assert any("«unbezahlbar»" in error for error in report.insight_errors)


def test_a_real_term_moved_to_another_newsroom_is_caught() -> None:
    """The NZZ's word in a sentence about Le Temps is a moved quote."""
    report = _insight("Le Temps warnt vor einer «Kostenexplosion». Die NZZ bleibt sachlich.")
    assert any("does not name that newsroom" in error for error in report.insight_errors)


def test_a_quoted_sentence_is_not_a_term() -> None:
    report = _insight("Die NZZ schreibt, «die Vorlage kostet den Bund jährlich zwei Milliarden».")
    assert any("words" in error for error in report.insight_errors)


def test_without_verified_terms_every_quotation_mark_still_fails() -> None:
    """Syntheses built from extractions that predate the terms keep the old rule."""
    report = validate(make(insight="Die NZZ spricht von «Kostenexplosion»."))
    assert report.drop_insight


def test_an_empty_insight_is_flagged_so_it_is_retried() -> None:
    """Every insight check reads the text, so an empty one used to pass them all."""
    report = validate(make(insight=""))
    assert report.ok, "a missing insight is a weakness, not a falsehood"
    assert report.wants_retry
    assert any("empty" in w for w in report.insight_warnings)


def test_a_foreign_term_without_its_meaning_warns_without_triggering_a_retry() -> None:
    report = validate(
        make(
            insight=(
                "Le Temps spricht von einem «bras de fer» mit Brüssel, "
                "während NZZ die wirtschaftlichen Folgen betont."
            )
        ),
        covering_outlets=COVERING,
        quotable_terms=TERMS,
        term_languages={"bras de fer": "fr"},
    )
    assert not report.insight_errors and not report.drop_insight
    assert not report.wants_retry
    assert any("bras de fer" in w for w in report.insight_warnings)
