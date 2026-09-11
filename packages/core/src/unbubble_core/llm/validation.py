"""Re-export facade over `unbubble_core.llm.guardrails` (docs/ARCHITECTURE.md 7.3).

The guardrails themselves live one package down, one module per question they
ask. This file exists only so that every existing importer -- Stage 2, the
pipeline's quality report, the methodology router and the test suite -- keeps
naming them where it always has, and it holds no logic of its own.

Two names are exported twice on purpose. `_misstated_leans` and `_PLACEHOLDER`
were private to this module and are public in their new home, because a test
importing a leading underscore is a test reaching past the seam it is meant to
check; the old spellings stay until those callers move.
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

#: Deprecated aliases for the names that were private here.
_PLACEHOLDER = PLACEHOLDER
_misstated_leans = misstated_leans

__all__ = [
    "ABSTRACT_OVERLAP_MAX",
    "AMBIGUOUS_OUTLET_NAMES",
    "BUCKETS",
    "PLACEHOLDER",
    "_PLACEHOLDER",
    "ValidationReport",
    "_misstated_leans",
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
