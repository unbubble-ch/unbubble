"""Phase 2: embeddings, clustering, and the story gate.

The embedding model was chosen by measurement, not preference: see
`docs/decisions/0002`. The short version is that every candidate model
retrieves perfectly at the k we actually query, so the choice came down to how
much room a similarity threshold has to live in.

The rules themselves live under `unbubble_pipeline.clustering`. An asset body
here is the scheduling and the accounting -- what to load, in what order, and
what the run reports -- because a rule that can only be reached by running an
asset against a database is a rule nothing tests, and the gate is the one this
product is named after.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from dagster import AssetExecutionContext, Failure, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from unbubble_core.config import get_settings
from unbubble_core.models import (
    Article,
    ArticleContent,
    Cluster,
    ClusterMember,
    Outlet,
    Story,
    StoryArticle,
)
from unbubble_core.ratings import bucket_of, title_head
from unbubble_core.rerank import RerankerUnavailableError
from unbubble_core.vectors import ArticlePoint
from unbubble_pipeline.assets.ingestion import fetch_fulltext
from unbubble_pipeline.clustering import ClusterParams, group, syndication_groups
from unbubble_pipeline.clustering.commentary import candidates as commentary_candidates
from unbubble_pipeline.clustering.commentary import link_commentary as link_story_commentary
from unbubble_pipeline.clustering.commentary import published_stories
from unbubble_pipeline.clustering.embedding import (
    embeddable_text,
    embedding_text,
    existing_ids,
    fetch_vectors,
)
from unbubble_pipeline.clustering.gate import decide, is_sport
from unbubble_pipeline.clustering.naming import name_story
from unbubble_pipeline.clustering.retrieval import candidate_pairs, decide_edges
from unbubble_pipeline.clustering.singletons import choose as choose_singletons
from unbubble_pipeline.clustering.stories import (
    attach_cluster,
    create_story,
    matching_stories,
    reconcile_duplicates,
)
from unbubble_pipeline.clustering.syndication import (
    assign_groups,
    identical_text_edges,
    near_duplicate_edges,
)
from unbubble_pipeline.resources import (
    LlmResource,
    PostgresResource,
    RerankerResource,
    VectorStoreResource,
)

GROUP = "clustering"
RETRY = RetryPolicy(max_retries=2, delay=30)
#: Articles per embedding request. Must not exceed the embedding service's
#: `--max-client-batch-size`, which rejects a larger batch with a 413 rather than
#: splitting it -- 32 against a limit of 16 failed the whole asset. Sixteen
#: requests of up to ~4000 characters each is also a kinder shape for a 1024-token
#: model than thirty-two, and measured at 39 articles/s it is not the bottleneck.
EMBED_BATCH = 16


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
        known = existing_ids(store, [a.id for a in candidates])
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


@asset(group_name=GROUP, compute_kind="python", deps=[embed], retry_policy=RETRY)
def syndication_detect(
    context: AssetExecutionContext, db: PostgresResource, vector_store: VectorStoreResource
) -> Output[int]:
    """Collapse syndicated copies into one ``syndication_group_id``.

    Tamedia runs a shared central newsroom whose articles appear under many
    mastheads. Counting that once is what makes "7 Artikel, 3 Redaktionen"
    honest, and surfacing it is itself a media-literacy feature (CLAUDE.md 1.2).
    """
    settings = get_settings()
    store = vector_store.store()
    window_start = datetime.now(UTC) - timedelta(days=settings.cluster_window_days)

    with db.session() as session:
        articles = list(
            session.scalars(
                select(Article)
                .options(selectinload(Article.outlet))
                .where(Article.published_at >= window_start, Article.title != "")
            ).all()
        )
        by_id = {a.id: a for a in articles}
        vectors = fetch_vectors(store, list(by_id))

        edges = near_duplicate_edges(store, by_id, vectors, settings, window_start)
        # An identical body is a certainty, not a similarity, so it is asserted
        # as an edge rather than left to the threshold.
        edges.extend(identical_text_edges(session, list(by_id)))

        grouped, multi = assign_groups(
            articles, syndication_groups(edges, settings.syndication_similarity_threshold)
        )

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
        vectors = fetch_vectors(store, list(by_id))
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

        candidates = candidate_pairs(store, by_id, vectors, settings, window_start)
        edges, pair_scores, rerank_stats = decide_edges(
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
        member_vectors = fetch_vectors(store, [m.id for m in story_members if m.id not in vectors])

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
        pool_vectors = fetch_vectors(store, [a_id for a_id in pool if a_id not in vectors])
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


@asset(group_name=GROUP, compute_kind="apertus", deps=[cluster_stories], retry_policy=RETRY)
def story_gate(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
    vector_store: VectorStoreResource,
) -> Output[int]:
    """Promote clusters past the newsroom gate, reusing existing stories.

    Two decisions per cluster, deliberately kept apart. Whether it is a story at
    all is `clustering.gate`, which is pure and knows nothing about the
    database. Which story it *is* is `clustering.stories`, which is where
    idempotence lives: clusters are disposable and rebuilt hourly, so "promote
    every cluster that has no story" mints a fresh one every hour -- it produced
    1682 stories from 248 real events, sixteen copies apiece.
    """
    settings = get_settings()
    store = vector_store.store()
    client = llm.client()
    promoted = updated = skipped = merges = vanished = 0
    sport_filtered = 0
    held: dict[str, int] = defaultdict(int)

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

        vectors = fetch_vectors(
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
            verdict = decide(
                articles,
                tracked_on_side=tracked_on_side,
                tracked_in_region=region_counts,
                recurring_heads=recurring,
                settings=settings,
            )
            if not verdict.promote:
                skipped += 1
                held[verdict.reason] += 1
                continue
            if verdict.side:
                context.log.info(
                    "one-sided story promoted: %d newsrooms, all rated %s (floor %d)",
                    len(verdict.newsrooms),
                    verdict.side,
                    verdict.floor,
                )

            article_ids = {a.id for a in articles}
            matches = matching_stories(article_ids, membership, story_of_article)
            if matches:
                best, *others = matches
                story = session.get(Story, best)
                if story is None:
                    # A membership pointing at a deleted story: the cluster is
                    # lost for this run, and that has to be a number, not a gap.
                    vanished += 1
                    context.log.warning("cluster matched story %s, which no longer exists", best)
                    continue
                merges += attach_cluster(
                    session,
                    story,
                    cluster_id=cluster.id,
                    articles=articles,
                    newsrooms=verdict.newsrooms,
                    membership=membership,
                    also_matched=others,
                )
                updated += 1
                continue

            # The one topic this product excludes, decided before a slug is
            # generated so a sport cluster costs no model call at all.
            # Re-evaluated every run and skipped again: cheaper than a held row,
            # and the count below keeps the decision visible.
            if is_sport((a.url for a in articles), settings):
                sport_filtered += 1
                continue
            create_story(
                session,
                cluster_id=cluster.id,
                slug=name_story(articles, vectors, session, client, settings),
                articles=articles,
                newsrooms=verdict.newsrooms,
                membership=membership,
                story_of_article=story_of_article,
            )
            promoted += 1

        merges += reconcile_duplicates(session, membership)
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
            # Which rule held them back, because "below the gate" alone cannot
            # tell a working blind-spot rule from an ingestion outage.
            "below_gate_by_reason": MetadataValue.json(dict(held)),
            "sport_filtered": sport_filtered,
            "merge_proposals": merges,
            "clusters_with_vanished_story": vanished,
            "min_newsrooms": settings.story_gate_min_newsrooms,
            "stories_total": total,
        },
    )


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


__all__ = [
    "cluster_stories",
    "embed",
    "link_commentary",
    "story_gate",
    "syndication_detect",
]
