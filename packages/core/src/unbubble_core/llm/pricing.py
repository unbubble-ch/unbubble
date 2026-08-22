"""What a model call costs, in CHF, from the provider's published rates.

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

#: model name -> (CHF per million input tokens, CHF per million output tokens)
RATES: dict[str, tuple[float, float]] = {
    # Apertus on the Public AI Inference Utility (docs/decisions/0007).
    "swiss-ai/apertus-v1.5-70b-thinking": (0.70, 2.50),
    "swiss-ai/apertus-v1.5-8b-thinking": (0.70, 2.50),
}


def _canonical(model: str) -> str:
    """Strip the litellm provider prefix: ``openai/swiss-ai/x`` -> ``swiss-ai/x``.

    Only the first segment is dropped, and only when the remainder still names a
    model. Apertus names contain a slash themselves, so splitting on every one
    would leave ``x``.
    """
    if "/" not in model:
        return model
    _head, _, tail = model.partition("/")
    if tail in RATES:
        return tail
    return model if model in RATES else tail


def cost_chf(model: str, prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    """The call's cost, or None if the model is unpriced or usage is unknown."""
    rates = RATES.get(_canonical(model))
    if rates is None or prompt_tokens is None or completion_tokens is None:
        return None
    per_million_in, per_million_out = rates
    return (prompt_tokens * per_million_in + completion_tokens * per_million_out) / 1_000_000
