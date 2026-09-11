"""Phase 2: embeddings, clustering, and the story gate.

The embedding model was chosen by measurement, not preference: see
`docs/decisions/0002`. The short version is that every candidate model
retrieves perfectly at the k we actually query, so the choice came down to how
much room a similarity threshold has to live in.
"""

import hashlib
import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from dagster import AssetExecutionContext, Failure, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import FulltextStatus, StoryStatus
from unbubble_core.models import (
    Article,
    ArticleContent,
    Cluster,
    ClusterMember,
    Outlet,
    Story,
    StoryArticle,
    StoryMerge,
)
from unbubble_core.ratings import (
    bucket_of,
    one_sided,
    one_sided_floor,
    rated_on_side,
    reachable_floor,
    single_region,
    title_head,
)
from unbubble_core.rerank import Reranker, RerankerUnavailableError
from unbubble_core.sources import distinct_newsrooms
from unbubble_core.topics import sport_share
from unbubble_core.vectors import ArticlePoint, VectorStore
from unbubble_pipeline.assets.ingestion import fetch_fulltext
from unbubble_pipeline.clustering import (
    ClusterParams,
    Edge,
    group,
    ordered,
    score_pairs,
    syndication_groups,
)
from unbubble_pipeline.clustering.commentary import candidates as commentary_candidates
from unbubble_pipeline.clustering.commentary import link_commentary as link_story_commentary
from unbubble_pipeline.clustering.commentary import published_stories
from unbubble_pipeline.clustering.singletons import choose as choose_singletons
from unbubble_pipeline.resources import (
    LlmResource,
    PostgresResource,
    RerankerResource,
    VectorStoreResource,
)
from unbubble_pipeline.slugs import neutral_slug

GROUP = "clustering"
RETRY = RetryPolicy(max_retries=2, delay=30)
#: Articles per embedding request. Must not exceed the embedding service's
#: `--max-client-batch-size`, which rejects a larger batch with a 413 rather than
#: splitting it -- 32 against a limit of 16 failed the whole asset. Sixteen
#: requests of up to ~4000 characters each is also a kinder shape for a 1024-token
#: model than thirty-two, and measured at 39 articles/s it is not the bottleneck.
EMBED_BATCH = 16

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


