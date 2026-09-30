"""Qdrant access.

Two rules from docs/ARCHITECTURE.md 6, both enforced here rather than by convention:

1. **The payload holds `article_id`, `outlet_id`, `language` and
   `published_at`. Nothing else.** No title, no teaser, no text. Qdrant is a
   similarity index, not a second copy of the display store, and certainly not
   a way around the analysis-store boundary.
2. **Qdrant is derived data and is never backed up.** Everything here must be
   reconstructible by re-running the embed asset over Postgres.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog
from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import Language

log = structlog.get_logger(__name__)

#: The complete, closed set of payload keys. Anything else is a bug.
PAYLOAD_KEYS = frozenset({"article_id", "outlet_id", "language", "published_at"})


@dataclass(frozen=True, slots=True)
class ArticlePoint:
    article_id: uuid.UUID
    outlet_id: uuid.UUID
    language: Language
    published_at: datetime | None
    vector: list[float]

    def payload(self) -> dict[str, Any]:
        return {
            "article_id": str(self.article_id),
            "outlet_id": str(self.outlet_id),
            "language": self.language.value,
            "published_at": self.published_at.isoformat() if self.published_at else None,
        }


@dataclass(frozen=True, slots=True)
class Neighbour:
    article_id: uuid.UUID
    outlet_id: uuid.UUID
    language: Language
    score: float


class VectorStore:
    """Thin wrapper. Collection name and dimension are config."""

    def __init__(
        self, settings: Settings | None = None, client: QdrantClient | None = None
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client or QdrantClient(
            url=self.settings.qdrant_url,
            api_key=(
                self.settings.qdrant_api_key.get_secret_value()
                if self.settings.qdrant_api_key
                else None
            ),
        )

    @property
    def collection(self) -> str:
        return self.settings.qdrant_collection

    def _configured_dim(self) -> int | None:
        """The vector width the existing collection was created with."""
        info = self.client.get_collection(self.collection)
        params = info.config.params.vectors
        if params is None or isinstance(params, dict):
            # Not a shape this code ever creates. Returning None here used to
            # skip the dimension check entirely and keep a collection of unknown
            # width; a model change then surfaced as a 400 mid-run.
            raise RuntimeError(
                f"Qdrant collection {self.collection!r} has an unexpected vector config: {params!r}"
            )
        return int(params.size)

    def ensure_collection(self, *, recreate: bool = False) -> None:
        """Create the collection, recreating it if the vector width changed.

        Changing the embedding model changes the vector width, and Qdrant
        rejects the mismatch with a 400 halfway through a run. Since this is
        derived data that a backfill rebuilds, the right response is to drop
        and re-embed rather than to fail and wait for someone to notice.
        """
        exists = self.client.collection_exists(self.collection)
        if exists and not recreate:
            existing = self._configured_dim()
            if existing is not None and existing != self.settings.embedding_dim:
                log.warning(
                    "qdrant.dimension_changed",
                    collection=self.collection,
                    existing=existing,
                    wanted=self.settings.embedding_dim,
                    action="recreating; the embed asset will refill it",
                )
                recreate = True
        if exists and recreate:
            self.client.delete_collection(self.collection)
            exists = False
        if not exists:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=qmodels.VectorParams(
                    size=self.settings.embedding_dim,
                    distance=qmodels.Distance.COSINE,
                ),
            )
            # Needed for the rolling-window filter during clustering.
            self.client.create_payload_index(
                self.collection, "published_at", qmodels.PayloadSchemaType.DATETIME
            )
            self.client.create_payload_index(
                self.collection, "language", qmodels.PayloadSchemaType.KEYWORD
            )
            log.info("qdrant.collection_created", name=self.collection)

    def upsert(self, points: list[ArticlePoint]) -> int:
        if not points:
            return 0
        for point in points:
            leaked = set(point.payload()) - PAYLOAD_KEYS
            if leaked:
                raise ValueError(f"payload may not contain {sorted(leaked)}")
        self.client.upsert(
            collection_name=self.collection,
            points=[
                qmodels.PointStruct(
                    # The article id *is* the point id, so re-embedding an
                    # article overwrites rather than duplicates it.
                    id=str(point.article_id),
                    vector=point.vector,
                    payload=point.payload(),
                )
                for point in points
            ],
        )
        return len(points)

    def delete(self, article_ids: list[uuid.UUID]) -> int:
        """Drop the points of articles that no longer exist in Postgres.

        Retrieval already skips a neighbour it cannot find in the database, so
        an orphan is not wrong, only wasteful: it takes one of the thirty
        neighbour slots a live article could have had.
        """
        if not article_ids:
            return 0
        self.client.delete(
            collection_name=self.collection,
            points_selector=qmodels.PointIdsList(points=[str(i) for i in article_ids]),
        )
        return len(article_ids)

    def vector_of(self, article_id: uuid.UUID) -> list[float] | None:
        """One article's stored vector, or None if it was never embedded.

        Returning None rather than raising: an article missing from Qdrant is a
        normal state -- it may have arrived since the last `embed` run -- and a
        caller looking for neighbours can simply skip it.
        """
        found = self.client.retrieve(
            collection_name=self.collection,
            ids=[str(article_id)],
            with_vectors=True,
        )
        if not found or found[0].vector is None:
            return None
        return list(found[0].vector)  # type: ignore[arg-type]

    def neighbours(
        self,
        vector: list[float],
        *,
        limit: int = 30,
        since: datetime | None = None,
        exclude_article_id: uuid.UUID | None = None,
        score_threshold: float | None = None,
    ) -> list[Neighbour]:
        """Nearest articles, restricted to the rolling window."""
        conditions: list[qmodels.Condition] = []
        if since is not None:
            conditions.append(
                qmodels.FieldCondition(
                    key="published_at",
                    range=qmodels.DatetimeRange(gte=since),
                )
            )
        query_filter = qmodels.Filter(must=conditions) if conditions else None

        found = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            limit=limit + (1 if exclude_article_id else 0),
            query_filter=query_filter,
            score_threshold=score_threshold,
            with_payload=True,
        ).points

        results: list[Neighbour] = []
        for hit in found:
            payload = hit.payload or {}
            article_id = uuid.UUID(str(payload["article_id"]))
            if exclude_article_id is not None and article_id == exclude_article_id:
                continue
            results.append(
                Neighbour(
                    article_id=article_id,
                    outlet_id=uuid.UUID(str(payload["outlet_id"])),
                    language=Language(payload["language"]),
                    score=float(hit.score),
                )
            )
        return results[:limit]

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            # "Misconfigured collection name" and "genuinely empty index" must
            # not report the same number to a health check.
            raise RuntimeError(f"Qdrant collection {self.collection!r} does not exist")
        return int(self.client.count(self.collection, exact=True).count)
