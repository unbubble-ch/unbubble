"""The reranker client batches transparently.

text-embeddings-inference returns 413 for bodies over ~2 MB. A story with a
dozen full-text members crossed it, and `link_commentary` failed three times in
a row on the first scheduled run of 2026-08-27. Batching belongs in the client
so no caller can forget; indices must still refer to the caller's full list.
"""

from typing import Any

import httpx
import pytest

from unbubble_core import rerank as rerank_mod
from unbubble_core.config import Settings
from unbubble_core.rerank import Reranker, RerankerUnavailableError


def test_long_candidate_lists_are_split_and_reindexed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(Settings(_env_file=None))  # type: ignore[call-arg]
    calls: list[list[str]] = []

    def fake_post(query: str, texts: list[str]) -> list[dict[str, Any]]:
        calls.append(texts)
        return [{"index": i, "score": 0.5} for i in range(len(texts))]

    monkeypatch.setattr(reranker, "_post", fake_post)
    results = reranker.score("q", [f"text {i}" for i in range(300)])

    assert [len(c) for c in calls] == [128, 128, 44]
    assert [r.index for r in results] == list(range(300)), "indices must span the full list"
    assert reranker.documents == 300


def test_empty_candidates_make_no_request(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(Settings(_env_file=None))  # type: ignore[call-arg]

    def never(*args: object) -> list[dict[str, Any]]:
        raise AssertionError("must not call the service")

    monkeypatch.setattr(reranker, "_post", never)
    assert reranker.score("q", []) == []


def test_infomaniak_cohere_request_and_response(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        reranker_api_base="https://api.infomaniak.test/2/ai/42/cohere/v2",
        reranker_api_key="secret",
        reranker_api_format="cohere_v2",
        reranker_min_interval_seconds=0,
        model_reranker="BAAI/bge-reranker-v2-m3",
    )
    captured: dict[str, Any] = {}

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        captured.update(url=url, **kwargs)
        return httpx.Response(
            200,
            json={
                "usage": {"total_tokens": 123},
                "results": [
                    {"index": 1, "relevance_score": 0.25},
                    {"index": 0, "relevance_score": 0.75},
                ],
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    reranker = Reranker(settings)
    results = reranker.score("query", ["first", "second"])

    assert captured["url"].endswith("/cohere/v2/rerank")
    assert captured["headers"] == {"Authorization": "Bearer secret"}
    assert captured["json"] == {
        "query": "query",
        "documents": ["first", "second"],
        "model": "BAAI/bge-reranker-v2-m3",
        "top_n": 2,
    }
    assert [(result.index, result.score) for result in results] == [(1, 0.25), (0, 0.75)]
    assert reranker.total_tokens == 123


def test_infomaniak_health_uses_authenticated_canary(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(_env_file=None, reranker_api_format="cohere_v2")  # type: ignore[call-arg]
    reranker = Reranker(settings)
    monkeypatch.setattr(reranker, "_post", lambda query, texts: [{"index": 0, "score": 1.0}])
    assert reranker.health()


def test_infomaniak_requires_a_key() -> None:
    settings = Settings(_env_file=None, reranker_api_format="cohere_v2")  # type: ignore[call-arg]
    reranker = Reranker(settings)
    with pytest.raises(RerankerUnavailableError, match="No reranker API key"):
        reranker.score("query", ["candidate"])


def test_hosted_calls_are_paced(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        reranker_api_format="cohere_v2",
        reranker_api_key="secret",
        reranker_min_interval_seconds=1.1,
    )
    slept: list[float] = []
    monkeypatch.setattr(rerank_mod, "_last_hosted_call_at", 100.0)
    monkeypatch.setattr(rerank_mod.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(rerank_mod.time, "sleep", slept.append)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **_kwargs: httpx.Response(
            200,
            json={"results": [{"index": 0, "relevance_score": 1.0}]},
            request=httpx.Request("POST", url),
        ),
    )

    Reranker(settings).score("query", ["candidate"])

    assert slept == [pytest.approx(1.1)]


def test_429_retries_only_the_throttled_request(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        reranker_api_format="cohere_v2",
        reranker_api_key="secret",
        reranker_min_interval_seconds=0,
        reranker_rate_limit_backoff_seconds=10,
        reranker_rate_limit_retries=2,
    )
    responses = iter(
        [
            httpx.Response(
                429,
                headers={"Retry-After": "12"},
                request=httpx.Request("POST", "https://reranker.test/rerank"),
            ),
            httpx.Response(
                200,
                json={"results": [{"index": 0, "relevance_score": 0.75}]},
                request=httpx.Request("POST", "https://reranker.test/rerank"),
            ),
        ]
    )
    calls = 0

    def fake_post(_url: str, **_kwargs: Any) -> httpx.Response:
        nonlocal calls
        calls += 1
        return next(responses)

    slept: list[float] = []
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(rerank_mod.time, "sleep", slept.append)

    results = Reranker(settings).score("query", ["candidate"])

    assert calls == 2
    assert slept == [12.0]
    assert results[0].score == 0.75


def _hosted_settings(retries: int = 2) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        reranker_api_format="cohere_v2",
        reranker_api_key="secret",
        reranker_min_interval_seconds=0,
        reranker_rate_limit_backoff_seconds=10,
        reranker_rate_limit_retries=retries,
    )


def _post_sequence(monkeypatch: pytest.MonkeyPatch, *responses: httpx.Response) -> list[float]:
    """Queue answers for httpx.post and capture the waits between attempts."""
    queue = iter(responses)
    monkeypatch.setattr(httpx, "post", lambda _url, **_kwargs: next(queue))
    slept: list[float] = []
    monkeypatch.setattr(rerank_mod.time, "sleep", slept.append)
    return slept


def _response(status: int, **kwargs: Any) -> httpx.Response:
    return httpx.Response(
        status, request=httpx.Request("POST", "https://reranker.test/rerank"), **kwargs
    )


def test_a_gateway_error_is_retried_with_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two 502s from the hosted service each killed a ten-minute step on
    2026-09-15; a second attempt thirty seconds later is what they deserved."""
    slept = _post_sequence(
        monkeypatch,
        _response(502, text="Bad Gateway"),
        _response(200, json={"results": [{"index": 0, "relevance_score": 0.4}]}),
    )

    results = Reranker(_hosted_settings()).score("query", ["candidate"])

    assert results[0].score == 0.4
    assert slept == [10.0]


def test_a_client_error_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    slept = _post_sequence(monkeypatch, _response(400, text="bad request"))

    with pytest.raises(RerankerUnavailableError):
        Reranker(_hosted_settings()).score("query", ["candidate"])
    assert slept == []


def test_persistent_gateway_errors_exhaust_the_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    slept = _post_sequence(monkeypatch, _response(503), _response(503), _response(503))

    with pytest.raises(RerankerUnavailableError):
        Reranker(_hosted_settings(retries=2)).score("query", ["candidate"])
    assert slept == [10.0, 20.0], "escalating, and no wait after the last attempt"