@asset(group_name=GROUP, compute_kind="qdrant", deps=[fetch_fulltext], retry_policy=RETRY)
def embed(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
    vector_store: VectorStoreResource,
) -> Output[int]:
    """Embed articles that are not yet in Qdrant.

    Qdrant holds only derived data and is never backed up; re-running this
    asset rebuilds it. The point payload is restricted to article_id,
    outlet_id, language and published_at -- nothing display-worthy, nothing
    full text (CLAUDE.md 6), enforced in ``unbubble_core.vectors``.
    """
    settings = get_settings()
    store = vector_store.store()
    store.ensure_collection()
    client = llm.client()

    # "Have we indexed this yet" has no date in it.
    #
    # This filter was on `published_at`, which moves *away* from a late arrival
    # rather than towards it, so anything not embedded before the window passed
    # it was orphaned permanently -- and an article with no vector can never be
    # retrieved, never clustered, never linked. The first fix widened the window
    # for outlets whose measured cadence is weekly, which is one outlet.
    #
    # Measured across the whole corpus afterwards, 979 of 5005 articles had no
    # vector at all: Republik 87 of 100, RTS 310 of 535, Weltwoche 191 of 359,
    # RSI 66 of 229, the WOZ 19 of 65. Republik links at 9% because 87% of it is
    # invisible to retrieval, and it is one of the two outlets carrying the left
    # of the spectrum. The cadence split was the right idea aimed too narrowly:
    # what matters is whether a feed carries back-issues, and most of ours do.
    #
    # So the scan is the retained corpus, and the *missing* filter below is what
    # keeps the work proportional -- it always was. Embeddings are served
    # locally, so a wider scan costs one Qdrant existence check per article.
    # Bounded by retention because there is no point indexing an article whose
    # text is about to be purged, and no reason to stop short of it.
    scan_start = datetime.now(UTC) - timedelta(days=settings.embed_backfill_days)
    embedded = 0

    with db.session() as session:
        candidates = list(
            session.scalars(
                select(Article)
                .options(selectinload(Article.outlet))
                .where(Article.published_at >= scan_start, Article.title != "")
                .order_by(Article.published_at.desc())
            ).all()
        )

        # Only embed what is missing: this asset runs hourly over a 7-day
        # window, so almost everything is already indexed.
        known = _existing_ids(store, [a.id for a in candidates])
        todo = [a for a in candidates if a.id not in known]
        context.log.info("%d articles in window, %d need embedding", len(candidates), len(todo))

        for start in range(0, len(todo), EMBED_BATCH):
            batch = todo[start : start + EMBED_BATCH]
            bodies = {
                row[0]: row[1]
                for row in session.execute(
                    select(ArticleContent.article_id, ArticleContent.fulltext).where(
                        ArticleContent.article_id.in_([a.id for a in batch])
                    )
                )
            }
            vectors = client.embed([embedding_text(a, bodies.get(a.id), settings) for a in batch])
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
def syndication_detect(
    context: AssetExecutionContext, db: PostgresResource, vector_store: VectorStoreResource
) -> Output[int]:
    """Collapse syndicated copies into one ``syndication_group_id``.

    Tamedia runs a shared central newsroom whose articles appear under many
    mastheads. Counting that once is what makes "7 Artikel, 3 Redaktionen"
    honest, and surfacing it is itself a media-literacy feature (CLAUDE.md 1.2).

    Near-duplicates are found the same way clusters are, but at a much higher
    threshold and only within one language: a translation is coverage of the
    same event, not a syndicated copy of the same text.
    """
    settings = get_settings()
    store = vector_store.store()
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

        # An identical body is a certainty, not a similarity, so it is asserted
        # as an edge rather than left to the threshold. This is the case the
        # embedding pass cannot see: it compares title and teaser, and a
        # publisher re-headlining its own article changes exactly those and
        # nothing else. SRF ran one piece under "Warum der Ruf nach Wahlen ...
        # kaum verfaengt" and again as "Wie die Ukraine und ihr Praesident zu
        # Wahlen stehen" -- byte-identical text, new slug, new row, two cards on
        # the story page.
        edges.extend(_identical_text_edges(session, list(by_id)))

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


def _identical_text_edges(session: Session, article_ids: list[uuid.UUID]) -> list[Edge]:
    """Edges between articles whose stored full text is identical.

    Scored 1.0 so they clear any threshold: there is nothing probabilistic about
    two rows holding the same characters.

    Whitespace is collapsed before hashing, because a re-render can change line
    wrapping without changing a word. Nothing else is normalised -- if the text
    differs at all it is a different piece, and merging on a fuzzy hash is what
    the embedding pass is already for.
    """
    digests: dict[str, list[uuid.UUID]] = defaultdict(list)
    rows = session.execute(
        select(ArticleContent.article_id, ArticleContent.fulltext).where(
            ArticleContent.article_id.in_(article_ids),
            ArticleContent.fulltext.isnot(None),
        )
    ).all()
    for article_id, fulltext in rows:
        if not fulltext:
            continue
        digest = hashlib.sha256(" ".join(fulltext.split()).encode()).hexdigest()
        digests[digest].append(article_id)

    edges: list[Edge] = []
    for members in digests.values():
        if len(members) < 2:
            continue
        # A star from the first member is enough: union-find closes the group.
        first, *rest = sorted(members)
        edges.extend(Edge(a=first, b=other, score=1.0) for other in rest)
    return edges


