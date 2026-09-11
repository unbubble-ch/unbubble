from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from unbubble_pipeline.experiments import framing_eval


def finding():
    return {
        "lens": "certainty",
        "voice": "company",
        "treatment": "neutral_attribution",
        "observation": "Necessity attributed to management",
        "paragraphs": [1],
        "strength": "moderate",
        "counterevidence": "Union criticism",
        "counter_paragraphs": [2],
    }


def test_source_preserves_explicit_headline_and_body_numbering():
    source = framing_eval.source_data("Commission recommends yes", ["Report", "Audio: setback"])
    assert source["headline"] == "Commission recommends yes"
    assert source["paragraphs"] == [
        {"number": 1, "text": "Report"},
        {"number": 2, "text": "Audio: setback"},
    ]
    assert "embedded audio" in source["structure_limits"]


def test_serialized_source_keeps_numeric_paragraph_order():
    import json

    source = framing_eval.source_data("Headline", [str(i) for i in range(1, 15)])
    decoded = json.loads(framing_eval.stable(source))
    assert [p["number"] for p in decoded["paragraphs"]] == list(range(1, 15))
    assert decoded["paragraphs"][-1]["text"] == "14"


def test_findings_require_attribution_and_counterevidence():
    payload = finding()
    payload.pop("treatment")
    with pytest.raises(ValidationError):
        framing_eval.Finding.model_validate(payload)


def test_counterevidence_references_are_checked():
    evidence = framing_eval.Evidence(
        findings=[framing_eval.Finding(**finding())], limits="Text only"
    )
    framing_eval.validate_references(evidence, 2)
    with pytest.raises(ValueError, match="nonexistent paragraph"):
        framing_eval.validate_references(evidence, 1)


def test_lenses_do_not_accept_an_invented_ideology_score():
    payload = {**finding(), "lean": "left"}
    with pytest.raises(ValidationError):
        framing_eval.Finding.model_validate(payload)


@pytest.mark.parametrize("verdict,kept", [("supported", 1), ("unsupported", 0), ("uncertain", 0)])
def test_only_supported_findings_survive(verdict, kept):
    evidence = framing_eval.Evidence(
        findings=[framing_eval.Finding(**finding())], limits="Text only"
    )
    audit = framing_eval.EvidenceAudit(
        checks=[
            framing_eval.FindingCheck(
                finding=1, verdict=verdict, reason="Source check", paragraphs=[1]
            )
        ]
    )
    assert len(framing_eval.checked_evidence(evidence, audit, 2).findings) == kept


@pytest.mark.parametrize("ids", [[], [1, 1], [2]])
def test_incomplete_or_duplicate_audit_fails_closed(ids):
    evidence = framing_eval.Evidence(
        findings=[framing_eval.Finding(**finding())], limits="Text only"
    )
    audit = framing_eval.EvidenceAudit(
        checks=[
            framing_eval.FindingCheck(
                finding=i, verdict="supported", reason="Source check", paragraphs=[1]
            )
            for i in ids
        ]
    )
    with pytest.raises(ValueError, match="exactly once"):
        framing_eval.checked_evidence(evidence, audit, 2)


@pytest.mark.parametrize(
    "verdict,issues,refs,passes",
    [
        ("supported", [], [1], True),
        ("supported", ["Wrong speaker"], [1], False),
        ("supported", [], [], False),
        ("uncertain", [], [1], False),
        ("unsupported", [], [1], False),
    ],
)
def test_card_gate_fails_closed(verdict, issues, refs, passes):
    audit = framing_eval.CardAudit(verdict=verdict, reason="Check", issues=issues, paragraphs=refs)
    assert framing_eval.card_passes(audit, 2) is passes


def test_card_gate_rejects_nonexistent_references():
    audit = framing_eval.CardAudit(verdict="supported", reason="Check", issues=[], paragraphs=[3])
    with pytest.raises(ValueError, match="nonexistent"):
        framing_eval.card_passes(audit, 2)


def test_unsourced_ownership_is_not_supplied_to_model(monkeypatch):
    monkeypatch.setattr("unbubble_pipeline.synthesis.framing_inputs.bucket_of", lambda *_: None)
    outlet = SimpleNamespace(
        name="Test",
        language=SimpleNamespace(value="de"),
        ratings=[],
        newsroom=SimpleNamespace(owner=SimpleNamespace(source_url=None)),
    )
    profile = framing_eval.profile_for(outlet, None)
    assert profile["ownership"] == {"status": "unsourced; omitted"}
    assert profile["funding_breakdown"] == "unknown"


def test_experiment_reservation_stops_before_provider_call(monkeypatch):
    monkeypatch.setattr(framing_eval, "cost_usd", lambda *_: 0.01)
    settings = SimpleNamespace(model_synthesis="test")
    settings.model_copy = lambda **_: settings
    experiment = framing_eval.Experiment(SimpleNamespace(settings=settings))
    experiment.reserved = 0.20
    with pytest.raises(RuntimeError, match="reservation exhausted"):
        experiment.call("test", "input", True, framing_eval.Evidence)


@pytest.mark.parametrize(
    "schema,expected",
    [
        (framing_eval.Evidence, "writer"),
        (framing_eval.ArticlePerspective, "writer"),
        (framing_eval.EvidenceAudit, "checker"),
        (framing_eval.CardAudit, "checker"),
        (framing_eval.CardReview, "checker"),
    ],
)
def test_verifier_override_never_changes_writer(monkeypatch, schema, expected):
    seen = []

    def price(model, *_):
        seen.append(model)
        return 0.01

    monkeypatch.setattr(framing_eval, "cost_usd", price)
    settings = SimpleNamespace(model_synthesis="writer")
    settings.model_copy = lambda **_: settings
    experiment = framing_eval.Experiment(
        SimpleNamespace(settings=settings), verifier_model="checker"
    )
    experiment.reserved = 0.20
    with pytest.raises(RuntimeError, match="reservation exhausted"):
        experiment.call("test", "input", False, schema)
    assert seen == ["openai/" + expected]
