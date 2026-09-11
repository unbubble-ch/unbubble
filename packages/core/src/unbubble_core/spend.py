"""How much the models have cost today, against the cap.

A query over `llm_call`, not a way of calling a model, which is why it sits
beside the other reference reads rather than inside the LLM gateway.

`llm_call` already records every call's price. This reads it back so the two
LLM assets can refuse to start a batch once the day's cap is reached -- the
missing piece behind 25 August 2026, when two full-corpus re-syntheses spent
CHF 35.71 in one day, 60% of everything spent to date, with nothing in the
pipeline able to say no.

The cap is a ceiling on *surprise*, not a budget: at the steady-state rate
(~CHF 3/day) it never binds. It binds on a runaway loop, a prompt edit that
re-queues the corpus, or a model whose retries have gone wrong -- and when it
does, the asset returns cleanly with the reason in its metadata and `make
health` reports it, so the next hourly run resumes where this one stopped.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Float, cast, func, select
from sqlalchemy.orm import Session

from unbubble_core.models import LlmCall

__all__ = [
    "over_cap",
    "spend_today",
    "unpriced_today",
]


def spend_today(session: Session) -> float:
    """USD spent since midnight UTC, unpriced calls counted as zero."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = session.scalar(
        select(func.coalesce(func.sum(cast(LlmCall.cost_usd, Float)), 0.0)).where(
            LlmCall.created_at >= start
        )
    )
    return float(total or 0.0)


def unpriced_today(session: Session) -> int:
    """Successful calls today with no price on record.

    Zero is the only acceptable answer. A NULL `cost_usd` on an `ok` call means
    the pricing table does not know the model -- and `spend_today` would then
    count that call as free, so the cap could never fire. The LLM assets refuse
    to start a batch while this is non-zero; the fix is a row in `pricing.py`.
    """
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(
        session.scalar(
            select(func.count())
            .select_from(LlmCall)
            .where(LlmCall.created_at >= start, LlmCall.ok.is_(True), LlmCall.cost_usd.is_(None))
        )
        or 0
    )


def over_cap(spent: float, cap: float) -> bool:
    """A cap of zero or less disables the guard rather than blocking everything."""
    return cap > 0 and spent >= cap
