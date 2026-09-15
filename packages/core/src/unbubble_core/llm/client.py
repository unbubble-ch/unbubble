"""Typed clients for OpenAI-compatible generation and embedding providers."""

from __future__ import annotations

import re
import threading
import time
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

import httpx
import litellm
import structlog
from litellm.exceptions import RateLimitError
from pydantic import BaseModel, ValidationError

from unbubble_core.config import Settings, get_settings
from unbubble_core.llm.pricing import cost_usd

log = structlog.get_logger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)


#: A fenced block anywhere in the answer, with an optional language tag.
_FENCED = re.compile(r"```[A-Za-z0-9_+-]*[ \t]*\r?\n?(.*?)```", re.DOTALL)


def _unfence(raw: str) -> str:
    """Return the JSON inside a markdown code fence, if the model used one.

    Apertus wraps structured answers in ```json ... ``` a good share of the
    time, and `model_validate_json` fails at "line 1 column 1" on the backticks
    -- a parse error that looks exactly like a model that cannot follow a
    schema. Measured on 2026-08-25 before this existed: **387 of 753 perspective
    calls failed, 51.4%**, every one of them on a fence and nothing else. Each
    failure cost two model attempts (the schema retry), then produced a
    synthesis with no perspective paragraphs, which is a hard guardrail failure,
    which cost a `synthesize_retry` on top. One misparsed delimiter was
    responsible for about a third of all inference time.

    Requesting `response_format=json_schema` does not prevent it: the gateway
    forwards the constraint, but a fence is still what comes back often enough
    to matter, so the parser has to be tolerant of it.

    Deliberately narrow. It takes the *first* fenced block and only when the
    text actually contains a fence, so a plain JSON answer is returned
    byte-for-byte and nothing here can rescue genuinely malformed output --
    which must still fail, loudly, rather than be guessed at.
    """
    if "```" not in raw:
        return raw
    match = _FENCED.search(raw)
    if match is None:
        return raw
    inner = match.group(1).strip()
    return inner or raw


#: When the last model call went out, so calls can be paced across every
#: LlmClient in the process. Module level on purpose: the provider's limit is
#: per account, so a per-instance clock would let two clients double the rate
#: and both get throttled.
_last_call_at = 0.0
_pace_lock = threading.Lock()


def _pace(min_interval: float) -> None:
    """Block until at least ``min_interval`` has passed since the last call."""
    global _last_call_at
    if min_interval <= 0:
        return
    with _pace_lock:
        wait = _last_call_at + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call_at = time.monotonic()


class LlmError(RuntimeError):
    """Raised when a call fails after its retry, or output stays invalid."""


class CallResult(BaseModel):
    """What a call cost, for the ledger in ``llm_call``."""

    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None
    cached_prompt_tokens: int | None = None
    provider: str | None = None
    latency_ms: int = 0
    attempts: int = 1


def _fallbacks(settings: Settings) -> list[dict[str, Any]] | None:
    """The second provider litellm may try, or None when none is configured."""
    if settings.llm_fallback_api_base is None:
        return None
    return [
        {
            "api_base": settings.llm_fallback_api_base,
            "api_key": (
                settings.llm_fallback_api_key.get_secret_value()
                if settings.llm_fallback_api_key
                else None
            ),
        }
    ]


def _wire_format(
    settings: Settings, schema: type[BaseModel], response_format: str
) -> dict[str, Any]:
    """How to ask this provider for JSON.

    `json_schema`, not `json_object`: the latter is rejected outright by the
    Public AI gateway, and this is better anyway because the server enforces
    the shape rather than trusting the prompt. Validation at the call site
    still runs -- a schema-conformant answer can still name an outlet that does
    not exist.

    DeepSeek is the exception: its Chat Completions API supports JSON Object
    mode, while JSON Schema belongs to its Responses API. Pydantic validates
    the full schema either way.
    """
    if is_deepseek(settings.llm_api_base):
        return {"type": "json_object"}
    if response_format == "json_schema":
        return _json_schema_format(schema)
    return {"type": "json_object"}


def _openrouter_provider(settings: Settings) -> dict[str, Any]:
    """Which hosts OpenRouter may route the call to.

    Only hosts that implement every parameter we send -- above all the
    JSON-schema response format. Measured 2026-08-28: default routing put the
    synthesis schema on hosts answering in 18-19 s or never; with this flag a
    host answered validly in 4.3 s at the same price class.
    """
    provider: dict[str, Any] = {"require_parameters": True}
    if settings.llm_openrouter_provider_order:
        provider["order"] = list(settings.llm_openrouter_provider_order)
    if settings.llm_openrouter_provider_ignore:
        provider["ignore"] = list(settings.llm_openrouter_provider_ignore)
    if settings.llm_openrouter_provider_sort is not None:
        provider["sort"] = settings.llm_openrouter_provider_sort
    return provider


