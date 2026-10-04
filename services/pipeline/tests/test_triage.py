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


def test_an_entry_that_concludes_no_problem_does_not_block() -> None:
    """503 of 13076 blocking entries in one production week ended in «kein
    Problem»; each one raised a story the reviewer had in fact passed."""
    from unbubble_pipeline.synthesis.triage import concludes_no_problem

    verdict = _v(
        de=[
            Issue(
                severity="block",
                text="Die Aussage stammt aus dem Extrakt von Le Courrier; kein Problem.",
            ),
            Issue(severity="block", text="Die Perspektive nennt eine Zahl ohne Beleg."),
        ],
        fr=[Issue(severity="block", text="La formulation est correcte et zulässig.")],
    )
    assert verdict.blocking() == {"de": ["Die Perspektive nennt eine Zahl ohne Beleg."]}
    assert not verdict.approve
    assert concludes_no_problem("Die Formulierung «nur Deutschschweiz» ist korrekt.")
    # A real finding that merely mentions a correct part is kept.
    assert not concludes_no_problem(
        "Der Titel ist korrekt, aber die Zahl im Text fehlt im Extrakt."
    )


def test_an_entry_that_cancels_itself_in_so_many_words_does_not_block() -> None:
    """Re-reviewed on 2026-09-15 with the prompt that forbids the shape: eight
    blocks still conceded the sentence matched the list and objected to what it
    «suggeriert». None was a finding. The closing-clause rule missed them
    because the concession sat mid-text."""
    from unbubble_pipeline.synthesis.triage import concludes_no_problem

    assert concludes_no_problem(
        "Die Aussage widerspricht der Liste nicht, ist aber als Abdeckungsaussage korrekt; "
        "kein Eintrag."
    )
    assert concludes_no_problem(
        "Die Abdeckungsliste nennt dort tatsächlich keine – das ist korrekt und kein Problem. "
        "Der Eintrag betrifft vielmehr die Formulierung «keine Redaktion geliefert»."
    )
    assert concludes_no_problem(
        "Die Liste nennt keine linke Redaktion, daher ist die Aussage korrekt und darf nicht "
        "beanstandet werden."
    )
    # A concession that introduces a real objection is kept: «zulässig» mid-text
    # is not one of the phrases that only ever mean "no finding".
    assert not concludes_no_problem(
        "Aus der Deutschschweiz liegt keine Redaktion vor – das ist zulässig. Allerdings "
        "fehlt die Perspektive zu RTS Info, obwohl RTS mit Volltext in der Liste steht."
    )


def test_the_reviewer_files_at_most_six_entries_per_language() -> None:
    """The verdict that hit the token bound on 2026-09-15 had filed dozens; the
    prompt asks for the most important first, and the schema keeps those."""
    from unbubble_pipeline.synthesis.triage import MAX_ISSUES_PER_LANGUAGE, Issue, LanguageVerdict

    verdict = LanguageVerdict(issues=[Issue(severity="note", text=f"Punkt {i}") for i in range(20)])
    assert len(verdict.issues) == MAX_ISSUES_PER_LANGUAGE == 6
    assert verdict.issues[0].text == "Punkt 0"


def test_the_reviewer_reads_the_insight_and_may_quote_from_it() -> None:
    """`output_md` is the card a person reads and never held «Was auffällt», so
    the reviewer was handed everything but the flagship paragraph, and a block
    quoting an insight sentence was demoted for quoting text it "had not seen"."""
    from types import SimpleNamespace

    from unbubble_pipeline.synthesis.triage import (
        Issue,
        LanguageVerdict,
        ReviewVerdict,
        reviewed_text,
    )

    draft = SimpleNamespace(
        output_md="# Titel\n\n## Worum es geht\n\nFakten.",
        sections={"insight": "Die NZZ verdichtet den Wunsch zu einer Tatsache."},
    )
    text = reviewed_text(draft)  # type: ignore[arg-type]
    assert "## Was auffällt" in text and "verdichtet den Wunsch" in text

    verdict = ReviewVerdict(
        de=LanguageVerdict(
            issues=[
                Issue(
                    severity="block",
                    text="Der Extrakt nennt es einen Wunsch.",
                    sentence="Die NZZ verdichtet den Wunsch zu einer Tatsache.",
                )
            ]
        ),
        summary="Ein Problem.",
    )
    assert not verdict.grounded({"de": text}).approve
    assert verdict.grounded({"de": draft.output_md}).approve, "the old haystack lost it"


def _mechanical_draft(insight: str, *cards: str) -> SimpleNamespace:
    return SimpleNamespace(
        language="de",
        sections={
            "insight": insight,
            "perspectives": [{"outlet_slug": f"o{i}", "text": t} for i, t in enumerate(cards)],
        },
    )


