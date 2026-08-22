"""Cost has to be computed here, because the provider does not report it."""

from unbubble_core.llm.pricing import RATES, cost_chf

APERTUS = "swiss-ai/apertus-v1.5-70b-thinking"


def test_the_measured_average_extract_call_is_priced() -> None:
    """2370 in / 269 out at 0.70 and 2.50 per million."""
    got = cost_chf(APERTUS, 2370, 269)
    assert got is not None
    assert round(got, 6) == round((2370 * 0.70 + 269 * 2.50) / 1_000_000, 6)


def test_the_litellm_provider_prefix_is_stripped() -> None:
    """Calls are made as `openai/swiss-ai/...` because the gateway is
    OpenAI-compatible. Splitting on every slash would leave the model name."""
    assert cost_chf(f"openai/{APERTUS}", 1000, 1000) == cost_chf(APERTUS, 1000, 1000)


def test_an_unknown_model_is_unpriced_rather_than_free() -> None:
    """A free call and an unpriced one must never look the same in a report:
    the cost column read as CHF 0.00 for 2333 calls that cost real money."""
    assert cost_chf("openai/some-new-model", 5000, 500) is None


def test_missing_usage_is_unpriced() -> None:
    assert cost_chf(APERTUS, None, 500) is None
    assert cost_chf(APERTUS, 500, None) is None


def test_a_zero_token_call_costs_zero_not_none() -> None:
    """Distinguishable from unpriced, which is the whole point."""
    assert cost_chf(APERTUS, 0, 0) == 0.0


def test_every_configured_model_has_both_rates() -> None:
    for model, rates in RATES.items():
        assert len(rates) == 2, model
        assert all(rate > 0 for rate in rates), model
