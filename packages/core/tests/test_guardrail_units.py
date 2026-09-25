"""Unit tests for the individual guardrails, below the `validate_synthesis` seam.

`test_synthesis_guardrails.py` exercises the whole pass, which is the right
level for "does a bad synthesis get rejected". These tests sit one level down
and pin the pieces that pass is assembled from, so a change to one check fails
here with its own name on it rather than as one of forty end-to-end cases.
"""

from __future__ import annotations

from typing import ClassVar

import pytest

from unbubble_core.enums import Language
from unbubble_core.llm.guardrails import insight, leans, outlets, quotes, regions, report, text
from unbubble_core.llm.guardrails.terms import (
    strip_unverified_terms,
    unglossed_terms,
    unverified_terms,
)
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis, SynthesisClaim


def _synthesis(*, insight: str) -> StorySynthesis:
    """The smallest synthesis a check can be pointed at."""
    return StorySynthesis(
        language=Language.DE,
        headline="Bundesrat lehnt Vorlage ab",
        insight=insight,
        shared_facts="Der Bundesrat hat die Vorlage abgelehnt.",
        perspectives=[],
        blind_spots="",
        claims=[],
    )


class TestSentenceEnd:
    """One sentence-end rule, and the lean stripper has to share it.

    The rule existed twice under one name, and the second definition shadowed
    the first for every caller. What the two disagreed about is exactly what
    matters to the lean checks: whether a full stop followed by a lowercase
    word ends a sentence. It does not -- that is an abbreviation -- and the
    lean-claim window says so inline, so the stripper that removes the offending
    sentence has to say it too or the two work on different sentences.
    """

    def test_a_capital_after_the_stop_starts_a_new_sentence(self) -> None:
        assert text.SENTENCE_END.split("Er kam. Sie ging.") == ["Er kam.", "Sie ging."]

    def test_an_abbreviation_does_not_end_a_sentence(self) -> None:
        assert text.SENTENCE_END.split("Vieles, z.B. die Kosten, bleibt offen.") == [
            "Vieles, z.B. die Kosten, bleibt offen."
        ]

    def test_the_stripper_keeps_a_sentence_the_detector_cleared(self) -> None:
        """The two must agree on where the offending sentence begins and ends.

        A stripper that split more eagerly than the detector's window would
        delete text the detector never objected to; one that split less eagerly
        would find nothing to delete and leave the false claim standing. The
        second sentence here opens with a newsroom the first sentence's claim
        does not reach, so nothing may be removed.
        """
        names = {"weltwoche": "Weltwoche", "srf-news": "SRF News"}
        measured = {"weltwoche": "right", "srf-news": "centre"}
        prose = (
            "Die als rechts eingestufte Weltwoche warnt vor der EU. "
            "SRF News meldet die Zahlen nuechtern."
        )
        assert leans.misstated_leans(prose, Language.DE, names, measured) == []
        stripped = leans.strip_lean_claims(
            _synthesis(insight=prose),
            language=Language.DE,
            covering_outlets=names,
            outlet_leans=measured,
        )
        assert stripped.insight == prose


class TestNormalise:
    """Folding is what lets a quote survive the trip through a model.

    A quotation copied out of an extract comes back with whichever apostrophe or
    guillemet the model prefers, so the needle and the haystack have to be
    spelled the same way before they are compared at all.
    """

    @pytest.mark.parametrize("variant", ["l'annee", "l‘annee", "l’annee", "l′annee"])
    def test_every_apostrophe_folds_together(self, variant: str) -> None:
        assert text.normalise(variant) == "l'annee"

    @pytest.mark.parametrize("variant", ['"oui"', "«oui»", "„oui“", "”oui”"])
    def test_every_quotation_mark_folds_together(self, variant: str) -> None:
        assert text.normalise(variant) == '"oui"'

    def test_case_and_runs_of_whitespace_collapse(self) -> None:
        assert text.normalise("  Der   BUNDESRAT\n lehnt  ab ") == "der bundesrat lehnt ab"


