"""The triage decision is mechanical once the model has spoken: any blocking
issue in any language raises the story; notes never do."""

from __future__ import annotations

from types import SimpleNamespace

from unbubble_pipeline.synthesis.triage import (
    REVIEWER_PREFIX,
    Issue,
    LanguageVerdict,
    ReviewVerdict,
    already_triaged,
    llm_verdict,
)


def _v(**langs: list[Issue]) -> ReviewVerdict:
    return ReviewVerdict(
        summary="geprueft",
        **{code: LanguageVerdict(issues=issues) for code, issues in langs.items()},
    )


def test_notes_alone_approve() -> None:
    verdict = _v(de=[Issue(severity="note", text="etwas hoelzern")], fr=[], it=[])
    assert verdict.approve
    assert verdict.blocking() == {}


def test_one_blocking_issue_in_one_language_raises_the_story() -> None:
    verdict = _v(
        de=[], fr=[Issue(severity="block", text="RTS wird eine Position zugeschrieben")], it=[]
    )
    assert not verdict.approve
    assert verdict.blocking() == {"fr": ["RTS wird eine Position zugeschrieben"]}


def test_a_language_the_model_was_not_shown_is_not_a_problem() -> None:
    assert _v(de=[]).approve


def _draft(*reviews: tuple[str, str | None, str | None]) -> SimpleNamespace:
    return SimpleNamespace(
        reviews=[SimpleNamespace(reviewer=r, verdict=v, notes=n) for r, v, n in reviews]
    )


def test_already_triaged_needs_a_verdict_on_every_draft() -> None:
    llm = f"{REVIEWER_PREFIX}m"
    assert already_triaged(
        {"de": _draft((llm, "approve", "{}")), "fr": _draft((llm, "approve", "{}"))}
    )
    assert not already_triaged({"de": _draft((llm, "approve", "{}")), "fr": _draft()})
    # A human's row is not a triage.
    assert not already_triaged({"de": _draft(("telegram", None, "approved"))})


def test_raise_wins_over_approve_and_carries_its_notes() -> None:
    llm = f"{REVIEWER_PREFIX}m"
    drafts = {
        "de": _draft((llm, "approve", '{"summary": "ok"}')),
        "fr": _draft((llm, "raise", '{"summary": "RTS falsch", "issues": []}')),
    }
    verdict, notes = llm_verdict(drafts) or (None, {})
    assert verdict == "raise"
    assert notes["summary"] == "RTS falsch"
    assert llm_verdict({"de": _draft()}) is None
