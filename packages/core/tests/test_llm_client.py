"""A shared rate limit is a queue to join, not a failure to report."""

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


def _response(payload: str) -> Any:
    """The shape of the bits of a litellm response this client reads."""

    class Message:
        content = payload

    class Choice:
        message = Message()

    class Response:
        choices: ClassVar[list[Choice]] = [Choice()]
        usage = None

    return Response()


@pytest.fixture(autouse=True)
def _no_pacing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pacing is real seconds; the tests assert on behaviour, not on the clock."""
    monkeypatch.setattr(client_mod.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(client_mod, "_last_call_at", 0.0)


def _settings(**over: Any) -> Settings:
    return Settings(llm_min_interval_seconds=0.0, **over)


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
    with pytest.raises(RateLimitError):
        LlmClient(_settings(llm_rate_limit_retries=2)).structured(
            model="openai/m", system="s", user="u", schema=Answer
        )


def test_other_provider_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """A timeout or a 500 is a real failure. Retrying it here would hide it
    from the dead-letter queue that exists to show it."""
    calls = {"n": 0}

    def boom(**_kwargs: Any) -> Any:
        calls["n"] += 1
        raise TimeoutError("upstream gone")

    monkeypatch.setattr(litellm, "completion", boom)
    with pytest.raises(TimeoutError):
        LlmClient(_settings()).structured(model="openai/m", system="s", user="u", schema=Answer)
    assert calls["n"] == 1


def test_calls_are_paced_to_the_allowed_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pacing is what stops the burst happening at all; the retry only covers
    what pacing cannot see, since the limit is shared per account."""
    slept: list[float] = []
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(client_mod.time, "monotonic", lambda: 1000.0)
    monkeypatch.setattr(client_mod, "_last_call_at", 1000.0)
    monkeypatch.setattr(litellm, "completion", lambda **_k: _response('{"headline": "x"}'))

    LlmClient(Settings(llm_min_interval_seconds=2.0)).structured(
        model="openai/m", system="s", user="u", schema=Answer
    )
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
    with pytest.raises(LlmError, match="No LLM API key configured"):
        LlmClient(settings).structured(model="openai/m", system="s", user="u", schema=Answer)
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
