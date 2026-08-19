"""Phase 2: embeddings, clustering, and the story gate.

The embedding model was chosen by measurement, not preference: see
`docs/decisions/0002`. The short version is that every candidate model
retrieves perfectly at the k we actually query, so the choice came down to how
much room a similarity threshold has to live in.
"""

import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from dagster import AssetExecutionContext, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from perspekt_core.config import Settings, get_settings
from perspekt_core.enums import StoryStatus
from perspekt_core.models import Article, Cluster, ClusterMember, Story, StoryArticle
from perspekt_core.rerank import Reranker
from perspekt_core.vectors import ArticlePoint, VectorStore
from perspekt_pipeline.assets.ingestion import fetch_fulltext
from perspekt_pipeline.clustering import (
    ClusterParams,
    Edge,
    combined_score,
    group,
    ordered,
    score_pairs,
    syndication_groups,
)
from perspekt_pipeline.resources import LlmResource, PostgresResource
from perspekt_pipeline.slugs import story_slug

GROUP = "clustering"
RETRY = RetryPolicy(max_retries=2, delay=30)
EMBED_BATCH = 32

#: Rolling-digest and live-ticker headlines. They belong to a story but must
#: not *name* it: SRF and others publish roundups that mention several events,
#: and letting one anchor the slug produces permanent URLs like
#: "kulturnews-in-kurzform-zz-top-drummer-frank-beard". Extend as new formats
#: appear; being wrong here costs a slightly worse slug, nothing more.
_DIGEST_HEADLINE = re.compile(
    r"(?:\+\+\+|in kurzform|news aus dem|die neuesten entwicklungen"
    r"|live-?ticker|das wichtigste des tages|im ticker|ticker zum)",
    re.I,
)


def embeddable_text(article: Article) -> str:
    """What actually gets vectorised: headline plus teaser.

    Measured over the corpus this is a median of 49 tokens and never exceeded
    97, which is why the chosen model's 128-token limit does not bind.
    """
    return f"{article.title}. {article.teaser or ''}".strip()


@asset(group_name=GROUP, compute_kind="qdrant", deps=[fetch_fulltext], retry_policy=RETRY)
def embed(context: AssetExecutionContext, db: PostgresResource, llm: LlmResource) -> Output[int]:
    """Embed articles that are not yet in Qdrant.

    Qdrant holds only derived data and is never backed up; re-running this
    asset rebuilds it. The point payload is restricted to article_id,
    outlet_id, language and published_at -- nothing display-worthy, nothing
    full text (CLAUDE.md 6), enforced in ``perspekt_core.vectors``.
    """
    settings = get_settings()
    store = VectorStore(settings)
    store.ensure_collection()
    client = llm.client()

    window_start = datetime.now(UTC) - timedelta(days=settings.cluster_window_days)
    embedded = 0

    with db.session() as session:
        candidates = session.scalars(
            select(Article)
            .where(Article.published_at >= window_start, Article.title != "")
            .order_by(Article.published_at.desc())
        ).all()

        # Only embed what is missing: this asset runs hourly over a 7-day
        # window, so almost everything is already indexed.
        known = _existing_ids(store, [a.id for a in candidates])
        todo = [a for a in candidates if a.id not in known]
        context.log.info("%d articles in window, %d need embedding", len(candidates), len(todo))

        for start in range(0, len(todo), EMBED_BATCH):
            batch = todo[start : start + EMBED_BATCH]
            vectors = client.embed([embeddable_text(a) for a in batch])
            store.upsert(
                [
                    ArticlePoint(
                        article_id=a.id,
                        outlet_id=a.outlet_id,
                        language=a.language,
                        published_at=a.published_at,
                        vector=vector,
                    )
                    for a, vector in zip(batch, vectors, strict=True)
                ]
            )
            embedded += len(batch)

    return Output(
        embedded,
        metadata={
            "embedded": embedded,
            "model": settings.model_embedding,
            "points_total": store.count(),
        },
    )


