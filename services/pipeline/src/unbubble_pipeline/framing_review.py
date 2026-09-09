"""Conservative experimental review policy; candidates always need human approval."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "factual_error",
        "attribution_error",
        "unsupported_claim",
        "insufficient_evidence",
        "interpretive_disagreement",
        "style_preference",
    ]
    claim: str
    explanation: str
    paragraphs: list[int]


class CardReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    complete: bool
    issues: list[ReviewIssue] = Field(max_length=4)
    support_paragraphs: list[int]


REPAIRABLE = frozenset({"factual_error", "attribution_error", "unsupported_claim"})
ADVISORY = frozenset({"interpretive_disagreement", "style_preference"})


def validate_review(review: CardReview, count: int) -> None:
    refs = review.support_paragraphs + [i for issue in review.issues for i in issue.paragraphs]
    if any(i < 1 or i > count for i in refs):
        raise ValueError("Review cites a nonexistent paragraph")
    if any(issue.kind in REPAIRABLE and not issue.paragraphs for issue in review.issues):
        raise ValueError("Concrete corrections require source references")


def candidate(review: CardReview, count: int) -> bool:
    validate_review(review, count)
    return (
        review.complete
        and bool(review.support_paragraphs)
        and all(issue.kind in ADVISORY for issue in review.issues)
    )


def repairable(review: CardReview, count: int) -> bool:
    validate_review(review, count)
    return (
        review.complete
        and bool(review.issues)
        and any(issue.kind in REPAIRABLE for issue in review.issues)
        and all(issue.kind != "insufficient_evidence" for issue in review.issues)
    )


def source_risk(body: str) -> str | None:
    # A marker on its own line denotes a page-level cut. Inline bracketed
    # ellipses are ordinary omissions inside quotations; treating every one as
    # a truncated page rejected valid Le Temps and RTS articles in production.
    if any(line.strip() in {"[…]", "[...]"} for line in body.splitlines()):
        return "standalone_excerpt_marker"
    return None
