"""Mechanical guardrails on generated syntheses (docs/ARCHITECTURE.md 7.3).

These checks are deliberately *not* LLM-judged. They are cheap, deterministic
assertions about the relationship between the model's output and the input
extracts. A story page must never depend on the hardest LLM call succeeding:
two failures and the story publishes from extracts only, with the synthesis
flagged for review.

One module per question the checks ask -- who is named, what is claimed about
them, whether a quote is really theirs, whether a region really went silent --
and one (`validate`) that decides what each answer costs. The split exists
because the answers are independent while the costs are not: every bucket in
`report` is a judgement about how much of a page a given falsehood ruins, and
that judgement is easier to keep honest when it is not interleaved with regex.
"""

from unbubble_core.llm.guardrails.insight import ABSTRACT_OVERLAP_MAX, restates_abstract
from unbubble_core.llm.guardrails.leans import misstated_leans, strip_lean_claims
from unbubble_core.llm.guardrails.outlets import (
    AMBIGUOUS_OUTLET_NAMES,
    repair_outlet_slug,
    repair_outlet_slugs,
)
from unbubble_core.llm.guardrails.report import (
    BUCKETS,
    ValidationReport,
    only_lean_failures,
    shape_of,
)
from unbubble_core.llm.guardrails.terms import (
    strip_unverified_terms,
    unglossed_terms,
    unverified_terms,
)
from unbubble_core.llm.guardrails.text import PLACEHOLDER, word_count
from unbubble_core.llm.guardrails.validate import validate_synthesis

__all__ = [
    "ABSTRACT_OVERLAP_MAX",
    "AMBIGUOUS_OUTLET_NAMES",
    "BUCKETS",
    "PLACEHOLDER",
    "ValidationReport",
    "misstated_leans",
    "only_lean_failures",
    "repair_outlet_slug",
    "repair_outlet_slugs",
    "restates_abstract",
    "shape_of",
    "strip_lean_claims",
    "strip_unverified_terms",
    "unglossed_terms",
    "unverified_terms",
    "validate_synthesis",
    "word_count",
]