def _existing_ids(store: VectorStore, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    found = store.client.retrieve(
        collection_name=store.collection,
        ids=[str(i) for i in ids],
        with_payload=False,
        with_vectors=False,
    )
    return {uuid.UUID(str(point.id)) for point in found}


@asset(group_name=GROUP, compute_kind="python", deps=[embed], retry_policy=RETRY)
def syndication_detect(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Collapse syndicated copies into one ``syndication_group_id``.

    Tamedia runs a shared central newsroom whose articles appear under many
    mastheads. Counting that once is what makes "7 Artikel, 3 Redaktionen"
    honest, and surfacing it is itself a media-literacy feature (CLAUDE.md 1.2).

    Near-duplicates are found the same way clusters are, but at a much higher
    threshold and only within one language: a translation is coverage of the
    same event, not a syndicated copy of the same text.
    """
    settings = get_settings()
    store = VectorStore(settings)
    window_start = datetime.now(UTC) - timedelta(days=settings.cluster_window_days)

    with db.session() as session:
        articles = session.scalars(
            select(Article)
            .options(selectinload(Article.outlet))
            .where(Article.published_at >= window_start, Article.title != "")
        ).all()
        by_id = {a.id: a for a in articles}
        vectors = _fetch_vectors(store, list(by_id))

        edges: list[Edge] = []
        seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for article_id, vector in vectors.items():
            article = by_id[article_id]
            for hit in store.neighbours(
                vector,
                limit=15,
                since=window_start,
                exclude_article_id=article_id,
                score_threshold=settings.syndication_similarity_threshold,
            ):
                other = by_id.get(hit.article_id)
                if other is None or other.language != article.language:
                    continue
                key = (min(article_id, hit.article_id), max(article_id, hit.article_id))
                if key in seen:
                    continue
                seen.add(key)
                edges.append(Edge(a=key[0], b=key[1], score=hit.score))

        groups = syndication_groups(edges, settings.syndication_similarity_threshold)

        members: dict[uuid.UUID, list[Article]] = defaultdict(list)
        for article_id, group_id in groups.items():
            members[group_id].append(by_id[article_id])

        # Reset first: a re-run must not leave an article in a group that no
        # longer exists.
        for article in articles:
            article.syndication_group_id = None
            article.is_syndication_primary = True

        grouped = multi = 0
        for group_id, group_members in members.items():
            if len(group_members) < 2:
                continue
            multi += 1
            # The earliest copy represents the group; the rest still display,
            # they just stop inflating the newsroom count.
            ordered = sorted(
                group_members,
                key=lambda a: a.published_at or datetime.now(UTC),
            )
            for index, article in enumerate(ordered):
                article.syndication_group_id = group_id
                article.is_syndication_primary = index == 0
                grouped += 1

    context.log.info("%d articles in %d syndication groups", grouped, multi)
    return Output(
        multi,
        metadata={
            "groups": multi,
            "articles_grouped": grouped,
            "threshold": settings.syndication_similarity_threshold,
        },
    )


@asset(group_name=GROUP, compute_kind="python", deps=[syndication_detect], retry_policy=RETRY)
def cluster_stories(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Group the rolling window into clusters. Deliberately boring.

    Qdrant supplies each article's nearest neighbours inside the window, which
    keeps the graph sparse; edges above the threshold are merged with
    union-find. Clusters are disposable and a backfill recreates them, which is
    exactly why published stories keep their own membership snapshot.
    """
    settings = get_settings()
    params = ClusterParams.from_settings(settings)
    store = VectorStore(settings)
    window_start = datetime.now(UTC) - timedelta(days=settings.cluster_window_days)

    with db.session() as session:
        articles = session.scalars(
            select(Article)
            .where(Article.published_at >= window_start, Article.title != "")
            .order_by(Article.published_at.desc())
        ).all()
        if not articles:
            return Output(0, metadata={"clusters": 0, "reason": "no articles in window"})

        by_id = {a.id: a for a in articles}
        vectors = _fetch_vectors(store, list(by_id))
        context.log.info(
            "clustering %d articles (%d with vectors), threshold %.2f",
            len(articles),
            len(vectors),
            settings.cluster_similarity_threshold,
        )

        candidates = _candidate_pairs(store, by_id, vectors, settings, window_start)
        edges, pair_scores, rerank_stats = _decide_edges(session, candidates, by_id, settings)
        grouping = group(
            list(by_id),
            edges,
            pair_scores,
            distance_cut=settings.cluster_distance_cut,
            max_cluster_size=settings.cluster_max_size,
        )

        # Clusters are rebuilt from scratch each run; published stories are not
        # touched, because they carry their own membership.
        session.query(ClusterMember).delete(synchronize_session=False)
        session.query(Cluster).filter(Cluster.story == None).delete(  # noqa: E711
            synchronize_session=False
        )
        session.flush()

        created = 0
        for members in grouping.clusters:
            cluster = Cluster(
                window_start=window_start,
                window_end=datetime.now(UTC),
                params_hash=params.hash(),
            )
            session.add(cluster)
            session.flush()
            for article_id in members:
                session.add(
                    ClusterMember(
                        cluster_id=cluster.id,
                        article_id=article_id,
                        similarity=grouping.membership_score.get(article_id, 0.0),
                    )
                )
            created += 1

    return Output(
        created,
        metadata={
            "clusters": created,
            "articles_in_window": len(articles),
            "candidate_pairs": len(candidates),
            "edges": len(edges),
            **rerank_stats,
            "size_histogram": MetadataValue.json(grouping.sizes),
            "params_hash": params.hash(),
            "threshold": settings.cluster_similarity_threshold,
        },
    )


def _fetch_vectors(store: VectorStore, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[float]]:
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


def _candidate_pairs(
    store: VectorStore,
    by_id: dict[uuid.UUID, Article],
    vectors: dict[uuid.UUID, list[float]],
    settings: Settings,
    window_start: datetime,
) -> dict[tuple[uuid.UUID, uuid.UUID], float]:
    """Retrieval stage: nearest neighbours per article, deduplicated to pairs.

    Recall is what matters here, not precision -- measured recall@30 is 1.00,
    and the cross-encoder decides which of these candidates survive.
    """
    candidates: dict[tuple[uuid.UUID, uuid.UUID], float] = {}
    floor = min(settings.cluster_similarity_threshold, settings.cluster_blob_threshold)
    for article_id, vector in vectors.items():
        for hit in store.neighbours(
            vector,
            limit=settings.cluster_neighbours,
            since=window_start,
            exclude_article_id=article_id,
            score_threshold=floor,
        ):
            if hit.article_id not in by_id:
                continue
            key = ordered(article_id, hit.article_id)
            candidates[key] = max(candidates.get(key, 0.0), hit.score)
    return candidates


def _decide_edges(
    session: Session,
    candidates: dict[tuple[uuid.UUID, uuid.UUID], float],
    by_id: dict[uuid.UUID, Article],
    settings: Settings,
) -> tuple[
    list[Edge],
    dict[tuple[uuid.UUID, uuid.UUID], float],
    dict[str, str | bool | float | int],
]:
    """Precision stage: which candidate pairs are actually the same event?

    Returns the surviving edges *and* every score, because the splitting stage
    needs the full picture rather than only the pairs that passed.
    """
    if not settings.rerank_enabled:
        # Cosine-only fallback. Documented as inadequate (it scores real pairs
        # 0.845 and junk pairs 0.843) and kept only for running without the
        # reranker service.
        edges = [
            Edge(
                a=a,
                b=b,
                score=combined_score(score, 0.0, entity_boost=settings.cluster_entity_boost),
            )
            for (a, b), score in candidates.items()
            if score >= settings.cluster_similarity_threshold
        ]
        return edges, dict(candidates), {"reranked": False}

    reranker = Reranker(settings)
    texts = {article_id: embeddable_text(article) for article_id, article in by_id.items()}
    scores = score_pairs(session, set(candidates), texts, reranker, batch=settings.rerank_batch)
    edges = [
        Edge(a=a, b=b, score=score)
        for (a, b), score in scores.items()
        if score >= settings.rerank_threshold
    ]
    kept = len(edges)
    return (
        edges,
        scores,
        {
            "reranked": True,
            "reranker": reranker.model,
            "rerank_threshold": settings.rerank_threshold,
            "pairs_rejected": len(scores) - kept,
        },
    )


@asset(group_name=GROUP, compute_kind="python", deps=[cluster_stories], retry_policy=RETRY)
def story_gate(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Promote clusters that clear the newsroom gate into stories.

    The gate counts distinct newsrooms reached through outlet -> newsroom, with
    syndication groups collapsed to one. A cluster of seven Tamedia mastheads
    carrying one text is one newsroom, not seven -- that is the whole point.
    """
    settings = get_settings()
    store = VectorStore(settings)
    promoted = skipped = 0

    with db.session() as session:
        clusters = session.scalars(
            select(Cluster)
            .options(
                selectinload(Cluster.members)
                .selectinload(ClusterMember.article)
                .selectinload(Article.outlet)
            )
            .where(Cluster.story == None)  # noqa: E711
        ).all()

        vectors = _fetch_vectors(
            store, [m.article_id for cluster in clusters for m in cluster.members]
        )
        for cluster in clusters:
            articles = [m.article for m in cluster.members]
            newsrooms = _distinct_newsrooms(articles)
            if len(newsrooms) < settings.story_gate_min_newsrooms:
                skipped += 1
                continue

            lead = _lead_article(articles, vectors)
            story = Story(
                cluster_id=cluster.id,
                slug=story_slug(lead.title, session),
                status=StoryStatus.CANDIDATE,
                newsroom_count=len(newsrooms),
                article_count=len(articles),
                language_coverage=sorted({a.language.value for a in articles}),
                first_published_at=min(
                    (a.published_at for a in articles if a.published_at),
                    default=datetime.now(UTC),
                ),
                last_activity_at=datetime.now(UTC),
            )
            session.add(story)
            session.flush()
            # Membership is snapshotted here, so a re-clustering backfill can
            # never change what a published story shows.
            for article in articles:
                session.add(StoryArticle(story_id=story.id, article_id=article.id))
            promoted += 1

        total = session.scalar(select(func.count()).select_from(Story)) or 0

    context.log.info("promoted %d clusters, %d below the gate", promoted, skipped)
    return Output(
        promoted,
        metadata={
            "promoted": promoted,
            "below_gate": skipped,
            "min_newsrooms": settings.story_gate_min_newsrooms,
            "stories_total": total,
        },
    )


def _distinct_newsrooms(articles: list[Article]) -> set[uuid.UUID]:
    """Newsrooms represented, counting each syndication group once."""
    newsrooms: set[uuid.UUID] = set()
    seen_groups: set[uuid.UUID] = set()
    for article in articles:
        group_id = article.syndication_group_id
        if group_id is not None:
            if group_id in seen_groups:
                continue
            seen_groups.add(group_id)
        newsrooms.add(article.outlet.newsroom_id)
    return newsrooms


def _lead_article(
    articles: list[Article], vectors: dict[uuid.UUID, list[float]] | None = None
) -> Article:
    """The article a story is named after, and therefore its permanent URL.

    The most *representative* headline, not the earliest one. Picking the
    earliest gave slugs like "kulturnews-in-kurzform-zz-top-drummer-frank-beard"
    because SRF publishes digest formats ("Kulturnews in Kurzform", "News aus
    dem Tennis") that arrive first and bury the actual story in a roundup.
    The headline nearest the cluster centroid is the one that describes what
    the cluster is about.
    """
    known = vectors or {}
    usable = [a for a in articles if a.id in known]
    if len(usable) > 1:
        import numpy as np

        matrix = np.asarray([known[a.id] for a in usable], dtype=np.float32)
        centroid = matrix.mean(axis=0)
        norm = np.linalg.norm(centroid)
        if norm > 0:
            closeness = matrix @ (centroid / norm)
            order = sorted(
                range(len(usable)),
                key=lambda i: (
                    bool(_DIGEST_HEADLINE.search(usable[i].title)),
                    -float(closeness[i]),
                    usable[i].published_at or datetime.max.replace(tzinfo=UTC),
                ),
            )
            return usable[order[0]]
    return sorted(
        articles,
        key=lambda a: (a.published_at or datetime.max.replace(tzinfo=UTC), -len(a.title)),
    )[0]


__all__ = [
    "cluster_stories",
    "embed",
    "embeddable_text",
    "story_gate",
    "syndication_detect",
]