class TestPlaceholders:
    def test_a_field_name_in_brackets_is_a_placeholder(self) -> None:
        assert text.unfilled_placeholders("Die Entscheidung fiel am [Datum].") == ["[Datum]"]

    def test_editorial_brackets_are_not(self) -> None:
        assert text.unfilled_placeholders("er sagte [sic] das Gegenteil") == []
        assert text.unfilled_placeholders("«sie [die Initiative] sei nicht nötig»") == []


class TestOutletDetection:
    """Detection is lenient where it grants credit and strict where it convicts."""

    def test_the_short_form_a_fluent_writer_uses_counts_as_naming(self) -> None:
        assert outlets.mentions_outlet("srf und rts berichten", "srf-news", "SRF News")
        assert outlets.mentions_outlet("die weltwoche warnt", "weltwoche", "Die Weltwoche")

    def test_a_generic_word_alone_names_nobody(self) -> None:
        """Otherwise every sentence containing "News" names three broadcasters."""
        assert not outlets.mentions_outlet("die news des tages", "srf-news", "SRF News")

    def test_an_outlet_whose_name_is_an_ordinary_word_is_never_convicted(self) -> None:
        """ "Blick" is German for glance, and German capitalises every noun, so a
        match on it is evidence of nothing -- which is why the prose check skips
        it rather than pretending the capital letter disambiguates."""
        assert not outlets.names_outlet("ein blick auf die zahlen", "Blick")
        assert not outlets.names_outlet("in der demokratischen republik kongo", "Republik")
        assert outlets.names_outlet("die weltwoche schreibt", "Weltwoche")


class TestQuotes:
    def _synthesis(self, slug: str, quote: str) -> StorySynthesis:
        return StorySynthesis(
            language=Language.DE,
            headline="Bundesrat lehnt Vorlage ab",
            insight="",
            shared_facts="Der Bundesrat hat die Vorlage abgelehnt.",
            perspectives=[
                PerspectiveParagraph(
                    outlet_slug=slug,
                    text="Der Artikel nennt die Massnahmen. Er beschreibt ihre Folgen.",
                    quote=quote,
                )
            ],
            blind_spots="Keine",
            claims=[],
        )

    #: Keyed by outlet, because that is the whole point: a quote has to be found
    #: in the extract of the newsroom it is attributed to, not in the pool.
    SOURCES: ClassVar[dict[str, str]] = {
        "srf-news": "srf news meldet: die zahlen stimmen.",
        "rts-info": "rts dit: c'est fini.",
    }

    def test_a_quote_moved_between_newsrooms_is_named_as_moved(self) -> None:
        """The failure this check exists for: a real sentence, attributed to the
        wrong newsroom, reads more authoritative than an invented one."""
        problems = quotes.quote_problems(
            self._synthesis("srf-news", "c'est fini"), sources=self.SOURCES
        )
        assert problems == ["quote attributed to 'srf-news' actually belongs to 'rts-info'"]

    def test_a_quote_nobody_wrote_is_named_as_absent(self) -> None:
        problems = quotes.quote_problems(
            self._synthesis("srf-news", "die Zahlen sind falsch"), sources=self.SOURCES
        )
        assert problems == ["quote from 'srf-news' not found in its own extract"]

    def test_a_quote_present_in_its_own_extract_passes(self) -> None:
        assert (
            quotes.quote_problems(
                self._synthesis("srf-news", "die Zahlen stimmen"), sources=self.SOURCES
            )
            == []
        )

    def test_an_unknown_slug_is_left_to_the_unknown_outlet_check(self) -> None:
        """Reporting it here too would charge one fault twice, in two buckets
        with different costs."""
        assert (
            quotes.quote_problems(self._synthesis("erfunden", "irgendwas"), sources=self.SOURCES)
            == []
        )

    def test_an_overlong_quote_is_rejected_on_length_alone(self) -> None:
        long_quote = " ".join(["wort"] * 30)
        problems = quotes.quote_problems(
            self._synthesis("srf-news", long_quote), sources=self.SOURCES
        )
        assert "quote from 'srf-news' exceeds 25 words" in problems

    def test_one_quote_per_newsroom(self) -> None:
        synthesis = StorySynthesis(
            language=Language.DE,
            headline="Bundesrat lehnt Vorlage ab",
            insight="",
            shared_facts="Der Bundesrat hat die Vorlage abgelehnt.",
            perspectives=[
                PerspectiveParagraph(
                    outlet_slug="srf-news",
                    text="Der Artikel nennt die Massnahmen. Er beschreibt ihre Folgen.",
                    quote="die Zahlen stimmen",
                )
            ],
            blind_spots="Keine",
            claims=[
                SynthesisClaim(
                    claim="Die Zahlen sind unbestritten.",
                    outlet_slugs=["srf-news"],
                    quote="die Zahlen stimmen",
                    quote_outlet_slug="srf-news",
                )
            ],
        )
        assert "more than one quote attributed to 'srf-news'" in quotes.quote_problems(
            synthesis, sources=self.SOURCES
        )