def _openrouter_body(settings: Settings) -> dict[str, Any]:
    """OpenRouter's own knobs: per-response pricing, thinking, and host routing.

    OpenRouter prices per response, not per rate table: `usage.include` puts
    `usage.cost` (USD) on every reply, which `_response_cost` prefers over
    anything we could compute. Thinking is switched off through OpenRouter's
    normalised `reasoning` object; the vLLM chat-template flag the other
    providers use means nothing to it.
    """
    body: dict[str, Any] = {"usage": {"include": True}}
    if settings.llm_reasoning == "off":
        body["reasoning"] = {"enabled": False}
    else:
        body["reasoning"] = {"effort": settings.llm_reasoning}
    body["provider"] = _openrouter_provider(settings)
    return body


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
        extra_body: dict[str, Any] = {}
        profile = sampling_profile(settings)
        if profile == "glm":
            # Z.ai's recommendation for GLM 5.x: temperature 1.0, top_p 1.0
            # (owner's instruction, 2026-08-28). Applied here so the call sites'
            # low temperatures, tuned for Qwen and Apertus, do not reach it.
            kwargs["temperature"] = 1.0
            kwargs["top_p"] = 1.0
        if settings.llm_temperature is not None:
            kwargs["temperature"] = settings.llm_temperature
        if profile == "qwen":
            extra_body.update(
                top_k=settings.llm_top_k,
                min_p=settings.llm_min_p,
                repetition_penalty=settings.llm_repetition_penalty,
                presence_penalty=settings.llm_presence_penalty,
            )
            kwargs["top_p"] = settings.llm_top_p
        if is_openrouter(settings.llm_api_base):
            extra_body.update(_openrouter_body(settings))
        elif is_scaleway(settings.llm_api_base):
            # Scaleway exposes DeepSeek's reasoning control as the standard
            # top-level `reasoning_effort` field. Sending Qwen's
            # `chat_template_kwargs.enable_thinking` here is ignored: the
            # canary's entire 64-token budget was consumed by hidden reasoning
            # and the provider returned an empty content field. `extra_body`
            # keeps the field at the HTTP top level while avoiding LiteLLM
            # compatibility differences between versions.
            extra_body["reasoning_effort"] = (
                "none"
                if settings.llm_disable_thinking or settings.llm_reasoning == "off"
                else settings.llm_reasoning
            )
        elif is_deepseek(settings.llm_api_base):
            # The official Chat Completions API enables high-effort thinking by
            # default.  That is costly output for extraction jobs and its
            # switch is a DeepSeek-specific top-level object, not Qwen's
            # chat-template flag.
            disabled = settings.llm_disable_thinking or settings.llm_reasoning == "off"
            extra_body["thinking"] = {"type": "disabled" if disabled else "enabled"}
            if not disabled:
                kwargs["reasoning_effort"] = settings.llm_reasoning
        elif settings.llm_disable_thinking:
            extra_body["chat_template_kwargs"] = {"enable_thinking": False}
        kwargs["extra_body"] = extra_body
        if settings.llm_api_key is not None:
            kwargs["api_key"] = settings.llm_api_key.get_secret_value()
        fallbacks = _fallbacks(settings)
        if fallbacks is not None:
            kwargs["fallbacks"] = fallbacks
        return kwargs

    def _completion(self, **kwargs: Any) -> Any:
        """One paced model call, waiting out a rate limit rather than failing.

        The provider's limit is 30 requests per minute and it is shared across
        the account, so a burst is not a bug to surface -- it is a queue to
        join. Before this, a `RateLimitError` propagated out of every call site:
        Stage 1 dead-lettered the article, Stage 2 lost the story, and headline
        translation silently returned no translation. All three were reported as
        model failures when the model had never been asked.

        Only rate limits are retried here. A timeout or a 500 is a real failure
        and belongs to the caller, which already knows how to dead-letter it.
        """
        settings = self.settings
        if settings.llm_api_key is None:
            # Fail once, clearly, instead of forty times obscurely. Without
            # this the pipeline sent a full batch every hour to a gateway that
            # answered "your authentication token is not from a valid issuer",
            # which reads like a rotated key rather than an absent one -- and
            # with no error tracking wired up yet, nobody saw either.
            raise LlmError(
                f"No LLM API key configured for {settings.llm_api_base!r}. "
                "Set OPENAI_API_KEY (or UNBUBBLE_LLM_API_KEY) in the "
                "environment the service runs in."
            )
        for attempt in range(settings.llm_rate_limit_retries + 1):
            _pace(settings.llm_min_interval_seconds)
            try:
                # Deployment-level settings win over the call site: a sampling
                # profile that forces temperature 1.0 must beat the 0.2 a call
                # site tuned for another model, and two `temperature` keys
                # would otherwise be a TypeError.
                return litellm.completion(**{**kwargs, **self._completion_kwargs()})
            except RateLimitError:
                if attempt == settings.llm_rate_limit_retries:
                    raise
                # The window is a minute; wait out a growing slice of one
                # rather than hammering the edge of it.
                delay = settings.llm_rate_limit_backoff_seconds * (attempt + 1)
                log.warning(
                    "llm.rate_limited",
                    model=kwargs.get("model"),
                    attempt=attempt,
                    sleeping_seconds=delay,
                )
                time.sleep(delay)
        raise AssertionError("unreachable")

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
        max_tokens: int | None = None,
        response_format: Literal["json_schema", "json_object"] = "json_schema",
        history: list[dict[str, str]] | None = None,
    ) -> tuple[TModel, CallResult]:
        """Call a model and validate its JSON output against ``schema``.

        On a validation failure the error text is fed back into the prompt for
        one more attempt; a second failure raises ``LlmError`` so the caller can
        dead-letter it. Nothing unvalidated ever reaches the database.

        ``history`` continues an earlier exchange: alternating assistant and
        user turns placed after the first user message, ending on the user turn
        the model answers. A revision of the model's own draft travels this way
        rather than as a rewritten prompt, so the whole earlier conversation is
        a recurring prefix for the provider's cache and the model sees what it
        wrote and what was wrong with it.
        """
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
            *(history or []),
        ]
        started = time.monotonic()
        last_error: Exception | None = None

        wire_format = _wire_format(self.settings, schema, response_format)

        for attempt in range(max_retries + 1):
            response = self._completion(
                model=model,
                messages=messages,
                temperature=temperature,
                response_format=wire_format,
                max_tokens=max_tokens or self.settings.llm_max_output_tokens,
            )
            choice = response.choices[0]
            raw = choice.message.content or ""
            # An answer the token bound cut off is not malformed JSON to be
            # repaired, it is too long: asking for "corrected JSON" gets the
            # same length again. The provider says so in `finish_reason`, and
            # the retry asks for the same content shorter. One reviewer verdict
            # of 476 lines went this way on 2026-09-15 and was lost twice over.
            if getattr(choice, "finish_reason", None) == "length":
                last_error = LlmError(
                    f"{model} output was cut off at the token bound "
                    f"({max_tokens or self.settings.llm_max_output_tokens} tokens)"
                )
                log.warning("llm.truncated", model=model, attempt=attempt)
                messages.append({"role": "assistant", "content": raw})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Your previous answer was cut off before it ended, because it "
                            "was too long. Answer the same question again, much shorter: "
                            "fewer and briefer entries, the most important first, and "
                            "complete JSON only."
                        ),
                    }
                )
                continue
            try:
                parsed = schema.model_validate_json(_unfence(raw))
            except ValidationError as exc:
                last_error = exc
                log.warning(
                    "llm.invalid_output", model=model, attempt=attempt, errors=exc.error_count()
                )
                # Append correction history; never rewrite the original system
                # and user messages. Besides preserving the exact evidence the
                # model saw, this keeps the longest possible recurring prefix
                # eligible for Scaleway's automatic token cache on the retry.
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

            return parsed, self._call_result(
                response, model=model, started=started, attempt=attempt
            )

        raise LlmError(f"{model} produced invalid output twice: {last_error}")

    def _call_result(
        self, response: Any, *, model: str, started: float, attempt: int
    ) -> CallResult:
        """What one successful call cost, in tokens, money and time.

        A missing usage block is a provider contract violation, not optionality:
        without token counts the call cannot be priced, an unpriced call reads
        as free, and the spend cap is disarmed.
        """
        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)
        if prompt_tokens is None or completion_tokens is None:
            raise LlmError(f"{model} returned no token usage; cannot price the call")
        details = getattr(usage, "prompt_tokens_details", None)
        cached = getattr(details, "cached_tokens", None)
        if cached is None and isinstance(details, dict):
            cached = details.get("cached_tokens")
        return CallResult(
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_prompt_tokens=int(cached) if isinstance(cached, int) else None,
            provider=(
                getattr(response, "provider", None)
                or ("deepseek" if is_deepseek(self.settings.llm_api_base) else None)
                or ("scaleway" if is_scaleway(self.settings.llm_api_base) else None)
            ),
            cost_usd=_response_cost(
                response,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cached_prompt_tokens=(int(cached) if isinstance(cached, int) else None),
                api_base=self.settings.llm_api_base,
            ),
            latency_ms=int((time.monotonic() - started) * 1000),
            attempts=attempt + 1,
        )

    def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        """Embed a batch of texts.

        Production uses OVHcloud's OpenAI-compatible endpoint; local
        development may use TEI. The base URL is exact and includes ``/v1`` so
        provider-specific path prefixes are not guessed by the client.
        """
        key = self.settings.embeddings_api_key
        if self.settings.environment != "local" and key is None:
            raise LlmError("No embedding API key configured")
        if self.settings.embeddings_api_format == "ovh_text2vec":
            # OVH's hosted BGE-M3 endpoint is not OpenAI-compatible: it exposes
            # one text at a time at /api/text2vec and returns the raw vector.
            headers = {"Authorization": f"Bearer {key.get_secret_value()}"} if key else {}
            vectors = []
            for text in texts:
                ovh_response = httpx.post(
                    self.settings.embeddings_api_base.rstrip("/"),
                    headers=headers,
                    json={"inputs": text},
                    timeout=self.settings.request_timeout_seconds,
                )
                ovh_response.raise_for_status()
                vector = ovh_response.json()
                vectors.append(vector if isinstance(vector, list) else vector["embedding"])
        else:
            response = litellm.embedding(
                model=f"openai/{model or self.settings.model_embedding}",
                input=texts,
                api_base=self.settings.embeddings_api_base.rstrip("/"),
                # TEI needs no credential, but the OpenAI-compatible client insists
                # on a value. Hosted endpoints must configure their own key.
                api_key=(key.get_secret_value() if key is not None else "not-required"),
                timeout=self.settings.request_timeout_seconds,
            )
            vectors = [item["embedding"] for item in response.data]
        # Shape is checked, not trusted. A server that drops or reorders items
        # would otherwise zip every article to the wrong vector downstream, and a
        # wrong base URL that happens to answer OpenAI-shaped JSON would be
        # indistinguishable from success.
        if len(vectors) != len(texts):
            raise LlmError(
                f"embedding service returned {len(vectors)} vectors for {len(texts)} texts"
            )
        want = self.settings.embedding_dim
        bad = [len(v) for v in vectors if len(v) != want]
        if bad:
            raise LlmError(
                f"embedding dimension {bad[0]} != configured {want} "
                f"for {self.settings.model_embedding}"
            )
        return vectors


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