@asset(group_name=GROUP, compute_kind="python", deps=[syndication_detect], retry_policy=RETRY)
def cluster_stories(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
    vector_store: VectorStoreResource,
    reranker: RerankerResource,
) -> Output[int]:
    """Group the rolling window into clusters. Deliberately boring.

    Qdrant supplies each article's nearest neighbours inside the window, which
    keeps the graph sparse; edges above the threshold are merged with
    union-find. Clusters are disposable and a backfill recreates them, which is
    exactly why published stories keep their own membership snapshot.
    """
    settings = get_settings()
    params = ClusterParams.from_settings(settings)
    store = vector_store.store()
    # One instance for both scoring stages. A `Reranker` counts its own token
    # spend, so a second one for the singleton pass split the number this asset
    # reports across two counters and neither was the run's bill.
    scorer = reranker.reranker()
    window_start = datetime.now(UTC) - timedelta(days=settings.cluster_window_days)

    with db.session() as session:
        articles = session.scalars(
            select(Article)
            .where(Article.published_at >= window_start, Article.title != "")
            .order_by(Article.published_at.desc())
        ).all()
        if not articles:
            # A seven-day window with nothing in it is an ingestion outage, and a
            # green run with a tidy reason string is how it stays unnoticed.
            raise Failure(
                f"cluster_stories: no titled articles in the last "
                f"{settings.cluster_window_days} days -- ingestion has stopped"
            )

        by_id = {a.id: a for a in articles}
        vectors = _fetch_vectors(store, list(by_id))
        without_vectors = len(by_id) - len(vectors)
        if without_vectors:
            context.log.warning(
                "%d of %d articles in the window have no vector and cannot cluster",
                without_vectors,
                len(by_id),
            )
        context.log.info(
            "clustering %d articles (%d with vectors), threshold %.2f",
            len(articles),
            len(vectors),
            settings.cluster_similarity_threshold,
        )

        candidates = _candidate_pairs(store, by_id, vectors, settings, window_start)
        edges, pair_scores, rerank_stats = _decide_edges(
            session, candidates, by_id, settings, scorer
        )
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

        # Unmatched articles that earn a story on their own. The rule and the
        # numbers behind it live in `clustering.singletons`; in short, two of our
        # newsrooms cluster at 1.0% and 4.6% against 19.5% for the next lowest,
        # so for them a solitary piece is the only form their perspective can
        # take. Keyed on that measured behaviour rather than on the fög bucket,
        # which is what lets an unrated outlet qualify without unbubble inventing
        # a political rating for it.
        clustered_ids = {article_id for members in grouping.clusters for article_id in members}
        recurring_heads: dict[tuple[uuid.UUID, str], int] = defaultdict(int)
        for outlet_id, title in session.execute(select(Article.outlet_id, Article.title)):
            recurring_heads[(outlet_id, title_head(title))] += 1

        # Cluster rate per outlet, over the whole corpus and from data that
        # actually exists at this point in the run.
        #
        # Two ways to get this wrong, and I found both. Scoping it to the
        # seven-day window rejects the outlets the rule exists for, because a
        # weekly holds one issue there against a daily's eleven hundred articles.
        # And reading it from `cluster_member` reads an empty table: this asset
        # deletes and rebuilds that table a few lines above, so every outlet
        # looked essayistic and the run promoted a Blick tennis report as a unique
        # perspective.
        #
        # So: this run's own grouping for the window, plus story membership for
        # everything older, which is the stable record of what has ever clustered.
        in_a_story = {row[0] for row in session.execute(select(StoryArticle.article_id).distinct())}
        rates: dict[uuid.UUID, tuple[int, int]] = {}
        for article_id, outlet_id in session.execute(select(Article.id, Article.outlet_id)):
            total, joined = rates.get(outlet_id, (0, 0))
            has_cluster = article_id in clustered_ids or article_id in in_a_story
            rates[outlet_id] = (total + 1, joined + (1 if has_cluster else 0))

        # Story members and their text, so the reranker can be asked whether a
        # candidate is actually the same event as established coverage. A
        # near-miss published as a "unique perspective" says the opposite of the
        # truth about it.
        story_members = session.scalars(
            select(Article)
            .options(selectinload(Article.outlet))
            .where(Article.id.in_(select(StoryArticle.article_id)))
        ).all()
        member_texts = {m.id: embeddable_text(m) for m in story_members}
        member_vectors = _fetch_vectors(store, [m.id for m in story_members if m.id not in vectors])

        # Standing alone gets its own, wider window. `cluster_window_days` is
        # the right answer to "same event as that?" and the wrong one to "is
        # this a perspective nobody else offered?", which carries no same-event
        # requirement -- and reusing it left the WOZ a pool of exactly two
        # eligible articles, both of which were already promoted. The numbers
        # are in `singleton_window_days`.
        #
        # It widens the reference set too, not just the candidates: a
        # three-week-old essay's subject was covered by the dailies three weeks
        # ago, so scoring its connectedness against only the last seven days
        # would measure the wrong week and understate every older candidate.
        pool = dict(by_id)
        if settings.singleton_window_days > settings.cluster_window_days:
            singleton_start = datetime.now(UTC) - timedelta(days=settings.singleton_window_days)
            older = session.scalars(
                select(Article)
                .where(
                    Article.published_at >= singleton_start,
                    Article.published_at < window_start,
                    Article.title != "",
                )
                .order_by(Article.published_at.desc())
            ).all()
            pool.update({a.id: a for a in older})
        pool_vectors = _fetch_vectors(store, [a_id for a_id in pool if a_id not in vectors])
        context.log.info(
            "singleton pool: %d articles over %d days (%d in the clustering window)",
            len(pool),
            settings.singleton_window_days,
            len(by_id),
        )

        picked = choose_singletons(
            pool,
            # Membership in *any* story counts as clustered, not just this run's
            # grouping. Outside the seven-day window `clustered_ids` is silent by
            # construction, so without this an older article already published as
            # part of a story could be promoted a second time on its own.
            clustered_ids | in_a_story,
            {**vectors, **pool_vectors, **member_vectors},
            recurring_heads,
            rates,
            settings,
            reranker=scorer,
            member_texts=member_texts,
            candidate_texts={a_id: embeddable_text(a) for a_id, a in pool.items()},
        )
        singletons = [[candidate.article_id] for candidate in picked]
        for candidate in picked:
            context.log.info(
                "singleton story: %.3f connectedness  [%s] %s",
                candidate.connectedness,
                candidate.outlet_slug,
                candidate.title[:60],
            )

        created = 0
        for members in [*grouping.clusters, *singletons]:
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
            "articles_without_vectors": without_vectors,
            "clusters": created,
            "articles_in_window": len(articles),
            "candidate_pairs": len(candidates),
            "edges": len(edges),
            **rerank_stats,
            # Read after both stages, so it is the run's whole bill.
            "reranker_tokens": scorer.total_tokens,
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
    reranker: Reranker,
) -> tuple[
    list[Edge],
    dict[tuple[uuid.UUID, uuid.UUID], float],
    dict[str, str | bool | float | int],
]:
    """Precision stage: which candidate pairs are actually the same event?

    Returns the surviving edges *and* every score, because the splitting stage
    needs the full picture rather than only the pairs that passed.
    """
    # No cosine-only fallback exists any more: it published incoherent stories
    # (docs/decisions/0002), and a setting that could switch it on silently was a
    # knob nothing read but the params hash. If the reranker is down, this asset
    # fails and the last good clustering stands.
    texts = {article_id: embeddable_text(article) for article_id, article in by_id.items()}
    scores = score_pairs(
        session,
        set(candidates),
        texts,
        reranker,
        batch=settings.rerank_batch,
        # Anything that would become an edge is confirmed from the other side
        # first; a cross-encoder is not symmetric and the disagreement can be
        # total (0.025 one way, 0.983 the other on two unrelated fires).
        confirm_above=settings.rerank_threshold,
    )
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


