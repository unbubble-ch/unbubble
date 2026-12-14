"""What a model call costs, in USD, from the provider's published rates.

Since 2026-08-28 this table is the *fallback*: models reached through OpenRouter
report their exact cost on every response (`usage.cost`), and `client._response_cost`
prefers that. The table still prices gateways that report nothing.

litellm prices calls for the providers it knows. It does not know Apertus on
the Public AI gateway, so `completion_cost` raised and the cost column stayed
null for all 2333 calls -- which made docs/ARCHITECTURE.md 7.4 ("every LLM call logs cost
and latency") true of the code and false of the data, and left the running-cost
estimate resting on nothing.

Rates are per million tokens and live here rather than in settings because they
are a published fact about a model, not a deployment choice: a wrong value is a
bug to fix in one place, not a knob to turn per environment. A model with no
entry costs an honest `None` rather than zero -- a free call and an unpriced one
must never look the same in a cost report.
"""

from __future__ import annotations

from datetime import UTC, datetime

import structlog

log = structlog.get_logger(__name__)

#: model name -> (USD per million input tokens, USD per million output tokens)
RATES: dict[str, tuple[float, float]] = {
    # Apertus on the Public AI Inference Utility (docs/decisions/0007).
    "swiss-ai/apertus-v1.5-70b-thinking": (0.70, 2.50),
    "swiss-ai/apertus-v1.5-8b-thinking": (0.70, 2.50),
    # Qwen on Infomaniak. Output is eight times the input rate, which is what
    # makes `llm_disable_thinking` a cost lever and not just a latency one:
    # reasoning tokens are billed as output, and a probe measured 1028 output
    # tokens with thinking on against 44 with it off for the same question.
    "qwen/qwen3.5-122b-a10b-fp8": (0.40, 3.20),
    # Scaleway publishes EUR 0.40 / 0.80. The ledger is historically USD, so
    # use a deliberately conservative fixed ceiling rather than understating
    # spend when the exchange rate moves; the provider invoice remains exact.
    "deepseek-v4-flash-0731": (0.50, 1.00),
    # DeepSeek's official API.  The ordinary two-rate entry is deliberately
    # the peak, cache-miss ceiling: callers that do not know when the request
    # ran or how many tokens hit cache must overestimate rather than disarm the
    # spend cap.  ``cost_usd`` applies the documented cache and off-peak rates
    # when both pieces of usage metadata are available.
    # https://api-docs.deepseek.com/quick_start/pricing/
    "deepseek-flash": (0.30, 1.20),
    # Mistral AI (EU) hosted DeepSeek V4.1 Flash with automatic prompt caching
    # ($0.30 miss / $0.007 cached / $1.20 output, no off-peak half-price).
    "deepseek-v4-1-flash-1017": (0.30, 1.20),
    # Scaleway EUR input/output rates checked 2026-09-06 at
    # https://www.scaleway.com/en/pricing/model-as-a-service/
    # Same fixed 1.25 conversion buffer as DeepSeek; estimates, not invoice USD.
    "mistral-small-3.2-24b-instruct-2506": (0.1875, 0.4375),
    "qwen3.6-35b-a3b": (0.3125, 1.875),
    "qwen3.5-397b-a17b": (0.75, 4.50),
    "glm-5.2": (2.25, 6.875),
}

_DEEPSEEK_CACHE_HIT_RATE = 0.006
_MISTRAL_DEEPSEEK_CACHE_HIT_RATE = 0.007

#: Black Forest Labs EU `flux-3.1-image` cost per 1024x576 (0.59 MP) image in USD.
BFL_IMAGE_COST_USD: dict[str, float] = {
    "flux-3.1-image:fast": 0.0075,
    "flux-3.1-image:quality": 0.030,
}

#: Decision models (System One / Jev) billed per million input tokens only
#: (output_tokens is always 0). Used when the provider omits ``usage.cost``.
DECISION_INPUT_RATES: dict[str, float] = {
    # OVHcloud AI Endpoints (EU) Clef-Flash ($0.04 / 1M input tokens).
    "clef-flash": 0.04,
}


def decision_cost_usd(model: str, input_tokens: int) -> float | None:
    """Estimate USD cost for a decision-model call when the provider omits it."""
    rate = DECISION_INPUT_RATES.get(model.lower())
    if rate is None:
        return None
    return input_tokens * rate / 1_000_000


def _canonical(model: str) -> str:
    """Strip the litellm provider prefix: ``openai/swiss-ai/x`` -> ``swiss-ai/x``.

    Only the first segment is dropped, and only when the remainder still names a
    model. Apertus names contain a slash themselves, so splitting on every one
    would leave ``x``.
    """
    # Case-folded, because providers disagree about it and an unpriced call is
    # indistinguishable from a free one in a cost report. Infomaniak names the
    # same model `Qwen/Qwen3.5-122B-A10B-FP8` where the table had it in
    # lowercase, and the only symptom was a silent `None` in every cost column.
    model = model.lower()
    if "/" not in model:
        return model
    _head, _, tail = model.partition("/")
    if tail in RATES:
        return tail
    return model if model in RATES else tail