class TestRegions:
    """A blind spot is the one claim on the page a reader can disprove by looking up."""

    def test_a_negated_noun_of_existence_beside_the_region_is_a_blind_spot_claim(self) -> None:
        assert regions.claims_zero_coverage(
            "keine berichterstattung aus der romandie", Language.DE, "fr"
        )

    def test_the_universal_phrasing_asserts_the_opposite(self) -> None:
        """ "Keine Sprachregion ist ohne Berichterstattung" says every region
        reported. Rejecting it punished the most accurate sentence available,
        which teaches a reviewer to ignore the guardrail."""
        assert not regions.claims_zero_coverage(
            "keine sprachregion ist ohne berichterstattung, auch die romandie nicht",
            Language.DE,
            "fr",
        )

    def test_a_claim_about_content_is_not_a_claim_about_coverage(self) -> None:
        assert not regions.claims_zero_coverage(
            "aus der romandie nennt keine redaktion die kosten", Language.DE, "fr"
        )

    def test_only_regions_that_actually_covered_the_story_can_be_contradicted(self) -> None:
        prose = "keine berichterstattung aus der romandie"
        assert regions.false_blind_spots(prose, Language.DE, ["fr"])
        # A region nobody covered makes the same sentence true, so it stands.
        assert regions.false_blind_spots(prose, Language.DE, ["de", "it"]) == []


class TestInsightQuality:
    def test_a_quotation_mark_disqualifies_the_insight(self) -> None:
        """A quote there carries no slug, so nothing downstream can check who
        said it -- and it sits in the most prominent text on the page."""
        assert unverified_terms('Die NZZ nennt es "Unsinn".', {})
        assert unverified_terms("Die NZZ nennt es «Unsinn».", {})
        assert not unverified_terms("Die NZZ nennt die Vorlage unsinnig.", {})

    def test_naming_fewer_than_two_newsrooms_is_a_complaint(self) -> None:
        covering = {"srf-news": "SRF News", "weltwoche": "Weltwoche", "nzz": "NZZ"}
        assert insight.undernamed_newsrooms("Die Redaktionen betonen die Kosten.", covering)
        assert insight.undernamed_newsrooms("SRF News betont die Kosten.", covering)
        assert (
            insight.undernamed_newsrooms("SRF News und die Weltwoche betonen die Kosten.", covering)
            is None
        )

    def test_a_story_with_one_covering_newsroom_cannot_name_two(self) -> None:
        """A bar nothing can clear is an exclusion, not a standard."""
        assert (
            insight.undernamed_newsrooms("Die Redaktion betont die Kosten.", {"nzz": "NZZ"}) is None
        )


