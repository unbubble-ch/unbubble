"""Cost has to be computed here, because the provider does not report it."""

from datetime import UTC, datetime

import pytest

from unbubble_core.llm.pricing import RATES, cost_usd

APERTUS = "swiss-ai/apertus-v1.5-70b-thinking"


def test_the_measured_average_extract_call_is_priced() -> None:
    """2370 in / 269 out at 0.70 and 2.50 per million."""
    got = cost_usd(APERTUS, 2370, 269)
    assert got is not None
    assert round(got, 6) == round((2370 * 0.70 + 269 * 2.50) / 1_000_000, 6)


def test_the_litellm_provider_prefix_is_stripped() -> None:
    """Calls are made as `openai/swiss-ai/...` because the gateway is
    OpenAI-compatible. Splitting on every slash would leave the model name."""
    assert cost_usd(f"openai/{APERTUS}", 1000, 1000) == cost_usd(APERTUS, 1000, 1000)


def test_an_unknown_model_is_unpriced_rather_than_free() -> None:
    """A free call and an unpriced one must never look the same in a report:
    the cost column read as CHF 0.00 for 2333 calls that cost real money."""
    assert cost_usd("openai/some-new-model", 5000, 500) is None


def test_missing_usage_is_unpriced() -> None:
    assert cost_usd(APERTUS, None, 500) is None
    assert cost_usd(APERTUS, 500, None) is None


def test_a_zero_token_call_costs_zero_not_none() -> None:
    """Distinguishable from unpriced, which is the whole point."""
    assert cost_usd(APERTUS, 0, 0) == 0.0


def test_every_configured_model_has_both_rates() -> None:
    for model, rates in RATES.items():
        assert len(rates) == 2, model
        assert all(rate > 0 for rate in rates), model


def test_scaleway_deepseek_is_covered_by_the_spend_cap() -> None:
    assert cost_usd("openai/deepseek-v4-flash-0731", 1_000_000, 1_000_000) == 1.5


def test_official_deepseek_defaults_to_the_peak_cache_miss_ceiling() -> None:
    assert cost_usd("openai/deepseek-flash", 1_000_000, 1_000_000) == 1.5


def test_official_deepseek_uses_reported_cache_hits_and_off_peak_rate() -> None:
    sunday = datetime(2026, 9, 13, 8, tzinfo=UTC)
    got = cost_usd(
        "openai/deepseek-flash",
        1_000_000,
        1_000_000,
        cached_prompt_tokens=250_000,
        created_at=sunday,
    )
    # Off peak: uncached input 0.15/M, cached input 0.003/M, output 0.60/M.
    assert got == pytest.approx(0.75 * 0.15 + 0.25 * 0.003 + 0.60)


def test_scaleway_verifier_estimates_include_currency_buffer() -> None:
    for model, euro_rates in {
        "mistral-small-3.2-24b-instruct-2506": (0.15, 0.35),
        "qwen3.6-35b-a3b": (0.25, 1.50),
        "qwen3.5-397b-a17b": (0.60, 3.60),
        "glm-5.2": (1.80, 5.50),
    }.items():
        estimated = cost_usd("openai/" + model, 1_000_000, 1_000_000)
        assert estimated is not None
        assert round(estimated, 6) == round(sum(euro_rates) * 1.25, 6)


def test_peak_tariff_names_deepseeks_weekday_windows_and_nothing_else() -> None:
    from datetime import UTC, datetime

    from unbubble_core.llm.pricing import peak_tariff

    monday_0730 = datetime(2026, 9, 14, 7, 30, tzinfo=UTC)
    monday_1200 = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)
    saturday_0730 = datetime(2026, 9, 19, 7, 30, tzinfo=UTC)
    assert peak_tariff("openai/deepseek-flash", monday_0730)
    assert not peak_tariff("openai/deepseek-flash", monday_1200)
    assert not peak_tariff("openai/deepseek-flash", saturday_0730)
    assert not peak_tariff("openai/deepseek-v4-flash-0731", monday_0730), (
        "a flat tariff has no peak"
    )