_unpriced_reported: set[str] = set()


def _deepseek_is_off_peak(at: datetime) -> bool:
    """Whether DeepSeek's documented half-price window covers ``at``."""
    at = at.astimezone(UTC)
    peak = at.isoweekday() <= 5 and (1 <= at.hour < 4 or 6 <= at.hour < 10)
    return not peak


def peak_tariff(model: str, at: datetime) -> bool:
    """Whether a call to ``model`` at ``at`` is billed at the provider's peak rate.

    Only DeepSeek's official API has a time-dependent tariff: peak is 01:00-04:00
    and 06:00-10:00 UTC on weekdays, everything else half price
    (https://api-docs.deepseek.com/quick_start/pricing/). The ledger prices
    calls by it; the synthesis lane asks it before spending on a re-write that
    can wait an hour. One function so the two never disagree about the clock.
    """
    return _canonical(model) == "deepseek-flash" and not _deepseek_is_off_peak(at)


def cost_usd(
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    *,
    cached_prompt_tokens: int | None = None,
    created_at: datetime | None = None,
) -> float | None:
    """The call's cost, or None if the model is unpriced or usage is unknown.

    None is reported loudly the first time each model produces it: an unpriced
    model disarms the daily spend cap (see budget.unpriced_today), so silence
    here is exactly the failure the cap exists to prevent.
    """
    canonical = _canonical(model)
    rates = RATES.get(canonical)
    if rates is None and model not in _unpriced_reported:
        _unpriced_reported.add(model)
        log.error("pricing.unpriced_model", model=model, fix="add a row to pricing.RATES")
    if rates is None or prompt_tokens is None or completion_tokens is None:
        return None
    per_million_in, per_million_out = rates
    if canonical == "deepseek-v4-1-flash-1017":
        cached = min(prompt_tokens, max(0, cached_prompt_tokens or 0))
        uncached = prompt_tokens - cached
        return (
            uncached * per_million_in
            + cached * _MISTRAL_DEEPSEEK_CACHE_HIT_RATE
            + completion_tokens * per_million_out
        ) / 1_000_000
    if canonical != "deepseek-flash":
        return (prompt_tokens * per_million_in + completion_tokens * per_million_out) / 1_000_000

    # No timestamp means a conservative peak estimate.  Live calls provide
    # one; historical/standalone callers that omit it therefore cannot
    # accidentally understate the budget.  Likewise, absent cache metadata is
    # treated as a complete cache miss.
    multiplier = 0.5 if created_at is not None and not peak_tariff(model, created_at) else 1.0
    cached = min(prompt_tokens, max(0, cached_prompt_tokens or 0))
    uncached = prompt_tokens - cached
    return (
        uncached * per_million_in * multiplier
        + cached * _DEEPSEEK_CACHE_HIT_RATE * multiplier
        + completion_tokens * per_million_out * multiplier
    ) / 1_000_000


#: The alternative `/ai` prices us against: the open-weight model we would most
#: plausibly run instead, on a Swiss-hosted endpoint.
#:
#: The 397B rather than the 122B this compared against until 2026-09-17. A
#: comparison is only worth printing if the two sides could do the same job,
#: and the smaller Qwen is not in the same class as the model we actually run.
#: Pricing ourselves against it flattered us.
COMPARISON_MODEL = "Qwen/Qwen3.5-397B-A17B-FP8"

#: Infomaniak's published CHF rates per million tokens for that model, input
#: then output.
COMPARISON_RATES_CHF = (0.80, 3.60)


def flat_cost(
    prompt_tokens: int,
    completion_tokens: int,
    rates: tuple[float, float] = COMPARISON_RATES_CHF,
) -> float:
    """Price a window of tokens at a flat two-rate tariff, with no cache.

    Deliberately ignores `cached_prompt_tokens`. The counterfactual is an
    endpoint that has no automatic prompt cache, so every prompt token is paid
    in full -- which is the largest part of why the bill differs and must not
    be quietly discounted away.
    """
    per_million_in, per_million_out = rates
    return (prompt_tokens * per_million_in + completion_tokens * per_million_out) / 1_000_000


#: Provider aliases whose name is not the model that answers.
#:
#: DeepSeek serves `deepseek-v4-flash` with V4.1 Flash. We keep sending the
#: alias, because that is what the endpoint documents and what a rollback would
#: need, but a transparency page that printed the alias would name a model that
#: never ran. Both are shown, the served one first.
SERVED_AS: dict[str, str] = {
    "deepseek-v4-flash": "DeepSeek V4.1 Flash",
    "deepseek-flash": "DeepSeek V4.1 Flash",
    "deepseek-v4-flash-0731": "DeepSeek V4.1 Flash",
    "deepseek-v4-1-flash-1017": "DeepSeek V4.1 Flash (Mistral EU)",
}


def served_as(model: str) -> str | None:
    """The model a provider alias actually resolves to, or None if it is one."""
    return SERVED_AS.get(_canonical(model))
