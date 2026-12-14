"""Jev as the pair scorer and as a decision client.

What must hold whichever backend scores pairs: indices span the caller's whole
list, an unanswered pair is refused rather than read as "no edge", a failure
surfaces as the reranker being unavailable, and Jev scores are cached under
Jev's model id so they are never read against the cross-encoder's thresholds.
"""

from typing import Any

import httpx
import pytest

from unbubble_core.config import Settings
from unbubble_core.jev import (
    QUESTIONS,
    JevClient,
    JevError,
    question,
    questions,
    same_occurrence_version,
)
from unbubble_core.rerank import Reranker, RerankerUnavailableError


def _settings(**kw: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        reranker_api_format="jev",
        jev_api_key="secret",
        **{"jev_pair_batch": 4, "reranker_rate_limit_retries": 0, **kw},
    )


def _answer(questions: dict[str, Any], p: float = 0.7) -> httpx.Response:
    def one(q: dict[str, Any] | None) -> dict[str, Any]:
        if q is not None and q.get("type") == "choice":
            options = list(q["criteria"])
            rest = (1 - p) / (len(options) - 1)
            probs = {o: (p if i == 0 else rest) for i, o in enumerate(options)}
            return {
                "type": "choice",
                "choice": options[0],
                "confidence": 0.5,
                "probabilities": probs,
            }
        return {"type": "noul", "noul": p}

    return httpx.Response(
        200,
        json={
            "model": "typesafe/jev-1.14-20261014",
            "answers": {k: one(q) for k, q in questions.items()},
            "usage": {"input_tokens": 400, "output_tokens": 20, "cost": 0.0000168},
            "provider": "TypeSafe",
        },
    )


def test_the_key_is_required_where_jev_is_called_not_where_it_is_described() -> None:
    described = Settings(_env_file=None, decisions_backend="jev", reranker_api_format="jev")  # type: ignore[call-arg]
    assert described.decisions_backend == "jev", "the API reads the switches without the key"
    with pytest.raises(JevError, match="UNBUBBLE_JEV_API_KEY"):
        JevClient(described)
    with pytest.raises(JevError, match="UNBUBBLE_JEV_API_KEY"):
        Reranker(described)


def test_jev_scores_are_cached_under_jev_model() -> None:
    settings = _settings()
    key = f"typesafe/jev-1.14:{same_occurrence_version()}"
    assert settings.pair_score_model == key
    assert Reranker(settings).model == key
    assert Settings(_env_file=None).pair_score_model == "bge-reranker-v2-m3"  # type: ignore[call-arg]


def test_pairs_are_chunked_asked_as_questions_and_reindexed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(_settings())
    bodies: list[dict[str, Any]] = []

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        bodies.append(json)
        assert headers["Authorization"] == "Bearer secret"
        assert json["provider"] == {"data_collection": "deny"}
        return _answer(json["questions"])

    assert reranker._jev is not None
    monkeypatch.setattr(reranker._jev._http, "post", fake_post)
    results = reranker.score("anchor text", [f"c {i}" for i in range(10)])

    assert sorted(len(b["questions"]) for b in bodies) == [2, 4, 4]
    assert all(b["state"]["anchor"] == "anchor text" for b in bodies)
    assert sorted(r.index for r in results) == list(range(10))
    assert all(r.score == pytest.approx(0.7) for r in results), "the score is P(same occurrence)"
    assert all(q["type"] == "choice" for b in bodies for q in b["questions"].values())
    assert reranker.documents == 10
    assert reranker.cost_usd == pytest.approx(3 * 0.0000168)


def test_directed_question_is_asked_in_its_own_words(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(_settings())
    seen: list[str] = []

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        seen.extend(q["instructions"] for q in json["questions"].values())
        return _answer(json["questions"])

    assert reranker._jev is not None
    monkeypatch.setattr(reranker._jev._http, "post", fake_post)
    reranker.score("opinion piece", ["report"], relation="about")
    assert seen and seen[0].startswith("Is `anchor` about the occurrence")


def test_an_unanswered_question_is_a_failure(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(_settings())

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        first = next(iter(json["questions"]))
        return _answer({first: None})

    assert reranker._jev is not None
    monkeypatch.setattr(reranker._jev._http, "post", fake_post)
    with pytest.raises(RerankerUnavailableError, match="unanswered"):
        reranker.score("a", ["b", "c"])


def test_a_client_error_is_not_retried(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = JevClient(_settings(reranker_rate_limit_retries=3))
    calls = 0

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": {"message": "bad"}})

    monkeypatch.setattr(client._http, "post", fake_post)
    with pytest.raises(JevError, match="400"):
        client.ask("state", {"q": {"type": "noul", "instructions": "?", "criteria": {}}})
    assert calls == 1


def test_every_question_the_code_asks_is_in_the_published_file() -> None:
    assert set(QUESTIONS) <= set(questions())
    filled = question("relation", candidate="candidates.c4")["instructions"]
    assert "`candidates.c4`" in filled and "{" not in filled


def test_switching_pair_scoring_moves_every_pair_threshold_to_jev_scale() -> None:
    cross = Settings(_env_file=None)  # type: ignore[call-arg]
    jev = _settings()
    assert jev.rerank_threshold == jev.jev_rerank_threshold != cross.rerank_threshold
    assert jev.story_attach_threshold == jev.jev_story_attach_threshold
    assert jev.cluster_distance_cut == jev.jev_cluster_distance_cut
    assert jev.commentary_event_min == jev.jev_commentary_event_min


def test_ovh_systemone_posts_directly_without_openrouter_provider_and_prices_tokens(
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    ovh_url = "https://oai.endpoints.kepler.ai.cloud.ovh.net/api/v1/systemone"
    client = JevClient(
        _settings(
            jev_api_base=ovh_url,
            jev_model="clef-flash",
        )
    )
    seen: list[tuple[str, dict[str, Any]]] = []

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        seen.append((url, json))
        return httpx.Response(
            200,
            json={
                "model": "clef-flash",
                "answers": {"q": {"type": "noul", "noul": 0.72}},
                "usage": {"input_tokens": 500, "output_tokens": 0},
            },
        )

    monkeypatch.setattr(client._http, "post", fake_post)
    answer = client.ask("state", {"q": {"type": "noul", "instructions": "?", "criteria": {}}})

    assert len(seen) == 1
    assert seen[0][0] == ovh_url
    assert "provider" not in seen[0][1]
    assert seen[0][1]["model"] == "clef-flash"
    assert answer.noul("q") == pytest.approx(0.72)
    assert answer.result.cost_usd == pytest.approx(500 * 0.04 / 1_000_000)


def test_rate_limit_honours_ovh_ratelimit_reset_header(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = JevClient(_settings(reranker_rate_limit_retries=2))
    slept: list[float] = []
    calls = 0

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429,
                headers={"ratelimit-reset": "23"},
                json={"message": "API rate limit exceeded"},
            )
        return _answer(json["questions"])

    monkeypatch.setattr(client._http, "post", fake_post)
    monkeypatch.setattr("unbubble_core.jev.time.sleep", slept.append)

    answer = client.ask("state", {"q": {"type": "noul", "instructions": "?", "criteria": {}}})
    assert answer.noul("q") == pytest.approx(0.7)
    assert slept == [pytest.approx(23.5)]
