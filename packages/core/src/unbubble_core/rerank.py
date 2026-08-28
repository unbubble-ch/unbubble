"""Cross-encoder reranking: "are these two articles about the same event?"

The bi-encoder in ``unbubble_core.vectors`` retrieves candidates; this decides
between them. The split matters because cosine similarity cannot do the second
job at all -- measured over real clusters it scores genuine pairs 0.845 and
unrelated ones 0.843 (docs/decisions/0002).

Served by text-embeddings-inference, which exposes ``/rerank`` as
query-against-many. That shape suits us: one call scores an article against all
of its retrieved candidates.
"""

from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from unbubble_core.config import Settings, get_settings

log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RerankResult:
    index: int
    score: float


class RerankerUnavailableError(RuntimeError):
    """The reranker service is not reachable.

    Raised rather than silently falling back to cosine: cosine cannot tell a
    story from a junk cluster, so degrading to it would quietly publish
    incoherent stories. Better to fail the asset and leave the last good
    clustering in place.
    """


class Reranker:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def model(self) -> str:
        return self.settings.model_reranker

    #: Candidates per HTTP request. text-embeddings-inference rejects a request
    #: body over about 2 MB with `413 Payload Too Large`, and once articles
    #: carried full bodies a single story's member texts crossed that line:
    #: `link_commentary` failed three times in a row on 2026-08-27 (the first
    #: scheduled run on the rebuilt image) and took the whole hourly run red.
    #: `rerank_edges` had chunked at 32 for the same reason; doing it here means
    #: no caller can forget.
    BATCH = 32

    def score(self, query: str, candidates: list[str]) -> list[RerankResult]:
        """Score one article against many candidates.

        One logical call, several HTTP requests when the candidate list is long.
        Indices in the result refer to the *full* ``candidates`` list, so callers
        never see the batching.
        """
        if not candidates:
            return []
        results: list[RerankResult] = []
        for start in range(0, len(candidates), self.BATCH):
            chunk = candidates[start : start + self.BATCH]
            for item in self._post(query, chunk):
                results.append(
                    RerankResult(index=start + int(item["index"]), score=float(item["score"]))
                )
        return results

    def _post(self, query: str, texts: list[str]) -> list[dict[str, Any]]:
        url = f"{self.settings.reranker_api_base.rstrip('/')}/rerank"
        try:
            response = httpx.post(
                url,
                json={"query": query, "texts": texts, "raw_scores": False},
                timeout=self.settings.request_timeout_seconds * 3,
            )
            response.raise_for_status()
        except Exception as exc:
            raise RerankerUnavailableError(f"{url}: {exc}") from exc
        data: list[dict[str, Any]] = response.json()
        indices = sorted(int(item["index"]) for item in data)
        if indices != list(range(len(texts))):
            # A partial answer would silently mean "no edge" for the unscored
            # pairs, and the story they belonged to would never form.
            raise RerankerUnavailableError(
                f"{url}: returned {len(data)} scores for {len(texts)} texts "
                f"(indices {indices[:5]}...)"
            )
        return data

    def health(self) -> bool:
        try:
            url = f"{self.settings.reranker_api_base.rstrip('/')}/health"
            return httpx.get(url, timeout=5).status_code == 200
        except Exception:  # noqa: BLE001  # a health probe reports reachability; raising would defeat it
            return False
