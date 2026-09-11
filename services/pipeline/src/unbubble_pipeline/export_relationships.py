"""``python -m unbubble_pipeline.export_relationships`` -- the methodology
page's two "graph relations" figures: the embedding space, and cosine against
the reranker.

Neither figure can be built from Postgres alone -- both need the article
vectors, which live only in Qdrant, and the API is never given a path to
Qdrant (CLAUDE.md's two-store architecture is about full text, but the same
instinct applies: the API reads Postgres, the pipeline reads Qdrant). So this
script does the one thing only the pipeline can do -- read real vectors for a
real, recent sample -- and writes back only what is already display-safe: a
2D position, a language, a title, two scores, a boolean. No vector and no
article body crosses into either output table.

Both tables are full-replace snapshots (CLAUDE.md 4: clusters are disposable
and rebuildable, and so is this). A daily Dagster asset refreshes them. The
export keeps the previous snapshot when the current window is too thin or the
vector store is temporarily unavailable, because these figures illustrate the
method and do not have to be to-the-minute current to do that.
"""

from __future__ import annotations

import random
import sys
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import Language, StoryStatus
from unbubble_core.models import (
    Article,
    EmbeddingMapPoint,
    PairRelationshipSample,
    PairScore,
    Story,
    StoryArticle,
)
from unbubble_core.vectors import VectorStore

#: A week is `cluster_window_days` (the "is this the same event" horizon) plus
#: enough slack that the scatter is not just one day's news. Capped so the
#: figure stays a figure: nobody reads 5,000 overlapping points, and UMAP on a
#: window this size runs in a few seconds.
WINDOW_DAYS = 7
MAX_POINTS = 500
MAX_PAIRS = 250

RNG_SEED = 20260831

#: UMAP's own knobs, held fixed and named here rather than left as the
#: library's defaults, so a change to either is a deliberate, reviewable
#: decision rather than whatever a version bump ships. `n_neighbors` trades
#: local detail against global shape; at 500 points there is not enough data
#: to ask for more structure than the default already assumes.
UMAP_N_NEIGHBORS = 15
UMAP_MIN_DIST = 0.1


def _fetch_vectors(store: VectorStore, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[float]]:
    """Same chunking `clustering.py` uses; duplicated rather than imported
    because that function lives on a Dagster asset module, not a shared one."""
    vectors: dict[uuid.UUID, list[float]] = {}
    for start in range(0, len(ids), 256):
        chunk = ids[start : start + 256]
        for point in store.client.retrieve(
            collection_name=store.collection, ids=[str(i) for i in chunk], with_vectors=True
        ):
            if point.vector is not None:
                vectors[uuid.UUID(str(point.id))] = list(point.vector)  # type: ignore[arg-type]
    return vectors


def project_2d(vectors: dict[uuid.UUID, list[float]]) -> dict[uuid.UUID, tuple[float, float]]:
    """UMAP to two dimensions.

    Not the clustering decision (that happens in the full-dimensional space
    with a cross-encoder reranker on top, CLAUDE.md 4.4); this is a picture of
    the space the reranker works in, nothing more -- UMAP is a better picture
    than a linear projection (PCA, used here until 2026-08-31) precisely
    because it bends space to keep genuinely nearby points nearby, which is
    also the reason to say so plainly: a tight-looking group in this figure is
    UMAP's rendering of proximity, not evidence of what the reranker would
    decide about that group. `random_state` is fixed so re-running this script
    on the same vectors reproduces the same layout -- UMAP's default is
    stochastic, and a figure that rearranges itself on every export would be
    unreviewable.
    """
    if len(vectors) < UMAP_N_NEIGHBORS + 1:
        # UMAP needs more neighbours than points to look at; fall back to
        # nothing rather than to a misleading, degenerate projection when the
        # sampled window is too thin (a cold start, an unusually quiet week).
        return {}
    from umap import UMAP

    ids = list(vectors)
    matrix = np.array([vectors[i] for i in ids], dtype=np.float64)
    reducer = UMAP(
        n_components=2,
        n_neighbors=UMAP_N_NEIGHBORS,
        min_dist=UMAP_MIN_DIST,
        metric="cosine",
        random_state=RNG_SEED,
    )
    coords = reducer.fit_transform(matrix)
    return {
        article_id: (float(coords[i, 0]), float(coords[i, 1])) for i, article_id in enumerate(ids)
    }


def cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(va @ vb / denom) if denom else 0.0


