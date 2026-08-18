"""Cross-encoder reranking: "are these two articles about the same event?"

The bi-encoder in ``perspekt_core.vectors`` retrieves candidates; this decides
between them. The split matters because cosine similarity cannot do the second
job at all -- measured over real clusters it scores genuine pairs 0.845 and
unrelated ones 0.843 (docs/decisions/0002).

Served by text-embeddings-inference, which exposes ``/rerank`` as
query-against-many. That shape suits us: one call scores an article against all
of its retrieved candidates.
"""

from dataclasses import dataclass

import httpx
import structlog

from perspekt_core.config import Settings, get_settings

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

    def score(self, query: str, candidates: list[str]) -> list[RerankResult]:
        """Score one article against many candidates in a single call."""
        if not candidates:
            return []
        url = f"{self.settings.reranker_api_base.rstrip('/')}/rerank"
        try:
            response = httpx.post(
                url,
                json={"query": query, "texts": candidates, "raw_scores": False},
                timeout=self.settings.request_timeout_seconds * 3,
            )
            response.raise_for_status()
        except Exception as exc:
            raise RerankerUnavailableError(f"{url}: {exc}") from exc

        return [
            RerankResult(index=int(item["index"]), score=float(item["score"]))
            for item in response.json()
        ]

    def health(self) -> bool:
        try:
            url = f"{self.settings.reranker_api_base.rstrip('/')}/health"
            return httpx.get(url, timeout=5).status_code == 200
        except Exception:
            return False
