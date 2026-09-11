"""What gets vectorised, and what comes back out of Qdrant.

The two text builders are deliberately different shapes and the difference is
load-bearing, so they live side by side where a change to one is read next to
the other.
"""

from __future__ import annotations

import uuid

from unbubble_core.config import Settings
from unbubble_core.models import Article
from unbubble_core.vectors import VectorStore


def embeddable_text(article: Article) -> str:
    """Headline plus teaser -- what the *reranker* is given.

    Deliberately not the embedding input, which now carries the body as well.
    The reranker is a cross-encoder scoring one pair at a time, so doubling its
    input doubles the cost of the most expensive stage in the pipeline, and it
    was benchmarked and tuned on this shape (`docs/decisions/0002`). Changing
    both inputs at once would also have made the embedding result unattributable.
    """
    return f"{article.title}. {article.teaser or ''}".strip()


def embedding_text(article: Article, body: str | None, settings: Settings) -> str:
    """What gets vectorised: headline, teaser, and the start of the body.

    The body is the change that mattered. On title and teaser alone the
    embedding cannot tell three short news briefs from three articles about one
    event -- measured, it ranked a free-tickets notice above every reported
    article, inverting the connectedness score that selects single-article
    stories. With bodies the same comparison came out 12 of 12 the right way.

    Truncated rather than whole: the corpus mean is 3147 characters and one page
    runs to 56k, so a cap keeps a single pathological article from dominating a
    batch. `embedding_body_chars = 0` restores the old input exactly.
    """
    head = f"{article.title}. {article.teaser or ''}".strip()
    limit = settings.embedding_body_chars
    if not body or limit <= 0:
        return head
    return f"{head}\n\n{body[:limit].strip()}"


def existing_ids(store: VectorStore, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these articles Qdrant already holds a point for."""
    if not ids:
        return set()
    found = store.client.retrieve(
        collection_name=store.collection,
        ids=[str(i) for i in ids],
        with_payload=False,
        with_vectors=False,
    )
    return {uuid.UUID(str(point.id)) for point in found}


def fetch_vectors(store: VectorStore, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[float]]:
    """The vectors for these articles, silently short where none exist.

    Chunked because a retrieve of a whole window is a request large enough to
    be refused, and an article with no vector is an ordinary state rather than
    an error: it arrived after the last embedding pass, or its text was purged.
    The callers count the shortfall themselves, which is where it means
    something.
    """
    vectors: dict[uuid.UUID, list[float]] = {}
    for start in range(0, len(ids), 256):
        chunk = ids[start : start + 256]
        for point in store.client.retrieve(
            collection_name=store.collection,
            ids=[str(i) for i in chunk],
            with_vectors=True,
        ):
            if point.vector is not None:
                vectors[uuid.UUID(str(point.id))] = list(point.vector)  # type: ignore[arg-type]
    return vectors


__all__ = ["embeddable_text", "embedding_text", "existing_ids", "fetch_vectors"]