def test_a_slip_the_reviewer_let_through_raises_the_story() -> None:
    """The prompts forbid these and the reviewer approves them anyway; the
    sentence check files them as blocks, so the revision step answers them."""
    from unbubble_pipeline.synthesis.triage import MECHANICAL_PREFIX, with_mechanical

    draft = _mechanical_draft(
        "Die NZZ rückt die Delegation in den Mittelpunkt.",
        "Drei Texte setzen andere Schwerpunkte. Der Ton bleibt nüchtern.",
    )
    verdict = with_mechanical(_v(de=[], fr=[], it=[]), {"de": draft})  # type: ignore[dict-item]
    assert not verdict.approve
    assert verdict.de is not None
    (issue,) = verdict.de.issues
    assert issue.severity == "block"
    assert issue.text.startswith(MECHANICAL_PREFIX)
    assert issue.sentence == "Drei Texte setzen andere Schwerpunkte."


def test_a_sentence_the_reviewer_already_blocked_is_not_objected_to_twice() -> None:
    from unbubble_pipeline.synthesis.triage import with_mechanical

    sentence = "Blick Romandie bleibt in seinen Teasern knapp und alarmistisch."
    reviewer = Issue(severity="block", text="Wertung in eigener Stimme.", sentence=sentence)
    verdict = with_mechanical(_v(de=[reviewer]), {"de": _mechanical_draft(sentence)})  # type: ignore[dict-item]
    assert verdict.de is not None and verdict.de.issues == [reviewer]


def test_mechanical_blocks_are_not_cut_by_the_reviewers_cap() -> None:
    """The cap stops a model filling a list; a regex finding is not that."""
    from unbubble_pipeline.synthesis.triage import MAX_ISSUES_PER_LANGUAGE, with_mechanical

    full = [Issue(severity="note", text=f"Punkt {i}") for i in range(MAX_ISSUES_PER_LANGUAGE)]
    draft = _mechanical_draft("In allen vier Berichten fehlt die Stimme der Betroffenen.")
    verdict = with_mechanical(_v(de=full), {"de": draft})  # type: ignore[dict-item]
    assert verdict.de is not None
    assert len(verdict.de.issues) == MAX_ISSUES_PER_LANGUAGE + 1
    assert not verdict.approve


def test_a_scope_remark_is_objected_to_in_a_card_but_not_in_the_insight() -> None:
    from unbubble_pipeline.synthesis.triage import mechanical_issues

    remark = "Die Vorschau nennt keine Quelle."
    draft = _mechanical_draft(
        f"Die NZZ bleibt knapp. {remark}", f"Der Bericht bleibt knapp. {remark}"
    )
    assert [i.sentence for i in mechanical_issues(draft)] == [remark]  # type: ignore[arg-type]
    (only,) = mechanical_issues(_mechanical_draft("", remark))  # type: ignore[arg-type]
    assert only.sentence == remark
    assert mechanical_issues(_mechanical_draft(remark)) == []  # type: ignore[arg-type]


def test_a_clean_draft_leaves_the_verdict_untouched() -> None:
    from unbubble_pipeline.synthesis.triage import with_mechanical

    verdict = _v(de=[], fr=[], it=[])
    draft = _mechanical_draft("Die NZZ rückt die Delegation in den Mittelpunkt.")
    assert with_mechanical(verdict, {"de": draft}) is verdict  # type: ignore[dict-item]


def test_the_reviewer_sees_the_framing_findings_and_the_text_basis() -> None:
    """The cards are written from the framing findings; a reviewer shown only the
    key claims called them invented 2350 times in one week. The reviewer now
    reads the writer's own rendering, from a snapshot as older code froze it."""
    from xml.etree import ElementTree

    from unbubble_pipeline.synthesis.triage import _extracts_block

    rendered = _extracts_block(
        {
            "outlets": {
                "nzz": [
                    {
                        "outlet_name": "NZZ",
                        "language": "de",
                        "lean_bucket": "right",
                        "is_commentary": False,
                        "title": "Titel",
                        "extraction": {
                            "key_claims": ["A"],
                            "framing": {"narrator": "nennt die Massnahme unumgänglich"},
                            "input": {"scope": "teaser_or_title"},
                        },
                    }
                ]
            }
        }
    )
    source = ElementTree.fromstring(rendered).find(".//source")
    assert source is not None
    assert source.find("analysis_basis").get("scope") == "teaser_or_title"  # type: ignore[union-attr]
    assert "unumgänglich" in source.findtext("framing_observations", "")
