import pytest

from unbubble_core.llm.schemas import ArticlePerspective
from unbubble_pipeline.experiments.framing_eval import Evidence, review_and_repair
from unbubble_pipeline.synthesis.framing_review import (
    CardReview,
    ReviewIssue,
    candidate,
    repairable,
    source_risk,
)


def review(kind=None, complete=True, refs=None):
    return CardReview(
        complete=complete,
        support_paragraphs=[1],
        issues=[]
        if kind is None
        else [
            ReviewIssue(
                kind=kind,
                claim="Claim",
                explanation="Source check",
                paragraphs=[1] if refs is None else refs,
            )
        ],
    )


@pytest.mark.parametrize("kind", ["interpretive_disagreement", "style_preference"])
def test_advisories_remain_candidates_without_repair(kind):
    assert candidate(review(kind), 2)
    assert not repairable(review(kind), 2)


@pytest.mark.parametrize("kind", ["factual_error", "attribution_error", "unsupported_claim"])
def test_concrete_errors_block_and_allow_one_repair(kind):
    assert not candidate(review(kind), 2)
    assert repairable(review(kind), 2)


def test_missing_evidence_or_incomplete_check_cannot_be_repaired():
    for checked in [review("insufficient_evidence"), review("factual_error", complete=False)]:
        assert not candidate(checked, 2)
        assert not repairable(checked, 2)


def test_corrections_need_valid_references():
    for refs in [[], [3]]:
        checked = review("factual_error", refs=refs)
        with pytest.raises(ValueError):
            repairable(checked, 2)


def test_only_a_standalone_excerpt_marker_signals_a_page_cut():
    assert source_risk("Opening paragraph\n[…]\nRelated story")
    assert source_risk("Opening\n[...]\nRelated story")
    assert source_risk("The speaker said […] and continued the quotation.") is None
    assert source_risk("The speaker said [...] and continued the quotation.") is None
    assert source_risk("The official said … then clarified the point.") is None


@pytest.mark.parametrize("final_kind", [None, "factual_error"])
def test_repair_is_attempted_once_even_when_second_audit_still_fails(final_kind):
    card = ArticlePerspective(
        text="Der Artikel stellt die Sicht des Unternehmens dar und ordnet "
        "die Reaktion der Gewerkschaft ein.",
        quote=None,
    )
    calls = []
    outputs = iter([review("factual_error"), card, review(final_kind)])

    class FakeExperiment:
        def call(self, stage, prompt, thinking, schema):
            calls.append(stage)
            return next(outputs)

    _, checked, repaired = review_and_repair(
        FakeExperiment(),
        "test",
        "source",
        Evidence(findings=[], limits="Text"),
        card,
        "de",
        False,
        2,
    )
    assert repaired
    assert calls == ["test:review_card_v2", "test:repair_card", "test:review_card_v2"]
    assert candidate(checked, 2) is (final_kind is None)


def test_advisory_only_does_not_invoke_writer():
    card = ArticlePerspective(
        text="Der Artikel stellt die Sicht des Unternehmens dar und ordnet "
        "die Reaktion der Gewerkschaft ein.",
        quote=None,
    )

    class FakeExperiment:
        calls = 0

        def call(self, *_):
            self.calls += 1
            return review("interpretive_disagreement")

    experiment = FakeExperiment()
    _, checked, repaired = review_and_repair(
        experiment,
        "test",
        "source",
        Evidence(findings=[], limits="Text"),
        card,
        "de",
        False,
        2,
    )
    assert not repaired
    assert candidate(checked, 2)
    assert experiment.calls == 1