@asset(group_name=GROUP, compute_kind="apertus", deps=[cluster_stories], retry_policy=RETRY)
def story_gate(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
    vector_store: VectorStoreResource,
) -> Output[int]:
    """Promote clusters past the newsroom gate, reusing existing stories.

    The gate counts distinct newsrooms reached through outlet -> newsroom, with
    syndication groups collapsed to one. A cluster of seven Tamedia mastheads
    carrying one text is one newsroom, not seven -- that is the whole point.

    Crucially this must be *idempotent across runs*. Clusters are disposable and
    ``cluster_stories`` recreates them hourly, so "promote every cluster that
    has no story" mints a fresh story every hour: it produced 1682 stories from
    248 real events, sixteen copies apiece. A story is therefore matched to an
    existing one by article overlap and updated in place, keeping its slug and
    URL, exactly as CLAUDE.md 6 requires. Only genuinely new events create
    stories.
    """
    settings = get_settings()
    store = vector_store.store()
    client = llm.client()
    promoted = updated = skipped = merges = vanished = 0
    sport_filtered = 0

    with db.session() as session:
        clusters = session.scalars(
            select(Cluster).options(
                selectinload(Cluster.members)
                .selectinload(ClusterMember.article)
                .selectinload(Article.outlet)
            )
        ).all()

        # Existing membership, so a cluster can be recognised as a story we
        # already publish rather than as a new one.
        membership: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        story_of_article: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for story_id, article_id in session.execute(
            select(StoryArticle.story_id, StoryArticle.article_id)
        ):
            membership[story_id].add(article_id)
            story_of_article[article_id].add(story_id)

        vectors = _fetch_vectors(
            store, [m.article_id for cluster in clusters for m in cluster.members]
        )

        # How many newsrooms we track on each side of the cut, so the one-sided
        # floor can be "two, or all of them if we track fewer than two".
        tracked_on_side: dict[str, int] = defaultdict(int)
        for outlet in session.scalars(select(Outlet).options(selectinload(Outlet.ratings))):
            bucket = bucket_of(outlet, settings)
            if bucket in ("left", "right"):
                tracked_on_side[bucket] += 1
        context.log.info("tracked newsrooms per side: %s", dict(tracked_on_side))

        # And how many we track per language region, for the linguistic mirror of
        # the same floor. Counted as distinct newsrooms rather than outlets,
        # because Blick publishes in two languages from one newsroom.
        tracked_in_region: dict[str, set[uuid.UUID]] = defaultdict(set)
        for outlet in session.scalars(select(Outlet)):
            tracked_in_region[outlet.language.value].add(outlet.newsroom_id)
        region_counts = {code: len(rooms) for code, rooms in tracked_in_region.items()}
        context.log.info("tracked newsrooms per region: %s", region_counts)

        # Which (outlet, headline-head) pairs recur, for the single-newsroom check.
        recurring: dict[tuple[uuid.UUID, str], int] = defaultdict(int)
        for outlet_id, title in session.execute(select(Article.outlet_id, Article.title)):
            recurring[(outlet_id, title_head(title))] += 1

        for cluster in clusters:
            articles = [m.article for m in cluster.members]
            newsrooms = distinct_newsrooms(articles)
            # Two gates, because the ordinary one is backwards for the case this
            # product is named after. Three newsrooms is the right bar for "is
            # there a comparison here"; a story that two left-rated titles
            # carried and nobody else is not thin coverage but a measured blind
            # spot, and the standard gate suppressed exactly those -- a bubble is
            # by definition where fewer newsrooms went.
            side = one_sided([a.outlet for a in articles], settings)
            region = single_region(a.language.value for a in articles)
            if len(cluster.members) == 1:
                # A deliberate singleton. `group()` never emits a one-member
                # cluster, so anything of this size was chosen by
                # `clustering.singletons` -- which already applied the column,
                # readability and connectedness filters and a hard cap. Re-testing
                # it against a newsroom count here would silently discard the
                # unrated ones: Republik has no fög rating, so `one_sided` returns
                # None for it and the ordinary floor of three would reject every
                # one of its stories, which is precisely the outcome keying
                # eligibility on clustering behaviour rather than on a rating was
                # meant to avoid.
                floor = 1
            else:
                # The ordinary bar, then every reachable relaxation that applies,
                # and the lowest of them wins. Each relaxation is a case where the
                # ordinary bar is not a standard but an exclusion.
                floors = [settings.story_gate_min_newsrooms]
                if side is not None:
                    # Two newsrooms on the side, or as many as we track there if
                    # that is fewer. Under the +/-15 cut exactly one tracked title
                    # is left of centre, so an unconditional two would not be a
                    # quality bar but a standing exclusion of the entire left.
                    side_floor = one_sided_floor(tracked_on_side.get(side, 0), settings)
                    if rated_on_side([a.outlet for a in articles], side, settings) < side_floor:
                        skipped += 1
                        continue
                    floors.append(side_floor)
                if region is not None:
                    # A story that surfaced in one language region only is the same
                    # kind of finding as a one-sided one (CLAUDE.md 1.4), and the
                    # ordinary three-newsroom bar is unreachable in two of the
                    # three regions: we track seven German-language newsrooms
                    # against two French and two Italian. German-only clusters are
                    # unaffected, because German can reach three.
                    floors.append(
                        reachable_floor(
                            settings.story_gate_min_newsrooms, region_counts.get(region, 0)
                        )
                    )
                floor = min(floors)
            if len(newsrooms) < floor:
                skipped += 1
                continue
            # A story resting on a single newsroom is admitted only when it is not
            # one of that outlet's standing columns. Half the WOZ's output is a
            # recurring format -- Politour, Leser:innenbriefe, Diese Woche, Auf
            # allen Kanälen -- and promoting those would fill the left of the
            # spectrum with event listings and letters pages while spending review
            # attention and model calls on them. Only single-newsroom stories are
            # checked: an event two newsrooms independently covered is news
            # whatever either of them called it.
            if len(newsrooms) == 1:
                lone = articles[0]
                # A recurring format is not an event: half the WOZ's output is a
                # standing column, and promoting those would fill the left of the
                # spectrum with listings and letters pages.
                if recurring.get((lone.outlet_id, title_head(lone.title)), 0) > 1:
                    skipped += 1
                    continue
                # And it has to be readable. With one article there is nothing
                # else to write the story from, so a teaser or a purged body
                # leaves a page that can never say more than its own headline.
                # "Fotokolumne: Heimspiel" -- a photo column with no body text at
                # all -- was promoted before this check existed. A multi-newsroom
                # story is different: the others carry it.
                if lone.fulltext_status != FulltextStatus.FETCHED:
                    skipped += 1
                    continue
            if side:
                context.log.info(
                    "one-sided story promoted: %d newsrooms, all rated %s (floor %d)",
                    len(newsrooms),
                    side,
                    floor,
                )

            article_ids = {a.id for a in articles}
            matches = _matching_stories(article_ids, membership, story_of_article)
            if matches:
                best, *others = matches
                story = session.get(Story, best)
                if story is None:
                    # A membership pointing at a deleted story: the cluster is
                    # lost for this run, and that has to be a number, not a gap.
                    vanished += 1
                    context.log.warning("cluster matched story %s, which no longer exists", best)
                    continue
                added = article_ids - membership[best]
                for article_id in added:
                    session.add(StoryArticle(story_id=best, article_id=article_id))
                if added:
                    story.source_revision = (story.source_revision or 1) + 1
                membership[best] |= added
                story.cluster_id = cluster.id
                _refresh_counts(story, articles, newsrooms)
                updated += 1
                # A second story matching the same cluster is a merge proposal.
                # Logged, never executed automatically: collapsing two published
                # stories changes what a URL shows.
                for other in others:
                    session.add(
                        StoryMerge(
                            from_story_id=other,
                            into_story_id=best,
                            reason=(
                                "re-clustering placed both stories' articles in one "
                                f"cluster ({len(article_ids)} articles)"
                            ),
                        )
                    )
                    merges += 1
                continue

            # The one topic this product excludes. Decided from the publisher's
            # own section path before a slug is generated, so a sport cluster
            # costs no model call at all. Re-evaluated every run and skipped
            # again: cheaper than a held row, and the count below keeps the
            # decision visible.
            if settings.topic_filter_sport and (
                sport_share(a.url for a in articles) >= settings.sport_share_threshold
            ):
                sport_filtered += 1
                continue
            lead = _lead_article(articles, vectors)
            # Named after the event rather than after whichever headline sat
            # closest to the centroid (`docs/decisions/0006`). Falls back to
            # exactly that on any failure, because a story must still get a URL
            # when the model is down, and the URL is permanent either way.
            story = Story(
                cluster_id=cluster.id,
                slug=neutral_slug(
                    [article.title for article in articles],
                    lead.title,
                    session,
                    client,
                    settings,
                ),
                status=StoryStatus.CANDIDATE,
            )
            _refresh_counts(story, articles, newsrooms)
            session.add(story)
            session.flush()
            for article in articles:
                session.add(StoryArticle(story_id=story.id, article_id=article.id))
            membership[story.id] = set(article_ids)
            for article_id in article_ids:
                story_of_article[article_id].add(story.id)
            promoted += 1

        merges += _reconcile_duplicates(session, membership)
        total = session.scalar(select(func.count()).select_from(Story)) or 0

    context.log.info(
        "promoted %d new stories, updated %d, %d below the gate, %d sport clusters filtered",
        promoted,
        updated,
        skipped,
        sport_filtered,
    )
    return Output(
        promoted,
        metadata={
            "new_stories": promoted,
            "updated_stories": updated,
            "below_gate": skipped,
            "sport_filtered": sport_filtered,
            "merge_proposals": merges,
            "clusters_with_vanished_story": vanished,
            "min_newsrooms": settings.story_gate_min_newsrooms,
            "stories_total": total,
        },
    )


