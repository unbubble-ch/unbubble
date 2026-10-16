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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal

import httpx
import structlog

from unbubble_core.config import Settings, get_settings
from unbubble_core.jev import SAME, JevAnswer, JevClient, JevError, question, same_occurrence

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


#: What a score answers. ``same_event`` is the symmetric clustering question;
#: ``about`` is the commentary linker's directed one, an opinion piece read
#: against the reports of a story. A cross-encoder answers both with one
#: relevance score; Jev is asked each in its own words.
Relation = Literal["same_event", "about"]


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
        self._document_count = 0
        self._total_tokens = 0
        self._cost_usd = 0.0
        self._count_lock = threading.Lock()
        self._jev = JevClient(self.settings) if self._is_jev else None

    @property
    def _is_jev(self) -> bool:
        return self.settings.reranker_api_format == "jev"

    @property
    def model(self) -> str:
        """The cache key of every stored score, so a Jev score never reads as a
        cross-encoder's: the two scales share no thresholds."""
        return self.settings.pair_score_model

    @property
    def parallel(self) -> int:
        """How many scoring calls a caller may run abreast: one for a paced
        cross-encoder, several for Jev."""
        return self.settings.jev_concurrency if self._is_jev else 1

    @property
    def cost_usd(self) -> float:
        """Provider-reported spend, where the provider reports one (Jev does)."""
        return self._cost_usd

    @property
    def total_tokens(self) -> int:
        """Provider-reported tokens consumed by this client instance."""
        return self._total_tokens

    @property
    def requests(self) -> int:
        """HTTP requests this client instance has made, for callers with a budget."""
        return self._request_count

    @property
    def documents(self) -> int:
        """Documents sent across those requests; the ratio to `requests` is the
        throughput the grouping in `rerank_edges` is responsible for."""
        return self._document_count

    #: Candidates per HTTP request. The chunk exists because
    #: text-embeddings-inference rejects a request body over about 2 MB with
    #: `413 Payload Too Large`, and when articles carried full bodies a single
    #: story's member texts crossed that line: `link_commentary` failed three
    #: times in a row on 2026-08-27 and took the whole hourly run red. It was 32
    #: then. The reranker text is title plus teaser now, a few hundred
    #: characters, so 128 documents are well under 100 KB. Infomaniak's API
    #: reference recommends against more than 1,000 documents per request and
    #: truncates each to `max_tokens_per_doc` (default 4096); the service
    #: answered a 256-document request in 1.4 s when probed on 2026-09-15. The
    #: account limits requests, not documents, so a larger chunk is throughput.
    #: Doing it here means no caller can forget.
    BATCH = 128

    def score(
        self, query: str, candidates: list[str], relation: Relation = "same_event"
    ) -> list[RerankResult]:
        """Score one article against many candidates.

        One logical call, several HTTP requests when the candidate list is long.
        Indices in the result refer to the *full* ``candidates`` list, so callers
        never see the batching.
        """
        if not candidates:
            return []
        if self._is_jev:
            return self._score_jev(query, candidates, relation)
        results: list[RerankResult] = []
        for start in range(0, len(candidates), self.BATCH):
            chunk = candidates[start : start + self.BATCH]
            self._document_count += len(chunk)
            for item in self._post(query, chunk):
                results.append(
                    RerankResult(index=start + int(item["index"]), score=float(item["score"]))
                )
        return results

    def _score_jev(
        self, query: str, candidates: list[str], relation: Relation
    ) -> list[RerankResult]:
        """Each candidate is its own yes/no question against a state holding the
        query once. Chunks run in parallel; any failed chunk fails the call, as
        a short answer from the cross-encoder does."""
        size = max(1, self.settings.jev_pair_batch)
        chunks = [
            (start, candidates[start : start + size]) for start in range(0, len(candidates), size)
        ]

        def ask_for(name: str) -> dict[str, Any]:
            if relation == "same_event":
                return same_occurrence("anchor", name)
            return question("about", c=name)

        def score(answer: JevAnswer, name: str) -> float:
            return answer.probability(name, SAME) if relation == "same_event" else answer.noul(name)

        def ask(chunk: tuple[int, list[str]]) -> list[RerankResult]:
            start, texts = chunk
            assert self._jev is not None
            state = {"anchor": query, "candidates": {f"c{i}": t for i, t in enumerate(texts)}}
            questions = {f"c{i}": ask_for(f"candidates.c{i}") for i in range(len(texts))}
            try:
                answer = self._jev.ask(state, questions)
            except JevError as exc:
                raise RerankerUnavailableError(str(exc)) from exc
            with self._count_lock:
                self._request_count += 1
                self._document_count += len(texts)
                self._total_tokens += answer.result.prompt_tokens or 0
                self._cost_usd += answer.result.cost_usd or 0.0
            return [
                RerankResult(index=start + i, score=score(answer, f"c{i}"))
                for i in range(len(texts))
            ]

        if len(chunks) == 1:
            return ask(chunks[0])
        with ThreadPoolExecutor(max_workers=self.settings.jev_concurrency) as pool:
            return [r for part in pool.map(ask, chunks) for r in part]

    @property
    def _hosted(self) -> bool:
        """The Cohere-compatible hosted API, as against a local TEI.

        Every difference between the two -- auth, payload shape, response shape,
        pacing and retries -- hangs off this one answer.
        """
        return self.settings.reranker_api_format == "cohere_v2"

    def _build_request(self, query: str, texts: list[str]) -> tuple[dict[str, str], dict[str, Any]]:
        """Headers and body for one request, in whichever format is configured."""
        headers: dict[str, str] = {}
        key = self.settings.reranker_api_key
        if self._hosted and key is None:
            raise RerankerUnavailableError("No reranker API key configured")
        if key is not None:
            headers["Authorization"] = f"Bearer {key.get_secret_value()}"
        if self._hosted:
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
        return headers, payload

    def _rate_limit_delay(self, exc: httpx.HTTPStatusError, attempt: int) -> float:
        """How long to wait after a 429.

        The longer of the provider's own figure and our escalating backoff: a
        provider that names a delay knows its limit better than a fixed
        schedule, and a header we cannot read must not shorten the wait.
        """
        retry_after = exc.response.headers.get("Retry-After")
        try:
            provider_delay = float(retry_after) if retry_after is not None else 0.0
        except ValueError:
            provider_delay = 0.0
        return max(provider_delay, self._backoff(attempt))

    def _backoff(self, attempt: int) -> float:
        """Escalating wait before a transient failure is tried again."""
        return self.settings.reranker_rate_limit_backoff_seconds * (attempt + 1)

    def _send(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> httpx.Response:
        """POST, retrying only what a later attempt can fix.

        Transient answers -- the hosted account's 429, a gateway's 5xx, a
        dropped connection -- are tried again with an escalating wait. On
        2026-09-15 two 502s from the hosted service each killed a ten-minute
        linker step that then started from zero; a retry thirty seconds later
        would have cost thirty seconds. Everything else becomes
        RerankerUnavailableError at once, because a 4xx will not improve by
        waiting and the caller's only correct response to an unreachable
        reranker is to fail rather than degrade.
        """
        attempts = self.settings.reranker_rate_limit_retries + 1
        for attempt in range(attempts):
            if self._hosted:
                _pace_hosted(self.settings.reranker_min_interval_seconds)
            try:
                response = httpx.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=self.settings.request_timeout_seconds * 3,
                )
                response.raise_for_status()
                return response
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                transient = status == 429 or status >= 500
                if not transient or attempt == attempts - 1:
                    raise RerankerUnavailableError(f"{url}: {exc}") from exc
                if status == 429:
                    delay = self._rate_limit_delay(exc, attempt)
                else:
                    delay = self._backoff(attempt)
                log.warning(
                    "reranker.transient_error",
                    status=status,
                    attempt=attempt + 1,
                    sleeping_seconds=delay,
                )
                time.sleep(delay)
            except httpx.TransportError as exc:
                if attempt == attempts - 1:
                    raise RerankerUnavailableError(f"{url}: {exc}") from exc
                delay = self._backoff(attempt)
                log.warning(
                    "reranker.transient_error",
                    error=type(exc).__name__,
                    attempt=attempt + 1,
                    sleeping_seconds=delay,
                )
                time.sleep(delay)
            except Exception as exc:
                raise RerankerUnavailableError(f"{url}: {exc}") from exc
        raise AssertionError(  # pragma: no cover - the loop always attempts at least once
            "reranker request loop made no attempt"
        )

    def _record_usage(self, body: Any) -> None:
        """Accumulate provider-reported tokens, and log progress now and then."""
        usage = body.get("usage") if isinstance(body, dict) else None
        total_tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        if isinstance(total_tokens, int):
            self._total_tokens += total_tokens
        self._request_count += 1
        if self._request_count % 50 == 0:
            log.info(
                "reranker.progress",
                requests=self._request_count,
                total_tokens=self._total_tokens,
            )

    def _results(self, url: str, body: Any, expected: int) -> list[dict[str, Any]]:
        """Both response formats reduced to TEI's index/score shape.

        A short answer is refused rather than passed on: an unscored pair
        silently means "no edge", and the story it belonged to would never form.
        """
        if self._hosted:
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
        if indices != list(range(expected)):
            raise RerankerUnavailableError(
                f"{url}: returned {len(data)} scores for {expected} texts "
                f"(indices {indices[:5]}...)"
            )
        return data

    def _post(self, query: str, texts: list[str]) -> list[dict[str, Any]]:
        url = f"{self.settings.reranker_api_base.rstrip('/')}/rerank"
        headers, payload = self._build_request(query, texts)
        response = self._send(url, headers, payload)
        try:
            body = response.json()
        except Exception as exc:
            raise RerankerUnavailableError(f"{url}: invalid JSON response") from exc
        self._record_usage(body)
        return self._results(url, body, len(texts))

    def health(self) -> bool:
        try:
            if self._is_jev:
                return len(self.score("health", ["health"])) == 1
            if self._hosted:
                # Hosted Cohere APIs do not expose TEI's /health route. A tiny
                # real request verifies DNS, auth, product id and model access.
                return len(self._post("health", ["health"])) == 1
            url = f"{self.settings.reranker_api_base.rstrip('/')}/health"
            return httpx.get(url, timeout=5).status_code == 200
        except Exception:  # noqa: BLE001  # a health probe reports reachability; raising would defeat it
            return False
