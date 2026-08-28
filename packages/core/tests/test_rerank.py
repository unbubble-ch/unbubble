"""The reranker client batches transparently.

text-embeddings-inference returns 413 for bodies over ~2 MB. A story with a
dozen full-text members crossed it, and `link_commentary` failed three times in
a row on the first scheduled run of 2026-08-27. Batching belongs in the client
so no caller can forget; indices must still refer to the caller's full list.
"""

from typing import Any

from unbubble_core.config import Settings
from unbubble_core.rerank import Reranker


def test_long_candidate_lists_are_split_and_reindexed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(Settings(_env_file=None))  # type: ignore[call-arg]
    calls: list[list[str]] = []

    def fake_post(query: str, texts: list[str]) -> list[dict[str, Any]]:
        calls.append(texts)
        return [{"index": i, "score": 0.5} for i in range(len(texts))]

    monkeypatch.setattr(reranker, "_post", fake_post)
    results = reranker.score("q", [f"text {i}" for i in range(70)])

    assert [len(c) for c in calls] == [32, 32, 6]
    assert [r.index for r in results] == list(range(70)), "indices must span the full list"


def test_empty_candidates_make_no_request(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    reranker = Reranker(Settings(_env_file=None))  # type: ignore[call-arg]

    def never(*args: object) -> list[dict[str, Any]]:
        raise AssertionError("must not call the service")

    monkeypatch.setattr(reranker, "_post", never)
    assert reranker.score("q", []) == []