def _reconcile_duplicates(session: Session, membership: dict[uuid.UUID, set[uuid.UUID]]) -> int:
    """Collapse stories that turned out to be the same event.

    The clustering bias is towards splitting, which is right -- a merged story
    is incoherent while a split one is merely smaller. But two clusters covering
    one event become two stories, and the feed then shows "Jean-Michel Cina
    quitte la présidence de la SSR" twice, which is the same defect wearing a
    different coat.

    A candidate story was never published, so it can be absorbed outright: its
    articles move to the older story, which keeps its URL. A *published* story
    is never touched -- collapsing it would change what a live URL shows -- so
    the overlap is logged as a merge proposal for a human instead
    (CLAUDE.md 6).
    """
    stories = {
        story.id: story for story in session.scalars(select(Story).order_by(Story.created_at))
    }
    absorbed: set[uuid.UUID] = set()
    proposals = 0

    ordered = list(stories.values())
    for index, keeper in enumerate(ordered):
        if keeper.id in absorbed:
            continue
        for other in ordered[index + 1 :]:
            if other.id in absorbed or other.id == keeper.id:
                continue
            mine, theirs = membership.get(keeper.id, set()), membership.get(other.id, set())
            if not mine or not theirs:
                continue
            overlap = len(mine & theirs)
            if not overlap or overlap / min(len(mine), len(theirs)) < STORY_MATCH_RATIO:
                continue

            if other.status == StoryStatus.PUBLISHED or keeper.status == StoryStatus.PUBLISHED:
                session.add(
                    StoryMerge(
                        from_story_id=other.id,
                        into_story_id=keeper.id,
                        reason=f"{overlap} shared articles; one side is published",
                    )
                )
                proposals += 1
                continue

            for article_id in theirs - mine:
                session.add(StoryArticle(story_id=keeper.id, article_id=article_id))
            if theirs - mine:
                keeper.source_revision = (keeper.source_revision or 1) + 1
            membership[keeper.id] = mine | theirs
            session.add(
                StoryMerge(
                    from_story_id=other.id,
                    into_story_id=keeper.id,
                    reason=f"{overlap} shared articles; absorbed while still a candidate",
                )
            )
            session.flush()
            session.query(StoryArticle).filter(StoryArticle.story_id == other.id).delete()
            session.delete(other)
            absorbed.add(other.id)
            proposals += 1

    return proposals


