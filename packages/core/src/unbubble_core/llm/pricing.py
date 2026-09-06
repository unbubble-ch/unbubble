"""What a model call costs, in USD, from the provider's published rates.

Since 2026-08-28 this table is the *fallback*: models reached through OpenRouter
report their exact cost on every response (`usage.cost`), and `client._response_cost`
prefers that. The table still prices gateways that report nothing.

litellm prices calls for the providers it knows. It does not know Apertus on
the Public AI gateway, so `completion_cost` raised and the cost column stayed
null for all 2333 calls -- which made CLAUDE.md 7.4 ("every LLM call logs cost
and latency") true of the code and false of the data, and left the running-cost
estimate resting on nothing.

Rates are per million tokens and live here rather than in settings because they
are a published fact about a model, not a deployment choice: a wrong value is a
bug to fix in one place, not a knob to turn per environment. A model with no
entry costs an honest `None` rather than zero -- a free call and an unpriced one
must never look the same in a cost report.
"""

from __future__ import annotations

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
    # Scaleway EUR input/output rates checked 2026-09-06 at
    # https://www.scaleway.com/en/pricing/model-as-a-service/
    # Same fixed 1.25 conversion buffer as DeepSeek; estimates, not invoice USD.
    "mistral-small-3.2-24b-instruct-2506": (0.1875, 0.4375),
    "qwen3.6-35b-a3b": (0.3125, 1.875),
    "qwen3.5-397b-a17b": (0.75, 4.50),
    "glm-5.2": (2.25, 6.875),
}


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


def cost_usd(model: str, prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    """The call's cost, or None if the model is unpriced or usage is unknown.

    None is reported loudly the first time each model produces it: an unpriced
    model disarms the daily spend cap (see budget.unpriced_today), so silence
    here is exactly the failure the cap exists to prevent.
    """
    rates = RATES.get(_canonical(model))
    if rates is None and model not in _unpriced_reported:
        _unpriced_reported.add(model)
        log.error("pricing.unpriced_model", model=model, fix="add a row to pricing.RATES")
    if rates is None or prompt_tokens is None or completion_tokens is None:
        return None
    per_million_in, per_million_out = rates
    return (prompt_tokens * per_million_in + completion_tokens * per_million_out) / 1_000_000
