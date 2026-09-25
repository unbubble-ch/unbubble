"""Perspective cards: one call per newsroom, and none for a question already answered."""

import uuid
from types import SimpleNamespace
from typing import Any

from unbubble_core.enums import AnalysisScope, Language
from unbubble_core.llm.client import CallResult
from unbubble_core.llm.schemas import ArticlePerspective
from unbubble_pipeline.synthesis import perspectives
from unbubble_pipeline.synthesis.policy import PerspectiveRequest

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

    def structured(self, **kwargs: Any) -> tuple[ArticlePerspective, CallResult]:
        self.prompts.append(kwargs["user"])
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
    assert "«unbezahlbar»" in client.prompts[1] and "<correction>" in client.prompts[1]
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