class TestReport:
    def test_shape_of_folds_the_literals_that_make_one_cause_look_like_hundreds(self) -> None:
        assert report.shape_of("quote from 'srf-news' not found in its own extract") == (
            "quote from X not found in its own extract"
        )

    def test_buckets_names_every_list_a_caller_can_read(self) -> None:
        """The quality report and the methodology page iterate these names, so a
        bucket added without them would be invisible to both."""
        fields = report.ValidationReport().as_dict()
        assert set(report.BUCKETS) <= set(fields)

    def test_a_quote_failure_does_not_buy_a_retry(self) -> None:
        """Routing quote failures into the retry set took the retry rate from
        30% to 100% of quote-affected syntheses, to buy another attempt at a
        garnish the fallback simply drops."""
        r = report.ValidationReport()
        r.fail_quote("quote from 'srf-news' not found in its own extract")
        assert r.ok
        assert r.drop_quotes
        assert not r.wants_retry


class TestQuotedTerms:
    TERMS: ClassVar = {"le-courrier": ["belle"], "nzz": ["Chaos", "Diktat", "Zumutung"]}
    COVERING: ClassVar = {"le-courrier": "Le Courrier", "nzz": "NZZ"}

    def test_every_quotation_convention_is_read(self) -> None:
        for sentence in (
            "Die NZZ nennt es «Unsinn».",
            "Die NZZ nennt es „Unsinn“.",  # the German convention under test
            "Die NZZ nennt es “Unsinn”.",
            'Die NZZ nennt es "Unsinn".',
            "Die NZZ nennt es ‹Unsinn›.",
        ):
            assert unverified_terms(sentence, self.TERMS, self.COVERING), sentence

    def test_french_spacing_and_case_do_not_matter(self) -> None:
        assert not unverified_terms("Le Courrier parle d'une décision « Belle ».", self.TERMS)

    def test_an_unpaired_mark_is_a_problem(self) -> None:
        assert unverified_terms("Die NZZ spricht von «Chaos und Streit.", self.TERMS)

    def test_a_third_term_from_one_newsroom_is_too_many(self) -> None:
        problems = unverified_terms(
            "Die NZZ spricht von «Chaos», «Diktat» und «Zumutung».", self.TERMS, self.COVERING
        )
        assert problems == ["3 terms quoted from 'nzz'; at most 2 per newsroom"]

    def test_the_same_term_twice_counts_once(self) -> None:
        assert not unverified_terms(
            "Die NZZ spricht von «Chaos». Die NZZ wiederholt «Chaos».", self.TERMS, self.COVERING
        )

    def test_a_card_needs_no_name_beside_its_term(self) -> None:
        """A card is about one newsroom by construction, so the caller omits `covering`."""
        assert not unverified_terms("Der Artikel nennt den Entscheid «belle» (schön).", self.TERMS)

    def test_the_strip_keeps_proved_sentences_and_drops_the_rest(self) -> None:
        prose = (
            "Die NZZ spricht von «Chaos». Die NZZ nennt es «Unsinn». "
            "Die NZZ schreibt «Diktat» und «Zumutung». Die NZZ bleibt sachlich."
        )
        # The third sentence would take the NZZ over its cap, so it goes too.
        assert strip_unverified_terms(
            prose, {"nzz": ["Chaos", "Diktat", "Zumutung"]}, self.COVERING
        ) == ("Die NZZ spricht von «Chaos». Die NZZ bleibt sachlich.")

    def test_a_foreign_term_needs_its_meaning_and_a_native_one_does_not(self) -> None:
        languages = {"belle": "fr", "zumutung": "de"}
        assert unglossed_terms("Le Courrier nennt es «belle» (schön).", languages, "de") == []
        assert unglossed_terms("Le Courrier nennt es «belle».", languages, "de")
        assert unglossed_terms("Die NZZ spricht von «Zumutung».", languages, "de") == []

    def test_a_term_written_without_its_accents_is_still_the_term(self) -> None:
        terms = {"rts-info": ["gestion différenciée des risques"]}
        assert not unverified_terms("RTS Info parle de «gestion differenciee des risques».", terms)
