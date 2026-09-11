"""How much source material a story's bias analysis actually rested on.

The balance page answers a question unbubble has to answer about itself: when
it says an article frames something a certain way, what did it read? A teaser,
a truncated body, or the whole piece? Nearly a quarter of story members are
teaser-only, and for a measured pole like the NZZ it is every single one, so
the honest page states that rather than presenting every reading as equal
(docs/project-status.md 9, Phase 3).

The rule lives here rather than in the API for a structural reason. The counts
are derived from ``Article.extraction``, the Stage 1 output, which holds
verbatim quotes and unbubble's own paraphrased claims. Deriving a count from it
is fine; the API naming the field at all is what the analysis-store guard
forbids, because the next person to reach for it might serve it instead of
counting it. One function here means the API asks a question and receives an
answer, and the guard can stay absolute.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from unbubble_core.models import Article

__all__ = ["AnalysisCoverage", "FramingDepth", "InputScope", "analysis_coverage"]


class InputScope(StrEnum):
    """What Stage 1 was given to read."""

    #: Retrieved article text that our input limit did not truncate. It does
    #: not prove the publisher served the whole article, only that we did not
    #: cut what it served.
    RETRIEVED_TEXT = "retrieved_text"
    #: A teaser or title, or body text truncated at our limit.
    LIMITED = "limited"
    #: No structured extraction at all.
    NONE = "none"


class FramingDepth(StrEnum):
    """How well grounded the framing observations are."""

    #: Paragraph-referenced framing evidence.
    EVIDENCE = "evidence"
    #: An extraction exists, but no usable paragraph-grounded evidence.
    BASIC = "basic"
    #: No extraction to ground anything in.
    NONE = "none"


@dataclass(frozen=True, slots=True)
class AnalysisCoverage:
    """What one article contributed to the analysis, as two independent facts.

    Two fields rather than one combined grade, because they fail separately: a
    full body can still yield no usable framing evidence, and that is a
    different problem from never having had the body.
    """

    scope: InputScope
    framing: FramingDepth


def analysis_coverage(article: Article) -> AnalysisCoverage:
    """Classify what the bias analysis for this article actually read."""
    extraction = article.extraction or {}
    if not extraction:
        return AnalysisCoverage(InputScope.NONE, FramingDepth.NONE)

    source = extraction.get("input") or {}
    scope = (
        InputScope.RETRIEVED_TEXT
        if source.get("scope") == "retrieved_text" and not source.get("truncated", False)
        else InputScope.LIMITED
    )
    framing = (
        FramingDepth.EVIDENCE if extraction.get("framing_status") == "ready" else FramingDepth.BASIC
    )
    return AnalysisCoverage(scope, framing)
