"""What the bias analysis actually read, per article.

These are the distinctions the balance page rests on. Getting them wrong does
not crash anything: it quietly reports that unbubble read a full article when
it read a teaser, which is the one claim a self-audit must not get wrong.
"""

from types import SimpleNamespace

import pytest

from unbubble_core.analysis import FramingDepth, InputScope, analysis_coverage


def _article(extraction: dict[str, object] | None) -> object:
    """Only `.extraction` is read, so only `.extraction` is supplied."""
    return SimpleNamespace(extraction=extraction)


@pytest.mark.parametrize("extraction", [None, {}])
def test_no_extraction_is_unanalysed_on_both_axes(extraction: dict[str, object] | None) -> None:
    """A missing extraction and an empty one are the same fact.

    Stage 1 writes an empty dict on some failure paths, so treating `{}` as
    "analysed, just without evidence" would count a failure as a success.
    """
    coverage = analysis_coverage(_article(extraction))
    assert coverage.scope is InputScope.NONE
    assert coverage.framing is FramingDepth.NONE


def test_untruncated_retrieved_text_is_the_only_full_reading() -> None:
    coverage = analysis_coverage(
        _article({"input": {"scope": "retrieved_text", "truncated": False}})
    )
    assert coverage.scope is InputScope.RETRIEVED_TEXT


def test_truncated_body_is_limited_not_full() -> None:
    """Truncation is the case the honest page exists to show.

    A 56k-character feature cut at the input limit is exactly where framing
    lives, so counting it as a full reading would overstate the analysis on
    precisely the articles that matter most.
    """
    coverage = analysis_coverage(
        _article({"input": {"scope": "retrieved_text", "truncated": True}})
    )
    assert coverage.scope is InputScope.LIMITED


def test_a_teaser_is_limited() -> None:
    coverage = analysis_coverage(_article({"input": {"scope": "teaser_or_title"}}))
    assert coverage.scope is InputScope.LIMITED


def test_extraction_without_input_metadata_is_limited() -> None:
    """Rows written before `input` existed must not be read as full text.

    An absent field means we do not know what was read, and the safe reading of
    "unknown" is the weaker claim.
    """
    assert analysis_coverage(_article({"key_claims": []})).scope is InputScope.LIMITED


def test_framing_is_graded_independently_of_input() -> None:
    """Full text with no usable evidence is a real and separate outcome."""
    full_but_basic = analysis_coverage(
        _article({"input": {"scope": "retrieved_text", "truncated": False}})
    )
    assert full_but_basic.scope is InputScope.RETRIEVED_TEXT
    assert full_but_basic.framing is FramingDepth.BASIC

    ready = analysis_coverage(
        _article({"input": {"scope": "teaser_or_title"}, "framing_status": "ready"})
    )
    assert ready.scope is InputScope.LIMITED
    assert ready.framing is FramingDepth.EVIDENCE


@pytest.mark.parametrize("status", ["failed", "unusable_or_partial_source", None])
def test_only_ready_counts_as_evidence(status: str | None) -> None:
    """The pipeline writes three other statuses, and none of them is evidence."""
    coverage = analysis_coverage(_article({"framing_status": status}))
    assert coverage.framing is FramingDepth.BASIC
