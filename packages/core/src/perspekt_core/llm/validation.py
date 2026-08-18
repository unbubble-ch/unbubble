"""Mechanical guardrails on generated syntheses (CLAUDE.md 7.3).

These checks are deliberately *not* LLM-judged. They are cheap, deterministic
assertions about the relationship between the model's output and the input
extracts. A story page must never depend on the hardest LLM call succeeding:
two failures and the story publishes from extracts only, with the synthesis
flagged for review.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from perspekt_core.enums import Language
from perspekt_core.llm.schemas import StorySynthesis


@dataclass(slots=True)
class ValidationReport:
    ok: bool = True
    errors: list[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.ok = False
        self.errors.append(message)

    def as_dict(self) -> dict[str, object]:
        return {"ok": self.ok, "errors": list(self.errors)}


def _normalise(text: str) -> str:
    """Fold case, whitespace and typographic quotes for substring matching."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = re.sub(r"[‘’‚‛′']", "'", folded)
    folded = re.sub(r"[“”„‟″«»\"]", '"', folded)
    return re.sub(r"\s+", " ", folded).strip()


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def validate_synthesis(
    synthesis: StorySynthesis,
    *,
    requested_language: Language,
    known_outlet_slugs: set[str],
    source_texts: list[str],
    quote_max_words: int = 25,
) -> ValidationReport:
    """Check a Stage 2 output against its own inputs.

    ``source_texts`` are the Stage 1 extracts that were fed to the model --
    claims and quotes, not full articles.
    """
    report = ValidationReport()
    haystack = _normalise(" \n ".join(source_texts))

    if synthesis.language != requested_language:
        report.fail(f"output language {synthesis.language!r} != requested {requested_language!r}")

    # 1. Every outlet named in the output must exist in the input extracts.
    #    A hallucinated "Blick schreibt..." is the worst possible failure.
    named = {p.outlet_slug for p in synthesis.perspectives}
    for claim in synthesis.claims:
        named.update(claim.outlet_slugs)
        if claim.quote_outlet_slug:
            named.add(claim.quote_outlet_slug)
    for slug in sorted(named - known_outlet_slugs):
        report.fail(f"unknown outlet referenced: {slug!r}")

    # 2. Quotes: short, and actually present in the sources.
    quotes = [(p.outlet_slug, p.quote) for p in synthesis.perspectives if p.quote]
    quotes += [(c.quote_outlet_slug or "?", c.quote) for c in synthesis.claims if c.quote]
    for slug, quote in quotes:
        assert quote is not None  # narrowed by the comprehensions above
        if word_count(quote) > quote_max_words:
            report.fail(f"quote from {slug!r} exceeds {quote_max_words} words")
        if _normalise(quote).strip("\"' ") not in haystack:
            report.fail(f"quote from {slug!r} not found in source extracts")

    # 3. One quote per newsroom at most.
    seen: set[str] = set()
    for slug, _ in quotes:
        if slug in seen:
            report.fail(f"more than one quote attributed to {slug!r}")
        seen.add(slug)

    # 4. The blind-spots section is what makes this perspekt and not a summary.
    if not synthesis.blind_spots.strip():
        report.fail("blind_spots section is empty")

    return report
