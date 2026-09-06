"""Shared framing input schema and source-scoped, cache-stable rendering."""

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from unbubble_core.ratings import bucket_of


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lens: Literal[
        "word_choice",
        "certainty",
        "sourcing",
        "framing",
        "omissions",
        "portrayal",
        "headline",
        "structure",
    ]
    voice: str
    treatment: Literal[
        "narrator_assertion",
        "neutral_attribution",
        "distancing",
        "contested",
        "editorial_selection",
    ]
    observation: str
    paragraphs: list[int] = Field(min_length=1)
    strength: Literal["weak", "moderate", "strong"]
    counterevidence: str
    counter_paragraphs: list[int]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[Finding] = Field(max_length=4)
    limits: str


def validate_references(evidence: Evidence, paragraph_count: int) -> None:
    if any(
        i < 1 or i > paragraph_count
        for finding in evidence.findings
        for i in finding.paragraphs + finding.counter_paragraphs
    ):
        raise ValueError("Evidence cites a nonexistent paragraph")


def stable(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def source_data(title: str, paragraphs: list[str]) -> dict[str, Any]:
    return {
        "headline": title,
        # A list preserves source order under stable(sort_keys=True). A mapping
        # ordered "1", "10", ..., "2" silently falsified article-ending claims.
        "paragraphs": [{"number": i, "text": p} for i, p in enumerate(paragraphs, 1)],
        "scope": "stored text; completeness not independently verified",
        "structure_limits": "Body may include related links and embedded audio teasers; "
        "these are not the article headline. Images and audio contents are not supplied.",
    }


def profile_for(outlet: Any, settings: Any) -> dict[str, Any]:
    owner = outlet.newsroom.owner
    # Only carry ownership details when this record has provenance. Funding
    # shares are not in the schema; never derive them from the paywall model.
    ownership = (
        {
            key: getattr(owner, key)
            for key in ("name", "legal_form", "controlled_by", "shareholders", "ties", "source_url")
        }
        if owner.source_url
        else {"status": "unsourced; omitted"}
    )
    return {
        "outlet": outlet.name,
        "language": outlet.language.value,
        "measured_position": bucket_of(outlet, settings),
        "rating_sources": [r.source_citation for r in outlet.ratings],
        "ownership": ownership,
        "funding_breakdown": "unknown",
    }
