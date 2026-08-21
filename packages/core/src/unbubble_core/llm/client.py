"""litellm sits in front of every model call, so providers are config, not code.

Primary provider is the Infomaniak AI API (Apertus, OpenAI-compatible); the
Public AI Inference Utility is configured as fallback. Swapping either -- or
the embedding model once the benchmark in CLAUDE.md 4.3 decides -- is an env
change, not a code change.
"""

from __future__ import annotations

import time
from typing import Any, TypeVar

import litellm
import structlog
from pydantic import BaseModel, ValidationError

from unbubble_core.config import Settings, get_settings

log = structlog.get_logger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)


class LlmError(RuntimeError):
    """Raised when a call fails after its retry, or output stays invalid."""


class CallResult(BaseModel):
    """What a call cost, for the ledger in ``llm_call``."""

    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_chf: float | None = None
    latency_ms: int = 0
    attempts: int = 1


class LlmClient:
    """Thin, typed wrapper. All unbubble code goes through this."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    # -- internals ---------------------------------------------------------

    def _completion_kwargs(self) -> dict[str, Any]:
        settings = self.settings
        kwargs: dict[str, Any] = {
            "api_base": settings.llm_api_base,
            "timeout": settings.request_timeout_seconds * 6,
            # Cloudflare in front of Public AI rejects default client
            # signatures (error 1010). An honest agent string is enough.
            "extra_headers": {"User-Agent": settings.user_agent},
        }
        if settings.llm_api_key is not None:
            kwargs["api_key"] = settings.llm_api_key.get_secret_value()
        if settings.llm_fallback_api_base is not None:
            kwargs["fallbacks"] = [
                {
                    "api_base": settings.llm_fallback_api_base,
                    "api_key": (
                        settings.llm_fallback_api_key.get_secret_value()
                        if settings.llm_fallback_api_key
                        else None
                    ),
                }
            ]
        return kwargs

    # -- public API --------------------------------------------------------

    def structured(
        self,
        *,
        model: str,
        system: str,
        user: str,
        schema: type[TModel],
        temperature: float = 0.2,
        max_retries: int = 1,
    ) -> tuple[TModel, CallResult]:
        """Call a model and validate its JSON output against ``schema``.

        On a validation failure the error text is fed back into the prompt for
        one more attempt; a second failure raises ``LlmError`` so the caller can
        dead-letter it. Nothing unvalidated ever reaches the database.
        """
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        started = time.monotonic()
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            response = litellm.completion(
                model=model,
                messages=messages,
                temperature=temperature,
                # `json_schema`, not `json_object`: the latter is rejected
                # outright by the Public AI gateway, and this is better anyway
                # because the server enforces the shape rather than trusting
                # the prompt. Validation below still runs -- a schema-conformant
                # answer can still name an outlet that does not exist.
                response_format=_json_schema_format(schema),
                **self._completion_kwargs(),
            )
            raw = response.choices[0].message.content or ""
            try:
                parsed = schema.model_validate_json(raw)
            except ValidationError as exc:
                last_error = exc
                log.warning(
                    "llm.invalid_output", model=model, attempt=attempt, errors=exc.error_count()
                )
                messages.append({"role": "assistant", "content": raw})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Your previous answer did not match the required JSON schema. "
                            f"Validation errors:\n{exc}\n"
                            "Return corrected JSON only, no prose."
                        ),
                    }
                )
                continue

            usage = getattr(response, "usage", None)
            return parsed, CallResult(
                model=model,
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
                cost_chf=_response_cost(response),
                latency_ms=int((time.monotonic() - started) * 1000),
                attempts=attempt + 1,
            )

        raise LlmError(f"{model} produced invalid output twice: {last_error}")

    def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        """Embed a batch of texts.

        Embeddings are served locally (docs/decisions/0002) while generation
        runs on Infomaniak, so this points at its own base URL. It still goes
        through litellm, so swapping to a hosted embedding API later stays a
        config change.
        """
        response = litellm.embedding(
            model=f"openai/{model or self.settings.model_embedding}",
            input=texts,
            api_base=f"{self.settings.embeddings_api_base.rstrip('/')}/v1",
            # Self-hosted TEI needs no credential, but the OpenAI-compatible
            # client insists on one being present.
            api_key="not-required",
            timeout=self.settings.request_timeout_seconds,
        )
        return [item["embedding"] for item in response.data]


#: JSON Schema keywords the constrained-decoding grammar upstream of Apertus
#: cannot compile. It answers 400 rather than ignoring them, so they are
#: stripped here. Pydantic emits `propertyNames` for any `dict[Enum, X]`.
_UNSUPPORTED_SCHEMA_KEYS = ("propertyNames",)


def _prune(node: Any) -> Any:
    if isinstance(node, dict):
        return {
            key: _prune(value) for key, value in node.items() if key not in _UNSUPPORTED_SCHEMA_KEYS
        }
    if isinstance(node, list):
        return [_prune(item) for item in node]
    return node


def _json_schema_format(schema: type[BaseModel]) -> dict[str, Any]:
    """OpenAI-style structured-output declaration for a Pydantic model."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema.__name__,
            # Not strict: strict mode rejects the ``$defs``/``$ref`` that
            # Pydantic emits for nested models, and StorySynthesis is nested.
            "strict": False,
            "schema": _prune(schema.model_json_schema()),
        },
    }


def _response_cost(response: object) -> float | None:
    try:
        return float(litellm.completion_cost(completion_response=response))
    except Exception:
        return None
