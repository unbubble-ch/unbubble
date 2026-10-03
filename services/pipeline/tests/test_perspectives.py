"""Perspective cards: one call per newsroom over all its pieces, none for a question answered."""

import re
import uuid
from types import SimpleNamespace
from typing import Any

from unbubble_core.enums import AnalysisScope, Language
from unbubble_core.llm.client import CallResult
from unbubble_core.llm.schemas import ArticlePerspective, PerspectiveParagraph
from unbubble_pipeline.synthesis import perspectives
from unbubble_pipeline.synthesis.policy import PerspectiveRequest, PromptSet, offered_terms
from unbubble_pipeline.synthesis.prompting import pieces_for_card, pieces_with_framing

TEXT = (
    "Die NZZ stellt die Kosten in den Vordergrund und lässt die Gegner erst am Ende zu Wort kommen."
)


class _Policy:
    """The prompt is the entry's title, so two entries ask the same question iff titles match."""

    def perspective_request(self, slug: str, entries: list[dict[str, Any]], language: Language):  # type: ignore[no-untyped-def]
        return PerspectiveRequest(
            user=f"{slug}: {entries[0]['title']}", scope=AnalysisScope.FULL_TEXT
        )


class _Client:
    def __init__(self) -> None:
        self.calls = 0

    def structured(self, **_kwargs: Any) -> tuple[ArticlePerspective, CallResult]:
        self.calls += 1
        return ArticlePerspective(text=TEXT, quote=None), CallResult(model="openai/test")


def _story(previous_cards: list[dict[str, Any]], prompt_version: str = "p1") -> SimpleNamespace:
    earlier = SimpleNamespace(
        language=Language.DE,
        prompt_version=prompt_version,
        version=1,
        sections={"perspectives": previous_cards},
    )
    return SimpleNamespace(id=uuid.uuid4(), slug="story", syntheses=[earlier])


def _snapshot(nzz_title: str = "Kosten im Vordergrund") -> dict[str, Any]:
    return {
        "outlets": {
            "nzz": [{"title": nzz_title, "is_commentary": False}],
            "blick": [{"title": "Blick berichtet", "is_commentary": False}],
        }
    }


def test_a_card_whose_question_is_unchanged_is_copied_not_asked(  # type: ignore[no-untyped-def]
    fake_session, settings
) -> None:
    digest = PerspectiveRequest(
        user="nzz: Kosten im Vordergrund", scope=AnalysisScope.FULL_TEXT
    ).digest
    story = _story(
        [
            {
                "outlet_slug": "nzz",
                "text": TEXT,
                "quote": None,
                "is_commentary": False,
                "pieces_read": 1,
                "input_digest": digest,
            }
        ]
    )
    client = _Client()
    reused: list = []

    cards = perspectives.perspectives_for(
        fake_session(),
        story,  # type: ignore[arg-type]
        _snapshot(),
        Language.DE,
        client,  # type: ignore[arg-type]
        settings(llm_concurrency=1),
        _Policy(),  # type: ignore[arg-type]
        prompt_version="p1",
        reused=reused,
    )

    assert client.calls == 1, "Blick had no earlier card; NZZ's was copied"
    assert [c.outlet_slug for c in reused] == ["nzz"]
    assert {c.outlet_slug for c in cards} == {"nzz", "blick"}
    assert all(c.input_digest for c in cards), "fresh cards carry their digest for the next time"


