"""Revising a raised draft in the writer's own conversation."""

import uuid
from types import SimpleNamespace
from typing import Any

from unbubble_core.enums import AnalysisScope, Language
from unbubble_core.llm.client import CallResult
from unbubble_core.llm.schemas import ArticlePerspective, StorySynthesis
from unbubble_pipeline.synthesis import guardrails, revision
from unbubble_pipeline.synthesis.policy import PerspectiveRequest
from unbubble_pipeline.synthesis.triage import Issue

BODY = (
    "Der Bundesrat entscheidet im Herbst. "
    "Keine der acht Redaktionen zitiert Betroffene. Watson nennt Zahlen."
)
FLAGGED = "Keine der acht Redaktionen zitiert Betroffene."


class TestContract:
    def test_the_flagged_sentence_must_go_and_little_else(self) -> None:
        after = BODY.replace(
            FLAGGED, "In den Auszügen von SRF und Watson spricht kein Betroffener."
        )
        kept, changed = revision.within_contract(BODY, after, [FLAGGED])
        assert (kept, changed) == (True, 1)

    def test_leaving_the_flagged_sentence_in_place_is_not_a_revision(self) -> None:
        kept, _ = revision.within_contract(BODY, BODY + " Ein Satz mehr.", [FLAGGED])
        assert not kept

    def test_a_rewrite_wearing_a_revisions_name_is_discarded(self) -> None:
        after = "Alles neu. Ganz anders. Nichts wie vorher. Noch ein Satz. Und einer."
        kept, changed = revision.within_contract(BODY, after, [FLAGGED])
        assert not kept
        assert changed == 3


class _Client:
    """Answers the writer's revision, and remembers the conversation it was handed."""

    def __init__(self, body: StorySynthesis | None = None, card: str | None = None) -> None:
        self.body = body
        self.card = card
        self.calls: list[dict[str, Any]] = []

    def structured(self, **kwargs: Any) -> tuple[Any, CallResult]:
        self.calls.append(kwargs)
        result = CallResult(model="openai/test", cost_usd=0.001)
        if kwargs["schema"] is ArticlePerspective:
            return ArticlePerspective(text=self.card or "", quote=None), result
        assert self.body is not None
        return self.body, result


BLIND = "Aus der italienischsprachigen Schweiz liegt keine Redaktion vor."
CARD_KEPT = "Watson stellt die Zahl der betroffenen Haushalte im Titel als gesicherte Tatsache dar."
CARD = {
    "outlet_slug": "watson",
    "text": f"{CARD_KEPT} Der Text nennt keine Quelle.",
    "quote": None,
    "is_commentary": False,
}


def _draft(body: str, cards: list[dict[str, Any]] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        language=Language.DE,
        headline="Bundesrat entscheidet",
        sections={
            "insight": body,
            "shared_facts": "Fakten.",
            "blind_spots": BLIND,
            "perspectives": [CARD] if cards is None else cards,
        },
        claims=[],
        input_snapshot={
            "outlets": {"watson": [{"is_commentary": False, "title": "t", "outlet_name": "Watson"}]}
        },
        prompt_version="p1",
    )


def _checks() -> guardrails.Checks:
    return guardrails.Checks(
        sources={"watson": "Watson nennt Zahlen und zitiert niemanden."},
        foreign_outlet_names=[],
        covering={"watson": "Watson"},
        leans={"watson": None},
        covered_languages={"de"},
        quote_max_words=25,
    )


def _story() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        slug="bundesrat",
        kind="event",
        source_revision=1,
        story_articles=[],
        commentary=[],
    )


class _Policy:
    def synthesis_user(
        self, _kind: object, language: Language, *, coverage: str, extracts: str, earlier: str
    ) -> str:
        return f"{language.value} Deutsch\n{coverage}\n{extracts}"

    def perspective_request(self, slug: str, entries: list[dict[str, Any]], language: Language):  # type: ignore[no-untyped-def]
        return PerspectiveRequest(user=f"card prompt for {slug}", scope=AnalysisScope.FULL_TEXT)


