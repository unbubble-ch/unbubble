"""A shared rate limit is a queue to join, not a failure to report."""

from types import SimpleNamespace
from typing import Any, ClassVar

import litellm
import pytest
from litellm.exceptions import RateLimitError
from pydantic import BaseModel

from unbubble_core.config import Settings
from unbubble_core.llm import client as client_mod
from unbubble_core.llm.client import LlmClient, LlmError


class Answer(BaseModel):
    headline: str


def _response(payload: str, finish_reason: str = "stop") -> Any:
    """The shape of the bits of a litellm response this client reads."""

    class Message:
        content = payload

    class Choice:
        message = Message()

    Choice.finish_reason = finish_reason  # type: ignore[attr-defined]

    class Response:
        choices: ClassVar[list[Choice]] = [Choice()]
        # Providers always report usage; the client now refuses a call without it.
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5)

    return Response()


@pytest.fixture(autouse=True)
def _no_pacing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pacing is real seconds; the tests assert on behaviour, not on the clock."""
    monkeypatch.setattr(client_mod.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(client_mod, "_last_call_at", 0.0)


def _settings(**over: Any) -> Settings:
    # Keep these unit tests independent of a developer's .env (and of any
    # repository-level Actions variables).  The client only needs a value to
    # get past its credential guard; requests are mocked below.
    return Settings(
        _env_file=None,
        UNBUBBLE_LLM_API_KEY="sk-test",
        llm_min_interval_seconds=0.0,
        **over,
    )


def test_a_rate_limit_is_waited_out_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    """The live failure: 30 requests per minute, and every call site reported
    the model as broken when it had never been asked."""
    calls = {"n": 0}

    def fake(**_kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] < 3:
            raise RateLimitError(message="Rate limit exceeded", llm_provider="openai", model="m")
        return _response('{"headline": "Fertig"}')

    monkeypatch.setattr(litellm, "completion", fake)
    got, _result = LlmClient(_settings()).structured(
        model="openai/m", system="s", user="u", schema=Answer
    )
    assert got.headline == "Fertig"
    assert calls["n"] == 3


def test_a_persistent_rate_limit_still_surfaces(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retrying forever would hang the run. After the budget it is the caller's
    problem again, and the caller knows how to dead-letter."""

    def always(**_kwargs: Any) -> Any:
        raise RateLimitError(message="nope", llm_provider="openai", model="m")

    monkeypatch.setattr(litellm, "completion", always)
    client = LlmClient(_settings(llm_rate_limit_retries=2))
    with pytest.raises(RateLimitError):
        client.structured(model="openai/m", system="s", user="u", schema=Answer)


def test_other_provider_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """A timeout or a 500 is a real failure. Retrying it here would hide it
    from the dead-letter queue that exists to show it."""
    calls = {"n": 0}

    def boom(**_kwargs: Any) -> Any:
        calls["n"] += 1
        raise TimeoutError("upstream gone")

    monkeypatch.setattr(litellm, "completion", boom)
    client = LlmClient(_settings())
    with pytest.raises(TimeoutError):
        client.structured(model="openai/m", system="s", user="u", schema=Answer)
    assert calls["n"] == 1


def test_schema_retry_appends_history_without_changing_the_cacheable_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[list[dict[str, str]]] = []
    responses = iter((_response('{"wrong": true}'), _response('{"headline": "Fertig"}')))

    def fake(**kwargs: Any) -> Any:
        requests.append([dict(message) for message in kwargs["messages"]])
        return next(responses)

    monkeypatch.setattr(litellm, "completion", fake)
    got, result = LlmClient(_settings()).structured(
        model="openai/m",
        system="stable system",
        user="stable instructions then variable data",
        schema=Answer,
    )

    assert got.headline == "Fertig"
    assert result.attempts == 2
    assert requests[1][:2] == requests[0]
    assert len(requests[1]) == 4


def test_json_object_mode_still_validates_and_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> Any:
        requests.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        return _response('{"wrong": true}' if len(requests) == 1 else '{"headline": "Fertig"}')

    monkeypatch.setattr(litellm, "completion", fake)
    answer, result = LlmClient(_settings()).structured(
        model="openai/m", system="s", user="u", schema=Answer, response_format="json_object"
    )
    assert answer.headline == "Fertig"
    assert result.attempts == 2
    assert all(r["response_format"] == {"type": "json_object"} for r in requests)
    assert requests[1]["messages"][:2] == requests[0]["messages"]