def export_embedding_map(window_start: datetime, store: VectorStore | None = None) -> int:
    """``store`` is optional so the module stays runnable as a script; the
    Dagster asset hands in the one it was given."""
    store = store or VectorStore(get_settings())
    with session_scope() as session:
        articles = list(
            session.scalars(
                select(Article)
                .options(selectinload(Article.outlet))
                .where(Article.published_at >= window_start, Article.title != "")
            )
        )
        if len(articles) > MAX_POINTS:
            random.Random(RNG_SEED).shuffle(articles)  # noqa: S311  # a display sample, not a secret
            articles = articles[:MAX_POINTS]

        vectors = _fetch_vectors(store, [a.id for a in articles])
        coords = project_2d(vectors)
        # Keep the last usable snapshot through a temporary Qdrant outage or a
        # thin window. Replacing it with zero rows is how both live methodology
        # SVGs became blank while every application service remained healthy.
        if not coords:
            return 0

        # A story slug per article for stories that reached the candidate gate
        # or were published. Earlier pipeline stages are not yet a claim this
        # figure should make.
        story_slugs: dict[uuid.UUID, str] = {}
        if vectors:
            for article_id, slug in session.execute(
                select(StoryArticle.article_id, Story.slug)
                .join(Story, Story.id == StoryArticle.story_id)
                .where(
                    StoryArticle.article_id.in_(list(vectors)),
                    Story.status.in_((StoryStatus.PUBLISHED, StoryStatus.CANDIDATE)),
                )
            ):
                story_slugs[article_id] = slug

        session.execute(delete(EmbeddingMapPoint))
        written = 0
        for article in articles:
            if article.id not in coords:
                continue
            x, y = coords[article.id]
            session.add(
                EmbeddingMapPoint(
                    article_id=article.id,
                    x=x,
                    y=y,
                    language=article.language,
                    title=article.title,
                    outlet_slug=article.outlet.slug,
                    story_slug=story_slugs.get(article.id),
                )
            )
            written += 1
        return written


def export_pair_relationships(window_start: datetime, store: VectorStore | None = None) -> int:
    """Sample real `pair_score` rows, spanning the score range, not just recent ones.

    A random sample of reranker scores skews towards whatever the retrieval
    threshold admits most of, which is the boring middle. Stratifying across
    five score bands is what keeps the "genuine pairs 0.835, junk 0.032"
    story (CLAUDE.md 4.4) visible in the exported sample rather than diluted
    out of it.
    """
    store = store or VectorStore(get_settings())
    with session_scope() as session:
        rows = list(
            session.execute(
                select(PairScore.article_a_id, PairScore.article_b_id, PairScore.score).where(
                    PairScore.created_at >= window_start
                )
            )
        )
        if not rows:
            return 0

        by_band: dict[int, list[tuple[uuid.UUID, uuid.UUID, float]]] = defaultdict(list)
        for a, b, score in rows:
            by_band[min(4, int(score * 5))].append((a, b, score))
        rng = random.Random(RNG_SEED)  # noqa: S311  # a display sample, not a secret
        per_band = max(1, MAX_PAIRS // 5)
        sample: list[tuple[uuid.UUID, uuid.UUID, float]] = []
        for band_rows in by_band.values():
            rng.shuffle(band_rows)
            sample.extend(band_rows[:per_band])
        sample = sample[:MAX_PAIRS]

        article_ids = {a for a, _b, _s in sample} | {b for _a, b, _s in sample}
        vectors = _fetch_vectors(store, list(article_ids))

        languages: dict[uuid.UUID, Language] = {}
        for article_id, language in session.execute(
            select(Article.id, Article.language).where(Article.id.in_(article_ids))
        ):
            languages[article_id] = language
        story_of: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for article_id, story_id in session.execute(
            select(StoryArticle.article_id, StoryArticle.story_id).where(
                StoryArticle.article_id.in_(article_ids)
            )
        ):
            story_of[article_id].add(story_id)

        prepared: list[PairRelationshipSample] = []
        for article_a, article_b, score in sample:
            if article_a not in vectors or article_b not in vectors:
                continue
            prepared.append(
                PairRelationshipSample(
                    article_a_id=article_a,
                    article_b_id=article_b,
                    cosine=cosine(vectors[article_a], vectors[article_b]),
                    reranker_score=score,
                    same_story=bool(story_of[article_a] & story_of[article_b]),
                    cross_language=languages.get(article_a) != languages.get(article_b),
                )
            )
        if not prepared:
            return 0
        session.execute(delete(PairRelationshipSample))
        session.add_all(prepared)
        return len(prepared)


def main() -> int:
    days = WINDOW_DAYS
    if "--days" in sys.argv:
        days = int(sys.argv[sys.argv.index("--days") + 1])
    window_start = datetime.now(UTC) - timedelta(days=days)

    points = export_embedding_map(window_start)
    print(f"embedding_map_point: wrote {points} points from the last {days} days")
    pairs = export_pair_relationships(window_start)
    print(f"pair_relationship_sample: wrote {pairs} pairs from the last {days} days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