def _quiet_prompting(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(revision.prompting, "coverage_summary", lambda _s: ("Abdeckung", {"de"}))
    monkeypatch.setattr(revision.prompting, "render_extracts", lambda _snap: "Extrakte")
    monkeypatch.setattr(revision, "prompt_set", lambda: _Policy())
    monkeypatch.setattr(revision, "system_prompt", lambda _kind: "system")


def test_the_writer_is_shown_its_draft_and_the_findings_in_its_own_conversation(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, settings
) -> None:
    _quiet_prompting(monkeypatch)
    fixed = BODY.replace(FLAGGED, "In den Auszügen von Watson spricht kein Betroffener.")
    client = _Client(
        body=StorySynthesis(
            language=Language.DE,
            headline="Bundesrat entscheidet",
            insight=fixed,
            shared_facts="Fakten.",
            blind_spots=BLIND,
        )
    )
    session = fake_session()
    draft = _draft(BODY)

    revised = revision.revise_language(
        session,
        story=_story(),  # type: ignore[arg-type]
        draft=draft,  # type: ignore[arg-type]
        issues=[Issue(severity="block", text="Blick zitiert einen Mieter.", sentence=FLAGGED)],
        checks=_checks(),
        client=client,  # type: ignore[arg-type]
        settings=settings(model_synthesis="test"),
    )

    assert revised is not None and revised.kept and revised.changed_sentences == 1
    call = client.calls[0]
    assert call["system"] == "system"
    assert call["user"].startswith("de Deutsch"), "the prompt the writer originally saw"
    history = call["history"]
    assert [turn["role"] for turn in history] == ["assistant", "user"]
    assert FLAGGED in history[0]["content"], "its own draft, as the assistant turn"
    assert FLAGGED in history[1]["content"] and "Blick zitiert" in history[1]["content"]
    stored = session.added[-1]
    assert stored.sections["insight"] == fixed
    assert stored.prompt_version == "p1", "a revision is the same prompt's next version"


def test_a_finding_inside_a_card_is_answered_in_that_cards_conversation(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, settings
) -> None:
    _quiet_prompting(monkeypatch)
    flagged = "Der Text nennt keine Quelle."
    client = _Client(card=CARD_KEPT)
    session = fake_session()
    draft = _draft(BODY)

    revised = revision.revise_language(
        session,
        story=_story(),  # type: ignore[arg-type]
        draft=draft,  # type: ignore[arg-type]
        issues=[Issue(severity="block", text="Die Quelle nennt das BFS.", sentence=flagged)],
        checks=_checks(),
        client=client,  # type: ignore[arg-type]
        settings=settings(model_synthesis="test"),
    )

    assert revised is not None and revised.cards_revised == 1
    assert len(client.calls) == 1, "the body was not touched"
    call = client.calls[0]
    assert call["schema"] is ArticlePerspective
    assert call["user"] == "card prompt for watson"
    assert flagged in call["history"][0]["content"]
    stored = session.added[-1]
    assert stored.sections["perspectives"][0]["text"] == CARD_KEPT
    assert stored.sections["insight"] == BODY


def test_a_revision_that_changes_more_than_asked_leaves_the_draft_alone(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, settings
) -> None:
    _quiet_prompting(monkeypatch)
    client = _Client(
        body=StorySynthesis(
            language=Language.DE,
            headline="Alles anders",
            insight="Alles neu. Ganz anders. Nichts wie vorher. Noch ein Satz.",
            shared_facts="Andere Fakten.",
            blind_spots=BLIND,
        )
    )
    session = fake_session()

    revised = revision.revise_language(
        session,
        story=_story(),  # type: ignore[arg-type]
        draft=_draft(BODY),  # type: ignore[arg-type]
        issues=[Issue(severity="block", text="…", sentence=FLAGGED)],
        checks=_checks(),
        client=client,  # type: ignore[arg-type]
        settings=settings(model_synthesis="test"),
    )

    assert revised is not None and not revised.kept
    assert not [row for row in session.added if hasattr(row, "output_md")], (
        "nothing persisted; the original stands"
    )


def test_an_unprovable_quotation_costs_its_sentence_not_the_insight() -> None:
    """The retry did not remove it, so the salvage does -- and only that sentence."""
    from unbubble_core.enums import Language
    from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis

    checks = guardrails.Checks(
        sources={"watson": "", "nzz": ""},
        foreign_outlet_names=[],
        covering={"watson": "Watson", "nzz": "NZZ"},
        leans={"watson": None, "nzz": None},
        covered_languages={"de"},
        quote_max_words=25,
        terms={"watson": ["Chaos"], "nzz": []},
    )
    output = StorySynthesis(
        language=Language.DE,
        headline="Der Bundesrat entscheidet über die Vorlage",
        insight=(
            "Watson spricht von «Chaos» und stellt die Folgen für Pendler voran. "
            "Die NZZ schreibt, «der Bundesrat habe die Lage völlig falsch eingeschätzt». "
            "Die NZZ bleibt dabei bei den Kosten der Vorlage."
        ),
        shared_facts="Der Bundesrat hat am Dienstag über die Vorlage entschieden.",
        blind_spots="Aus der Romandie und dem Tessin hat keine Redaktion berichtet.",
        perspectives=[
            PerspectiveParagraph(outlet_slug="watson", text="Der Artikel nennt Zahlen."),
            PerspectiveParagraph(outlet_slug="nzz", text="Der Artikel nennt die Kosten."),
        ],
        claims=[],
    )
    result = guardrails.check_and_repair(
        output=output,
        language=Language.DE,
        checks=checks,
        paragraphs=output.perspectives,
        retry=lambda _errors, _previous: None,
        story_slug="bundesrat",
    )
    assert result.output.insight == (
        "Watson spricht von «Chaos» und stellt die Folgen für Pendler voran. "
        "Die NZZ bleibt dabei bei den Kosten der Vorlage."
    )
    assert result.counts.get("quoted_sentences_stripped") == 1
    assert not result.report.insight_errors