def test_official_deepseek_chat_uses_json_object_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> Any:
        requests.append(kwargs)
        return _response('{"headline": "Fertig"}')

    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://api.deepseek.com")
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-flash")
    monkeypatch.setattr(litellm, "completion", fake)
    answer, _result = LlmClient(_settings()).structured(
        model="openai/deepseek-flash", system="Return JSON.", user="u", schema=Answer
    )
    assert answer.headline == "Fertig"
    assert requests[0]["response_format"] == {"type": "json_object"}


def test_calls_are_paced_to_the_allowed_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pacing is what stops the burst happening at all; the retry only covers
    what pacing cannot see, since the limit is shared per account."""
    slept: list[float] = []
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(client_mod.time, "monotonic", lambda: 1000.0)
    monkeypatch.setattr(client_mod, "_last_call_at", 1000.0)
    monkeypatch.setattr(litellm, "completion", lambda **_k: _response('{"headline": "x"}'))

    LlmClient(
        Settings(_env_file=None, UNBUBBLE_LLM_API_KEY="sk-test", llm_min_interval_seconds=2.0)
    ).structured(model="openai/m", system="s", user="u", schema=Answer)
    assert slept == [2.0]


def test_a_missing_key_fails_once_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pipeline spent over a day sending a batch an hour with no credential,
    because the gateway's answer ("token is not from a valid issuer") reads like
    a rotated key rather than an absent one."""
    called = {"n": 0}
    monkeypatch.setattr(litellm, "completion", lambda **_k: called.__setitem__("n", 1))
    for name in ("UNBUBBLE_LLM_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None, llm_min_interval_seconds=0.0)
    assert settings.llm_api_key is None, "the fixture must start with no key"
    client = LlmClient(settings)
    with pytest.raises(LlmError, match="No LLM API key configured"):
        client.structured(model="openai/m", system="s", user="u", schema=Answer)
    assert called["n"] == 0, "no request should leave the process"


def test_a_blank_env_var_does_not_shadow_a_real_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Compose passes optional variables as `${NAME:-}`, so an unset one arrives
    as an empty string. It used to win the AliasChoices race against the real
    key and silently disable inference."""
    monkeypatch.setenv("UNBUBBLE_LLM_API_KEY", "")
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-real")
    monkeypatch.setenv("OPENAI_API_BASE_URL", "https://gateway.example/api/")
    settings = Settings(_env_file=None)
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "sk-real"
    assert settings.llm_api_base == "https://gateway.example/api/"


def test_production_embeddings_require_their_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://u:p@postgres:5432/db",
        qdrant_url="http://qdrant:6333",
        embeddings_api_base="https://embeddings.example/v1",
        reranker_api_base="https://reranker.example/v2",
        sentry_dsn="https://public@example/1",
    )
    monkeypatch.setattr(
        litellm,
        "embedding",
        lambda **_kwargs: pytest.fail("must fail before making a provider request"),
    )
    client = LlmClient(settings)
    with pytest.raises(LlmError, match="No embedding API key configured"):
        client.embed(["text"])


class TestUnfence:
    """A markdown fence around the JSON must not read as a malformed answer.

    This is not a cosmetic tolerance. Measured on 2026-08-25, before `_unfence`
    existed: 387 of 753 perspective calls failed (51.4%), every one on a fence
    and nothing else. Each cost two model attempts, then produced a synthesis
    with no perspective paragraphs -- a hard guardrail failure -- which cost a
    `synthesize_retry` as well. One delimiter accounted for roughly a third of
    all inference time and 16 of 22 story rejections.
    """

    def test_a_json_tagged_fence_is_stripped(self) -> None:
        from unbubble_core.llm.client import _unfence

        assert _unfence('```json\n{"text": "a", "quote": null}\n```') == (
            '{"text": "a", "quote": null}'
        )

    def test_an_untagged_fence_is_stripped(self) -> None:
        from unbubble_core.llm.client import _unfence

        assert _unfence('```\n{"a": 1}\n```') == '{"a": 1}'

    def test_reasoning_before_the_fence_is_discarded(self) -> None:
        """The configured model is an Apertus `-thinking` variant, so prose
        ahead of the payload is its normal register, not a malfunction."""
        from unbubble_core.llm.client import _unfence

        raw = 'Ich denke kurz nach.\n```json\n{"a": 1}\n```\nFertig.'
        assert _unfence(raw) == '{"a": 1}'

    def test_plain_json_is_returned_untouched(self) -> None:
        """The overwhelmingly common case must not be reshaped at all."""
        from unbubble_core.llm.client import _unfence

        raw = '{"text": "unangetastet", "quote": null}'
        assert _unfence(raw) is raw or _unfence(raw) == raw

    def test_genuinely_broken_output_is_left_to_fail(self) -> None:
        """`_unfence` must not rescue anything. Malformed output has to keep
        raising, or the guardrails lose their meaning."""
        from unbubble_core.llm.client import _unfence

        assert _unfence("not json at all") == "not json at all"
        # A fence containing rubbish stays rubbish -- unwrapped, still invalid.
        assert _unfence("```json\nnot json\n```") == "not json"

    def test_an_empty_fence_falls_back_to_the_original(self) -> None:
        from unbubble_core.llm.client import _unfence

        assert _unfence("```json\n\n```") == "```json\n\n```"


# -- pricing and request shaping across providers -----------------------------


class _Usage:
    def __init__(self, cost: float | None) -> None:
        self.prompt_tokens = 10
        self.completion_tokens = 5
        if cost is not None:
            self.cost = cost


class _Response:
    def __init__(self, cost: float | None) -> None:
        self.usage = _Usage(cost)


def test_the_providers_own_cost_figure_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(litellm, "completion_cost", lambda **_kw: 99.0)
    assert (
        client_mod._response_cost(
            _Response(cost=0.0042), model="openai/x", prompt_tokens=10, completion_tokens=5
        )
        == 0.0042
    )


def test_without_a_provider_figure_the_rate_table_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(**_kw: Any) -> float:
        raise ValueError("unknown model")

    monkeypatch.setattr(litellm, "completion_cost", boom)
    cost = client_mod._response_cost(
        _Response(cost=None),
        model="openai/qwen/qwen3.5-122b-a10b-fp8",
        prompt_tokens=1_000_000,
        completion_tokens=0,
    )
    assert cost == 0.40


def test_openrouter_asks_for_usage_and_low_reasoning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The base URL and model carry aliases, so they are set the way a deployment
    # sets them -- through the environment -- rather than by field name. The
    # routing lists are deployment values too, so they are pinned here.
    monkeypatch.setenv("UNBUBBLE_LLM_OPENROUTER_PROVIDER_IGNORE", "[]")
    monkeypatch.setenv("UNBUBBLE_LLM_OPENROUTER_PROVIDER_ORDER", "[]")
    monkeypatch.setenv("OPENAI_API_BASE_URL", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("UNBUBBLE_LLM_REASONING", "low")  # .env may say otherwise
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek/deepseek-v4-flash-0731")
    body = client_mod.LlmClient(_settings())._completion_kwargs()["extra_body"]
    assert body["usage"] == {"include": True}
    assert body["reasoning"] == {"effort": "low"}
    assert body["provider"] == {"require_parameters": True}
    # Qwen's sampling advice does not travel with a DeepSeek call.
    assert "presence_penalty" not in body
    assert "top_k" not in body


def test_qwen_keeps_its_sampling_profile_and_template_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_BASE_URL", "https://api.infomaniak.com/1/ai/x/openai/v1")
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://api.infomaniak.com/1/ai/x/openai/v1")
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "Qwen/Qwen3.5-122B-A10B-FP8")
    kwargs = client_mod.LlmClient(_settings())._completion_kwargs()
    body = kwargs["extra_body"]
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["presence_penalty"] == 1.0
    assert kwargs["top_p"] == 0.8
    assert "usage" not in body


def test_scaleway_uses_its_documented_no_reasoning_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "UNBUBBLE_LLM_API_BASE",
        "https://api.scaleway.ai/project-id/v1",
    )
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-v4-flash-0731")
    body = client_mod.LlmClient(_settings())._completion_kwargs()["extra_body"]
    assert body["reasoning_effort"] == "none"
    assert "chat_template_kwargs" not in body


def test_scaleway_reasoning_can_be_enabled_explicitly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "UNBUBBLE_LLM_API_BASE",
        "https://api.scaleway.ai/project-id/v1",
    )
    monkeypatch.setenv("UNBUBBLE_LLM_DISABLE_THINKING", "false")
    monkeypatch.setenv("UNBUBBLE_LLM_REASONING", "high")
    body = client_mod.LlmClient(_settings())._completion_kwargs()["extra_body"]
    assert body["reasoning_effort"] == "high"


def test_official_deepseek_disables_thinking_with_its_native_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://api.deepseek.com")
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-flash")
    body = client_mod.LlmClient(_settings())._completion_kwargs()["extra_body"]
    assert body["thinking"] == {"type": "disabled"}
    assert "chat_template_kwargs" not in body


def test_mistral_uses_reasoning_effort_and_omits_chat_template_kwargs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://api.mistral.ai/v1")
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-v4-1-flash-1017")
    body = client_mod.LlmClient(_settings())._completion_kwargs()["extra_body"]
    assert body["reasoning_effort"] == "none"
    assert "chat_template_kwargs" not in body


def test_auto_profile_follows_the_model_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "Qwen/Qwen3.5-122B-A10B-FP8")
    assert client_mod.sampling_profile(_settings()) == "qwen"
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek/deepseek-v4-flash-0731")
    assert client_mod.sampling_profile(_settings()) == "none"


def test_glm_profile_forces_zai_sampling_and_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_BASE_URL", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "z-ai/glm-5.3-flash")
    monkeypatch.setenv("UNBUBBLE_LLM_OPENROUTER_PROVIDER_IGNORE", '["together"]')
    monkeypatch.setenv("UNBUBBLE_LLM_REASONING", "low")  # .env may say otherwise
    monkeypatch.delenv("UNBUBBLE_LLM_TEMPERATURE", raising=False)
    # Explicitly override a developer's .env: this test is about the GLM
    # profile, not the machine it happens to run on.
    monkeypatch.setenv("UNBUBBLE_LLM_OPENROUTER_PROVIDER_ORDER", "[]")
    kwargs = client_mod.LlmClient(_settings())._completion_kwargs()
    assert kwargs["temperature"] == 1.0
    assert kwargs["top_p"] == 1.0
    assert kwargs["extra_body"]["provider"] == {"require_parameters": True, "ignore": ["together"]}
    assert kwargs["extra_body"]["reasoning"] == {"effort": "low"}


def test_reasoning_off_is_still_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_BASE_URL", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("UNBUBBLE_LLM_API_BASE", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("UNBUBBLE_LLM_REASONING", "off")
    body = client_mod.LlmClient(_settings())._completion_kwargs()["extra_body"]
    assert body["reasoning"] == {"enabled": False}


def test_a_cut_off_answer_is_asked_for_again_shorter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The token bound breaks the JSON; asking for corrected JSON gets the same
    length again. The provider says `length`, and the retry asks for less."""
    client = LlmClient(Settings(_env_file=None))  # type: ignore[call-arg]
    answers = iter(
        [
            _response('{"headline": "Ein sehr langer Anfang, der nie', finish_reason="length"),
            _response('{"headline": "Kurz"}'),
        ]
    )
    seen: list[list[dict[str, str]]] = []

    def fake_completion(**kwargs: Any) -> Any:
        seen.append(list(kwargs["messages"]))
        return next(answers)

    monkeypatch.setattr(client, "_completion", fake_completion)

    parsed, result = client.structured(model="openai/test", system="s", user="u", schema=Answer)

    assert parsed.headline == "Kurz"
    assert result.attempts == 2
    follow_up = seen[1]
    assert follow_up[2]["role"] == "assistant", "the cut-off answer stays in the conversation"
    assert "cut off" in follow_up[3]["content"] and "shorter" in follow_up[3]["content"]


def test_two_cut_offs_fail_the_call_and_say_why(monkeypatch: pytest.MonkeyPatch) -> None:
    client = LlmClient(Settings(_env_file=None))  # type: ignore[call-arg]
    monkeypatch.setattr(
        client, "_completion", lambda **_kw: _response('{"headline": "…', finish_reason="length")
    )

    with pytest.raises(LlmError) as raised:
        client.structured(model="openai/test", system="s", user="u", schema=Answer)
    assert "cut off at the token bound" in str(raised.value), "countable in llm_call.error"