def test_a_changed_article_or_prompt_asks_again(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    digest = PerspectiveRequest(
        user="nzz: Kosten im Vordergrund", scope=AnalysisScope.FULL_TEXT
    ).digest
    old_card = {
        "outlet_slug": "nzz",
        "text": TEXT,
        "quote": None,
        "is_commentary": False,
        "pieces_read": 1,
        "input_digest": digest,
    }

    client = _Client()
    perspectives.perspectives_for(
        fake_session(),
        _story([old_card]),
        _snapshot("Neuer Titel"),
        Language.DE,  # type: ignore[arg-type]
        client,
        settings(llm_concurrency=1),
        _Policy(),
        prompt_version="p1",  # type: ignore[arg-type]
    )
    assert client.calls == 2, "the NZZ article changed, so its question did"

    client = _Client()
    perspectives.perspectives_for(
        fake_session(),
        _story([old_card], prompt_version="p0"),
        _snapshot(),
        Language.DE,  # type: ignore[arg-type]
        client,
        settings(llm_concurrency=1),
        _Policy(),
        prompt_version="p1",  # type: ignore[arg-type]
    )
    assert client.calls == 2, "an earlier prompt version's card is not this prompt's answer"


def test_cards_without_a_digest_are_never_reused(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    client = _Client()
    perspectives.perspectives_for(
        fake_session(),
        _story([{"outlet_slug": "nzz", "text": TEXT, "quote": None, "is_commentary": False}]),  # type: ignore[arg-type]
        _snapshot(),
        Language.DE,
        client,
        settings(llm_concurrency=1),
        _Policy(),
        prompt_version="p1",  # type: ignore[arg-type]
    )
    assert client.calls == 2


def test_a_card_longer_than_the_cap_is_a_validation_error_not_a_truncation() -> None:
    """The cap lives in the validator, which the constrained decoder never sees:
    exceeding it names the length and earns a corrective retry, where a schema
    `maxLength` made the model write to the byte and stop mid-word."""
    import pytest

    from unbubble_core.llm.schemas import PERSPECTIVE_MAX_CHARS

    long_text = ("Der Artikel nennt die beschlossenen Massnahmen und ihre Folgen. " * 20).strip()
    assert len(long_text) > PERSPECTIVE_MAX_CHARS
    with pytest.raises(ValueError, match="write 2 to 3 sentences"):
        ArticlePerspective(text=long_text, quote=None)
    assert "maxLength" not in str(ArticlePerspective.model_json_schema())


class _QuotingClient:
    """Quotes a word the article never verified, then complies when told."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.histories: list[list[dict[str, str]] | None] = []

    def structured(self, **kwargs: Any) -> tuple[ArticlePerspective, CallResult]:
        self.prompts.append(kwargs["user"])
        self.histories.append(kwargs.get("history"))
        if len(self.prompts) == 1:
            text = "Der Artikel nennt die Vorlage «unbezahlbar» und zitiert nur die Gegner."
        else:
            text = "Der Artikel spricht von einer «Zumutung» (Zumutung) und zitiert nur die Gegner."
        return ArticlePerspective(text=text, quote=None), CallResult(model="openai/test")


def test_a_card_quoting_an_unverified_word_is_asked_again(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    """A card attributes wording to one newsroom, so its quotation marks are held
    to that article's verified terms, with one corrective retry."""
    snapshot = {
        "outlets": {
            "nzz": [
                {
                    "title": "Kosten",
                    "is_commentary": False,
                    "extraction": {"framing": {"terms": [{"text": "Zumutung"}]}},
                }
            ]
        }
    }
    client = _QuotingClient()
    cards = perspectives.perspectives_for(
        fake_session(),
        _story([]),  # type: ignore[arg-type]
        snapshot,
        Language.DE,
        client,  # type: ignore[arg-type]
        settings(llm_concurrency=1),
        _Policy(),  # type: ignore[arg-type]
    )
    assert len(client.prompts) == 2
    # The same question, then the rejected card and what was wrong with it.
    assert client.prompts[1] == client.prompts[0] and client.histories[0] is None
    answer, correction = client.histories[1] or []
    assert answer["role"] == "assistant" and "«unbezahlbar»" in answer["content"]
    assert correction["role"] == "user" and "«unbezahlbar»" in correction["content"]
    assert "<failure>" in correction["content"]
    assert [c.text for c in cards] == [
        "Der Artikel spricht von einer «Zumutung» (Zumutung) und zitiert nur die Gegner."
    ]


class _StubbornClient:
    def __init__(self) -> None:
        self.calls = 0

    def structured(self, **_kwargs: Any) -> tuple[ArticlePerspective, CallResult]:
        self.calls += 1
        text = (
            "Der Artikel spricht von einer «Zumutung» für die Pendler. "
            "Er nennt die Vorlage «völlig unbezahlbar und falsch». "
            "Er zitiert nur die Gegner."
        )
        return ArticlePerspective(text=text, quote=None), CallResult(model="openai/test")


def test_a_card_that_quotes_loses_the_sentence_without_a_retry(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    snapshot = {
        "outlets": {
            "nzz": [
                {
                    "title": "Kosten",
                    "is_commentary": False,
                    "extraction": {"framing": {"terms": [{"text": "Zumutung"}]}},
                }
            ]
        }
    }
    client = _StubbornClient()
    cards = perspectives.perspectives_for(
        fake_session(),
        _story([]),  # type: ignore[arg-type]
        snapshot,
        Language.DE,
        client,  # type: ignore[arg-type]
        settings(llm_concurrency=1),
        _Policy(),  # type: ignore[arg-type]
    )
    assert client.calls == 1, "deleting the sentence costs nothing; a retry rarely fixes it"
    assert [c.text for c in cards] == [
        "Der Artikel spricht von einer «Zumutung» für die Pendler. Er zitiert nur die Gegner."
    ]


class _OpeningQuoteClient:
    """Quotes an unproved word in its opening sentence, then complies."""

    def __init__(self) -> None:
        self.calls = 0

    def structured(self, **_kwargs: Any) -> tuple[ArticlePerspective, CallResult]:
        self.calls += 1
        if self.calls == 1:
            text = (
                "Die NZZ nennt die Vorlage «unbezahlbar». Der Bericht zitiert nur die Gegner. "
                "Der Kommentar spricht von einer «Zumutung»."
            )
        else:
            text = (
                "Die NZZ stellt die Kosten der Vorlage voran. Der Bericht zitiert nur die "
                "Gegner. Der Kommentar spricht von einer «Zumutung»."
            )
        return ArticlePerspective(text=text, quote=None), CallResult(model="openai/test")


def test_a_card_that_would_lose_its_opening_is_asked_again(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    """Stripping the first sentence leaves a card that starts mid-argument."""
    snapshot = {
        "outlets": {
            "nzz": [
                {
                    "title": "Kosten",
                    "is_commentary": False,
                    "extraction": {"framing": {"terms": [{"text": "Zumutung"}]}},
                }
            ]
        }
    }
    client = _OpeningQuoteClient()
    cards = perspectives.perspectives_for(
        fake_session(),
        _story([]),  # type: ignore[arg-type]
        snapshot,
        Language.DE,
        client,  # type: ignore[arg-type]
        settings(llm_concurrency=1),
        _Policy(),  # type: ignore[arg-type]
    )
    assert client.calls == 2
    assert cards[0].text.startswith("Die NZZ stellt die Kosten")


def test_a_card_from_before_pieces_read_is_never_reused(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    """Such a card was written from one article, and the question now is all of them."""
    digest = PerspectiveRequest(
        user="nzz: Kosten im Vordergrund", scope=AnalysisScope.FULL_TEXT
    ).digest
    single = {"outlet_slug": "nzz", "text": TEXT, "quote": None, "input_digest": digest}
    client = _Client()
    perspectives.perspectives_for(
        fake_session(),
        _story([single]),  # type: ignore[arg-type]
        _snapshot(),
        Language.DE,
        client,  # type: ignore[arg-type]
        settings(llm_concurrency=1),
        _Policy(),  # type: ignore[arg-type]
        prompt_version="p1",
    )
    assert client.calls == 2


def _piece(
    title: str,
    *,
    language: str = "de",
    commentary: bool = False,
    scope: str = "full_text",
    framing: bool = True,
    quote: str | None = None,
) -> dict[str, Any]:
    return {
        "title": title,
        "language": language,
        "is_commentary": commentary,
        "profile": {"outlet": "NZZ"},
        "extraction": {
            "framing": (
                {
                    "findings": [{"lens": "sourcing", "observation": f"{title}: Behörden zuerst"}],
                    "terms": [],
                    "limits": "",
                }
                if framing
                else None
            ),
            "framing_scope": scope if framing else None,
            "notable_quote": quote,
        },
    }


def test_the_request_shows_every_piece_labelled_and_counts_what_it_showed() -> None:
    entries = [
        _piece("Bericht eins"),
        _piece("Rapport deux", language="fr", scope="public_preview"),
        _piece("Kommentar", commentary=True),
        _piece("Ohne Befunde", framing=False),
    ]
    request = PromptSet().perspective_request("nzz", entries, Language.DE)
    assert request is not None
    assert request.pieces == 3, "a piece without findings gives the card nothing to rest on"
    assert not request.commentary_only
    assert request.scope == AnalysisScope.FULL_TEXT, "the fullest basis among the pieces"
    tags = re.findall(r"<piece [^>]*>", request.user)
    assert len(tags) == 3
    assert 'kind="report" scope="public_preview" language="fr"' in tags[1]
    assert 'kind="commentary"' in tags[2]
    for title in ("Bericht eins", "Rapport deux", "Kommentar"):
        assert f"<headline>{title}</headline>" in request.user
    assert "Ohne Befunde" not in request.user


def test_a_piece_added_to_the_newsroom_is_a_new_question() -> None:
    prompts = PromptSet()
    one = prompts.perspective_request("nzz", [_piece("Bericht eins")], Language.DE)
    two = prompts.perspective_request(
        "nzz", [_piece("Bericht eins"), _piece("Kommentar", commentary=True)], Language.DE
    )
    assert one is not None and two is not None
    assert (one.pieces, two.pieces) == (1, 2)
    assert one.digest != two.digest
    # The same pieces in another order are the same question.
    again = prompts.perspective_request(
        "nzz", [_piece("Kommentar", commentary=True), _piece("Bericht eins")], Language.DE
    )
    assert again is not None and again.digest == two.digest


def test_a_card_from_commentary_alone_says_so() -> None:
    request = PromptSet().perspective_request(
        "woz", [_piece("Meinung", commentary=True)], Language.DE
    )
    assert request is not None and request.commentary_only


class _QuoteClient:
    def __init__(self, quote: str | None) -> None:
        self.quote = quote

    def structured(self, **_kwargs: Any) -> tuple[ArticlePerspective, CallResult]:
        return ArticlePerspective(text=TEXT, quote=self.quote), CallResult(model="openai/test")


def _card(quote: str | None, fake_session, settings) -> PerspectiveParagraph:  # type: ignore[no-untyped-def]
    snapshot = {
        "outlets": {
            "nzz": [
                _piece("Bericht", quote="Der Bund hat zu lange gezögert."),
                _piece("Rapport", language="fr", quote="La Confédération a trop attendu."),
                _piece("Kommentar", commentary=True),
            ]
        }
    }
    cards = perspectives.perspectives_for(
        fake_session(),
        _story([]),  # type: ignore[arg-type]
        snapshot,
        Language.DE,
        _QuoteClient(quote),  # type: ignore[arg-type]
        settings(llm_concurrency=1),
        PromptSet(),
    )
    assert len(cards) == 1, "one card per newsroom, its commentary included"
    return cards[0]


def test_the_card_records_what_it_read(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    card = _card(None, fake_session, settings)
    assert card.pieces_read == 3
    assert not card.is_commentary
    assert card.input_digest


def test_a_quote_carries_the_language_of_the_piece_it_is_from(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    card = _card("La Confédération a trop attendu.", fake_session, settings)
    assert card.quote == "La Confédération a trop attendu."
    assert card.quote_language == Language.FR


def test_a_quote_no_single_piece_carries_is_dropped(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    # Each half is verbatim in one piece; together they are nobody's sentence.
    card = _card(
        "Der Bund hat zu lange gezögert. La Confédération a trop attendu.", fake_session, settings
    )
    assert card.quote is None and card.quote_language is None
    assert card.text == TEXT, "the card stands without its quote"


def _with_terms(piece: dict[str, Any], *terms: str) -> dict[str, Any]:
    piece["extraction"]["framing"]["terms"] = [{"text": t, "voice": "narrator"} for t in terms]
    return piece


def test_a_card_is_offered_two_terms_however_many_pieces_carry_them() -> None:
    """Two may be quoted, and a card shown eighteen quoted five."""
    pieces = [
        _with_terms(_piece("Bericht eins"), "Kahlschlag", "Zumutung"),
        _with_terms(_piece("Bericht zwei"), "Teuerungsschock"),
        _with_terms(_piece("Kommentar", commentary=True), "Leichtgewicht", "Machtkartell"),
    ]
    offered = offered_terms(pieces_with_framing(pieces))
    # Reports first in `pieces_with_framing`'s order, then the commentary.
    assert [[t["text"] for t in chosen] for chosen in offered] == [
        ["Kahlschlag"],
        [],
        ["Leichtgewicht"],
    ]
    request = PromptSet().perspective_request("nzz", pieces, Language.DE)
    assert request is not None
    assert "Teuerungsschock" not in request.user and "Machtkartell" not in request.user


def test_a_single_piece_keeps_both_its_terms() -> None:
    pieces = [_with_terms(_piece("Bericht"), "Kahlschlag", "Zumutung")]
    assert [len(chosen) for chosen in offered_terms(pieces)] == [2]


def _dated(piece: dict[str, Any], day: int) -> dict[str, Any]:
    piece["published_at"] = f"2026-10-{day:02d}T08:00:00+00:00"
    return piece


def test_a_large_newsroom_is_read_commentary_first_then_its_fullest_newest_reports() -> None:
    entries = [
        _dated(_piece("Kommentar alt", commentary=True), 1),
        _dated(_piece("Kommentar neu", commentary=True), 3),
        *(_dated(_piece(f"Vorschau {d}", scope="public_preview"), d) for d in range(1, 9)),
        *(_dated(_piece(f"Volltext {d}"), d) for d in range(1, 6)),
    ]
    chosen = {e["title"] for e in pieces_for_card(entries, 8)}
    assert chosen == {
        "Kommentar alt",
        "Kommentar neu",
        *(f"Volltext {d}" for d in range(1, 6)),
        "Vorschau 8",
    }


def test_more_commentary_than_the_cap_keeps_the_newest() -> None:
    entries = [_dated(_piece(f"Kommentar {d}", commentary=True), d) for d in range(1, 11)]
    chosen = {e["title"] for e in pieces_for_card(entries, 8)}
    assert chosen == {f"Kommentar {d}" for d in range(3, 11)}


def test_the_cap_is_what_the_card_reads_and_reports(fake_session, settings) -> None:  # type: ignore[no-untyped-def]
    entries = [_dated(_piece(f"Bericht {d}"), d) for d in range(1, 12)]
    cards = perspectives.perspectives_for(
        fake_session(),
        _story([]),  # type: ignore[arg-type]
        {"outlets": {"nzz": entries}},
        Language.DE,
        _QuoteClient(None),  # type: ignore[arg-type]
        settings(llm_concurrency=1, perspective_max_pieces=8),
        PromptSet(),
    )
    assert cards[0].pieces_read == 8