#: How much of the smaller set must overlap for a cluster and an existing story
#: to count as the same event. Deliberately generous: a story gains articles as
#: coverage grows, so an exact match is the exception.
STORY_MATCH_RATIO = 0.5


def _matching_stories(
    article_ids: set[uuid.UUID],
    membership: dict[uuid.UUID, set[uuid.UUID]],
    story_of_article: dict[uuid.UUID, set[uuid.UUID]],
) -> list[uuid.UUID]:
    """Existing stories this cluster is a continuation of, best first."""
    candidates: set[uuid.UUID] = set()
    for article_id in article_ids:
        candidates |= story_of_article.get(article_id, set())

    scored: list[tuple[float, int, uuid.UUID]] = []
    for story_id in candidates:
        existing = membership[story_id]
        overlap = len(article_ids & existing)
        if not overlap:
            continue
        ratio = overlap / min(len(article_ids), len(existing))
        if ratio >= STORY_MATCH_RATIO:
            scored.append((ratio, overlap, story_id))
    scored.sort(reverse=True)
    return [story_id for _, _, story_id in scored]


def _refresh_counts(story: Story, articles: list[Article], newsrooms: set[uuid.UUID]) -> None:
    """Denormalised counts, recomputed whenever membership changes."""
    story.newsroom_count = len(newsrooms)
    story.article_count = len(articles)
    story.language_coverage = sorted({a.language.value for a in articles})
    published = [a.published_at for a in articles if a.published_at]
    if published:
        earliest = min(published)
        # first_published_at only ever moves earlier: a story does not become
        # newer because later coverage arrived.
        story.first_published_at = (
            earliest
            if story.first_published_at is None
            else min(story.first_published_at, earliest)
        )
    story.last_activity_at = datetime.now(UTC)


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


