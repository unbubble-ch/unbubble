"""Cross-encoder reranking: "are these two articles about the same event?"

The bi-encoder in ``unbubble_core.vectors`` retrieves candidates; this decides
between them. The split matters because cosine similarity cannot do the second
job at all -- measured over real clusters it scores genuine pairs 0.845 and
unrelated ones 0.843 (docs/decisions/0002).

Production uses Infomaniak's Cohere-compatible API. Local development may use
text-embeddings-inference (TEI); both expose query-against-many, but their
payload and response field names differ.
"""

import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from unbubble_core.config import Settings, get_settings

log = structlog.get_logger(__name__)

_last_hosted_call_at = 0.0
_hosted_pace_lock = threading.Lock()


def _pace_hosted(min_interval: float) -> None:
    """Serialize hosted calls so the process stays below the account limit."""
    global _last_hosted_call_at
    if min_interval <= 0:
        return
    with _hosted_pace_lock:
        wait = _last_hosted_call_at + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_hosted_call_at = time.monotonic()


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
        self._request_count = 0
        self._total_tokens = 0

    @property
    def model(self) -> str:
        return self.settings.model_reranker

    @property
    def total_tokens(self) -> int:
        """Provider-reported tokens consumed by this client instance."""
        return self._total_tokens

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
        headers: dict[str, str] = {}
        key = self.settings.reranker_api_key
        if self.settings.reranker_api_format == "cohere_v2" and key is None:
            raise RerankerUnavailableError("No reranker API key configured")
        if key is not None:
            headers["Authorization"] = f"Bearer {key.get_secret_value()}"
        if self.settings.reranker_api_format == "cohere_v2":
            payload: dict[str, Any] = {
                "query": query,
                "documents": texts,
                "model": self.model,
                # A partial top_n answer would silently discard candidate
                # edges, so always request every score.
                "top_n": len(texts),
            }
        else:
            payload = {"query": query, "texts": texts, "raw_scores": False}
        response: httpx.Response | None = None
        attempts = (
            self.settings.reranker_rate_limit_retries + 1
            if self.settings.reranker_api_format == "cohere_v2"
            else 1
        )
        for attempt in range(attempts):
            if self.settings.reranker_api_format == "cohere_v2":
                _pace_hosted(self.settings.reranker_min_interval_seconds)
            try:
                response = httpx.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=self.settings.request_timeout_seconds * 3,
                )
                response.raise_for_status()
                break
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 429 or attempt == attempts - 1:
                    raise RerankerUnavailableError(f"{url}: {exc}") from exc
                retry_after = exc.response.headers.get("Retry-After")
                try:
                    provider_delay = float(retry_after) if retry_after is not None else 0.0
                except ValueError:
                    provider_delay = 0.0
                delay = max(
                    provider_delay,
                    self.settings.reranker_rate_limit_backoff_seconds * (attempt + 1),
                )
                log.warning(
                    "reranker.rate_limited",
                    attempt=attempt + 1,
                    sleeping_seconds=delay,
                )
                time.sleep(delay)
            except Exception as exc:
                raise RerankerUnavailableError(f"{url}: {exc}") from exc
        if response is None:  # pragma: no cover - loop always attempts at least once
            raise AssertionError("reranker request loop made no attempt")
        try:
            body = response.json()
        except Exception as exc:
            raise RerankerUnavailableError(f"{url}: invalid JSON response") from exc
        if isinstance(body, dict):
            usage = body.get("usage")
            if isinstance(usage, dict):
                total_tokens = usage.get("total_tokens")
                if isinstance(total_tokens, int):
                    self._total_tokens += total_tokens
        self._request_count += 1
        if self._request_count % 50 == 0:
            log.info(
                "reranker.progress",
                requests=self._request_count,
                total_tokens=self._total_tokens,
            )
        if self.settings.reranker_api_format == "cohere_v2":
            raw_results = body.get("results") if isinstance(body, dict) else None
            if not isinstance(raw_results, list):
                raise RerankerUnavailableError(f"{url}: response has no results array")
            data = [
                {"index": item["index"], "score": item["relevance_score"]} for item in raw_results
            ]
        elif isinstance(body, list):
            data = body
        else:
            raise RerankerUnavailableError(f"{url}: expected a TEI result array")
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
            if self.settings.reranker_api_format == "cohere_v2":
                # Hosted Cohere APIs do not expose TEI's /health route. A tiny
                # real request verifies DNS, auth, product id and model access.
                return len(self._post("health", ["health"])) == 1
            url = f"{self.settings.reranker_api_base.rstrip('/')}/health"
            return httpx.get(url, timeout=5).status_code == 200
        except Exception:  # noqa: BLE001  # a health probe reports reachability; raising would defeat it
            return False
