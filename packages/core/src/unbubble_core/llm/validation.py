"""Re-export facade over `unbubble_core.llm.guardrails` (docs/ARCHITECTURE.md 7.3).

The guardrails themselves live one package down, one module per question they
ask. This file exists only so that every existing importer -- Stage 2, the
pipeline's quality report, the methodology router and the test suite -- keeps
naming them where it always has, and it holds no logic of its own.
"""

from unbubble_core.llm.guardrails import (
    ABSTRACT_OVERLAP_MAX,
    AMBIGUOUS_OUTLET_NAMES,
    BUCKETS,
    PLACEHOLDER,
    ValidationReport,
    misstated_leans,
    only_lean_failures,
    repair_outlet_slug,
    repair_outlet_slugs,
    restates_abstract,
    shape_of,
    strip_lean_claims,
    validate_synthesis,
    word_count,
)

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
    "validate_synthesis",
    "word_count",
]
