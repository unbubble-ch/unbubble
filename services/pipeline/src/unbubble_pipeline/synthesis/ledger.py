"""Cost and latency logging for every model call (docs/ARCHITECTURE.md 7.4).

Every call lands in ``llm_call``, successes and failures alike. Two reasons:
inference spend has to be visible before it surprises anyone, and a rising
failure rate is the earliest signal that a provider or a prompt has drifted.
"""

import uuid

import structlog
from sqlalchemy.orm import Session

from unbubble_core.llm.client import CallResult
from unbubble_core.models import LlmCall

log = structlog.get_logger(__name__)


def record(
    session: Session,
    *,
    purpose: str,
    model: str,
    subject_id: uuid.UUID | None,
    result: CallResult | None = None,
    error: str | None = None,
    provider: str | None = None,
) -> None:
    session.add(
        LlmCall(
            purpose=purpose,
            model=model,
            provider=provider or (result.provider if result else None),
            prompt_tokens=result.prompt_tokens if result else None,
            cached_prompt_tokens=result.cached_prompt_tokens if result else None,
            completion_tokens=result.completion_tokens if result else None,
            cost_usd=result.cost_usd if result else None,
            latency_ms=result.latency_ms if result else None,
            ok=error is None,
            error=error[:4000] if error else None,
            subject_id=subject_id,
        )
    )


def dead_letter(
    session: Session,
    *,
    stage: str,
    subject_id: uuid.UUID | None,
    payload: dict[str, object],
    error: str,
) -> None:
    """Park a twice-failed structured output for a human to look at.

    Nothing unvalidated is ever written to the display store, so the cost of
    landing here is one missing extract or synthesis, not a bad one.
    """
    from unbubble_core.models import DeadLetter

    session.add(DeadLetter(stage=stage, subject_id=subject_id, payload=payload, error=error[:4000]))
    log.warning("dead_letter", stage=stage, subject=str(subject_id), error=error[:200])