def sampling_profile(settings: Settings) -> str:
    """`qwen` or `none`: which family's sampling advice applies to this deployment."""
    if settings.llm_sampling_profile != "auto":
        return settings.llm_sampling_profile
    name = settings.model_synthesis.lower()
    if "qwen" in name:
        return "qwen"
    if "glm" in name:
        return "glm"
    return "none"


def is_openrouter(api_base: str) -> bool:
    return "openrouter.ai" in api_base.lower()


def is_scaleway(api_base: str) -> bool:
    return "api.scaleway.ai" in api_base.lower()


def is_deepseek(api_base: str) -> bool:
    return "api.deepseek.com" in api_base.lower()


def _response_cost(
    response: object,
    *,
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    cached_prompt_tokens: int | None = None,
    api_base: str | None = None,
) -> float | None:
    """The call's cost in USD, from the most authoritative source available.

    1. The provider's own figure on the response -- OpenRouter's `usage.cost`.
       That is the bill itself, so it wins.
    2. DeepSeek's official time- and cache-aware tariff, because its response
       carries usage but no price and LiteLLM's catalog is static.
    3. litellm's price map, for providers it knows.
    4. Our own rate table, for gateways neither of the above can price.
    """
    usage = getattr(response, "usage", None)
    provider_cost = getattr(usage, "cost", None)
    if isinstance(provider_cost, (int, float)) and not isinstance(provider_cost, bool):
        return float(provider_cost)
    if api_base is not None and is_deepseek(api_base):
        # DeepSeek reports token and cache usage, but not a dollar amount.  Use
        # its official time-dependent tariff before LiteLLM's static catalog.
        return cost_usd(
            model,
            prompt_tokens,
            completion_tokens,
            cached_prompt_tokens=cached_prompt_tokens,
            created_at=datetime.now(UTC),
        )
    try:
        return float(litellm.completion_cost(completion_response=response))
    except Exception as exc:  # noqa: BLE001  # litellm has no price for this model; our own rate table answers, and says so if it cannot
        log.debug("llm.provider_cost_unavailable", model=model, error=type(exc).__name__)
        return cost_usd(model, prompt_tokens, completion_tokens)
