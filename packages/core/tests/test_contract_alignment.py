"""Shapes that are declared twice because they belong to two layers.

Some contracts exist on both sides of a boundary: what the model must return,
and what the API may serve. Keeping one class for both would collapse a real
distinction -- the first is enforced against a language model, the second
against a browser -- but keeping two invites the drift that already happened
once, when the served copy declared `outlet_ids` while the model produced
`outlet_slugs` and Pydantic dropped the attribution on the way out, rendering
source chips with nothing behind them.

So they stay separate and the alignment is asserted here.
"""

from unbubble_core.llm.schemas import SynthesisClaim as ModelClaim
from unbubble_core.schemas.story import SynthesisClaim as ServedClaim


def test_a_claim_is_served_with_the_fields_the_model_produces() -> None:
    assert set(ServedClaim.model_fields) == set(ModelClaim.model_fields)


def test_both_refuse_a_field_neither_declares() -> None:
    """Which is what makes the mismatch above an error rather than a silence."""
    assert ModelClaim.model_config.get("extra") == "forbid"
    assert ServedClaim.model_config.get("extra") == "forbid"


def test_the_attribution_is_carried_by_slug_on_both_sides() -> None:
    """Slugs, not ids: it is what the model produces, what the guardrails check
    against the extracts, and what the story page matches on."""
    for schema in (ModelClaim, ServedClaim):
        assert "outlet_slugs" in schema.model_fields
        assert "outlet_ids" not in schema.model_fields