@asset(group_name=GROUP, compute_kind="qdrant", deps=[story_gate], retry_policy=RETRY)
def link_commentary(
    context: AssetExecutionContext,
    db: PostgresResource,
    vector_store: VectorStoreResource,
    reranker: RerankerResource,
) -> Output[int]:
    """Attach topically-related commentary to published stories.

    Runs after the gate on purpose: it links to *stories*, and a cluster that
    never passed the gate has no page to add context to.

    This exists because of a measured asymmetry, not a hunch. Over the first real
    corpus the Weltwoche (+59 on the fög scale) appeared in 46 stories and the
    WOZ (-79) in one. Neither cadence -- both are weeklies -- nor ingestion
    explains it; the WOZ publishes commentary where the dailies publish event
    reports, and event clustering has nothing to attach that to. So the "Links"
    column on every story page was filled by Blick (-14) and Le Temps (-10)
    while the left edge of the measured scale never appeared, which understates
    precisely the range this product exists to show (CLAUDE.md 1.1).

    Nothing here counts. Links live in `story_commentary`, no gate or newsroom
    total reads that table, and the page gives them their own heading. A
    commentary is context, not coverage.
    """
    settings = get_settings()
    store = vector_store.store()
    scorer = reranker.reranker()
    if not scorer.health():
        # Same rule as clustering: fail rather than degrade. Cosine alone cannot
        # tell "comments on this event" from "shares this vocabulary", and a
        # wrong link under a heading that lends it our credibility is worse than
        # no link at all.
        raise RerankerUnavailableError(settings.reranker_api_base)

    linked = members_without_vectors = 0
    with db.session() as session:
        stories = published_stories(session)
        for story in stories:
            _, pool = commentary_candidates(
                session,
                story,
                store,
                window_days=settings.commentary_window_days,
                per_member=settings.commentary_neighbours,
                topic_min=settings.commentary_topic_min,
            )
            texts = {
                member.article_id: embeddable_text(member.article)
                for member in story.story_articles
            }
            texts.update({article.id: embeddable_text(article) for article, _ in pool})
            got, unvectorised = link_story_commentary(
                session,
                story,
                store=store,
                texts=texts,
                reranker=scorer,
                settings=settings,
            )
            linked += got
            members_without_vectors += unvectorised
        context.log.info("linked %d commentary articles across %d stories", linked, len(stories))
        if members_without_vectors:
            context.log.warning(
                "%d story members had no vector; their stories drew fewer commentary candidates",
                members_without_vectors,
            )
    return Output(
        linked,
        metadata={
            "linked": linked,
            "stories": len(stories),
            "members_without_vectors": members_without_vectors,
        },
    )
