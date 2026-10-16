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
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from dagster import AssetExecutionContext, Failure, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import ArticleKind, StoryKind, StoryStatus
from unbubble_core.llm.client import LlmClient
from unbubble_core.models import (
    Article,
    ArticleContent,
    Cluster,
    ClusterMember,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
    StoryRelease,
    StoryReleaseSource,
    Synthesis,
    SynthesisReview,
)
from unbubble_core.ratings import bucket_of, title_head
from unbubble_core.rerank import Reranker, RerankerUnavailableError
from unbubble_core.sources import tracked_newsrooms
from unbubble_core.vectors import ArticlePoint, VectorStore
from unbubble_pipeline.assets.classification import classify_kind
from unbubble_pipeline.assets.ingestion import fetch_fulltext
from unbubble_pipeline.clustering import ClusterParams, group, syndication_groups
from unbubble_pipeline.clustering.commentary import (
    CommentaryCheckFailedError,
    Occurrences,
    accepts_new_candidates,
    published_stories,
    reports_with_a_place,
)
from unbubble_pipeline.clustering.commentary import link_commentary as link_story_commentary
from unbubble_pipeline.clustering.confirm import (
    check_cluster,
    check_debate,
    check_founding,
    filter_attachments,
    separated_pairs,
)
from unbubble_pipeline.clustering.debates import (
    anchor_scores,
    on_the_debates_question,
    topic_edges,
)
from unbubble_pipeline.clustering.debates import decide as decide_debate
from unbubble_pipeline.clustering.embedding import (
    embeddable_text,
    embedding_text,
    existing_ids,
    fetch_vectors,
)
from unbubble_pipeline.clustering.follow_ups import (
    Founding,
    find_links,
    founding_reports,
    write_links,
)
from unbubble_pipeline.clustering.gate import (
    by_kind,
    decide,
    founding_members,
    is_sport,
    sport_may_join,
)
from unbubble_pipeline.clustering.naming import name_story
from unbubble_pipeline.clustering.rerank_edges import load_cached, ordered, score_pairs
from unbubble_pipeline.clustering.retrieval import candidate_pairs, decide_edges
from unbubble_pipeline.clustering.singletons import choose as choose_singletons
from unbubble_pipeline.clustering.singletons import enough_history, looks_like_digest
from unbubble_pipeline.clustering.stories import (
    attach_articles,
    create_story,
    with_syndication_siblings,
)
from unbubble_pipeline.clustering.syndication import (
    assign_groups,
    identical_text_edges,
    load_bodies,
    near_duplicate_edges,
    update_chain_edges,
)
from unbubble_pipeline.clustering.threads import grow, label_threads
from unbubble_pipeline.clustering.tracking import (
    TRACKABLE,
    assign,
    cluster_attaches,
    hold_for_first_review,
    open_stories,
    pairs_to_score,
    propose,
    within_lead,
)
from unbubble_pipeline.resources import (
    LlmResource,
    PostgresResource,
    RerankerResource,
    VectorStoreResource,
)
from unbubble_pipeline.review.queue import awaiting_first_review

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
    full text (docs/ARCHITECTURE.md 6), enforced in ``unbubble_core.vectors``.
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
    honest, and surfacing it is itself a media-literacy feature (docs/product.md 1.2).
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
        bodies = load_bodies(session, list(by_id))
        # An identical body is a certainty, not a similarity, so it is asserted
        # as an edge rather than left to the threshold.
        edges.extend(identical_text_edges(bodies, {a_id: a.title for a_id, a in by_id.items()}))
        # A newsroom's own later version of a piece, confirmed by URL id or by
        # body overlap: one text, however many headlines it wore.
        chains = update_chain_edges(store, by_id, vectors, bodies, settings, window_start)
        edges.extend(chains)

        grouped, multi = assign_groups(
            articles, syndication_groups(edges, settings.syndication_similarity_threshold)
        )

    context.log.info(
        "%d articles in %d syndication groups (%d update-chain edges)", grouped, multi, len(chains)
    )
    return Output(
        multi,
        metadata={
            "groups": multi,
            "articles_grouped": grouped,
            "update_chain_edges": len(chains),
            "threshold": settings.syndication_similarity_threshold,
        },
    )


def _awaiting_first_review(
    session: Session, stories: Sequence[Story], story_ids: set[uuid.UUID]
) -> set[uuid.UUID]:
    """Which of these stories have a first release one review away.

    Only candidates without a release can qualify, so only they are read, and
    only the columns `review.awaiting_first_review` looks at: a synthesis row
    carries its whole input snapshot, and every open story's history of them
    is far more than this question needs.
    """
    unreleased = [
        s.id
        for s in stories
        if s.id in story_ids
        and s.status == StoryStatus.CANDIDATE
        and s.published_release_id is None
    ]
    if not unreleased:
        return set()
    rows = session.scalars(
        select(Story)
        .options(
            selectinload(Story.syntheses)
            .load_only(
                Synthesis.id,
                Synthesis.story_id,
                Synthesis.language,
                Synthesis.version,
                Synthesis.source_revision,
                Synthesis.status,
            )
            .selectinload(Synthesis.reviews)
            .load_only(SynthesisReview.id, SynthesisReview.synthesis_id, SynthesisReview.reviewer)
        )
        .where(Story.id.in_(unreleased))
    )
    return {story.id for story in rows if awaiting_first_review(story)}


def _track(
    session: Session,
    store: VectorStore,
    scorer: Reranker,
    settings: Settings,
    *,
    primaries: dict[uuid.UUID, Article],
    vectors: dict[uuid.UUID, list[float]],
    in_a_story: set[uuid.UUID],
    now: datetime,
    log: Any,
    client: LlmClient | None = None,
) -> tuple[dict[uuid.UUID, uuid.UUID], dict[str, int], set[uuid.UUID]]:
    """Attach this window's unassigned articles to the stories still open.

    The step that runs before any cluster is built (docs/decisions/0011). The
    rules are in `clustering.tracking`; this is the loading, the retrieval and
    the writing. Retrieval asks Qdrant for each candidate's neighbours and
    keeps the hits that are members of an open story; the cross-encoder then
    scores the candidate against that story's anchors, both directions, through
    the same `pair_score` cache clustering uses, so a candidate rejected this
    hour costs nothing next hour.

    With `tracking_attachment_check` the model then names each proposed
    article's relation to the story, and only the same occurrence attaches
    (`clustering.confirm`). The third value returned is what the caller keeps
    out of discovery this run: what the model could not judge, what it placed
    on a story's occurrence as commentary, and what waits one run to join a
    story whose first release is under review.
    """
    # Only a story whose newest member is recent can be open, and membership
    # moves `last_activity_at` no earlier than that member's publication, so
    # the query is bounded without reading every story ever published.
    horizon = now - timedelta(days=settings.story_open_days + 1)
    stories = (
        session.scalars(
            select(Story)
            .options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet),
                selectinload(Story.releases)
                .selectinload(StoryRelease.sources)
                .selectinload(StoryReleaseSource.article),
            )
            .where(
                Story.status.in_(TRACKABLE),
                # Debates take pieces by subject in `discover_debates`, after
                # the commentary pass has had first claim on them.
                Story.kind == StoryKind.EVENT,
                Story.last_activity_at >= horizon,
            )
        )
        .unique()
        .all()
    )
    opened = open_stories(
        stories,
        now=now,
        open_days=settings.story_open_days,
        max_age_days=settings.story_max_age_days,
        anchor_size=settings.story_anchor_size,
    )
    stats = {
        "open_stories": len(opened),
        "tracked_candidates": 0,
        # Articles whose every retrieved story was founded more than
        # `story_attach_lead_hours` after them, so nothing was left to score.
        "refused_as_earlier": 0,
        "attached": 0,
    }
    if not opened:
        return {}, stats, set()
    by_story = {o.story_id: o for o in opened}
    member_ids: set[uuid.UUID] = set().union(*(o.members for o in opened))

    # A hit on any member proposes the story; the anchors decide below. The
    # window is widened by the open period so a story's older members can
    # still be retrieved.
    since = now - timedelta(days=settings.cluster_window_days + settings.story_open_days)
    hits: dict[uuid.UUID, list[uuid.UUID]] = {}
    for article_id, vector in vectors.items():
        if article_id in in_a_story:
            continue
        found = [
            hit.article_id
            for hit in store.neighbours(
                vector,
                limit=settings.cluster_neighbours,
                since=since,
                exclude_article_id=article_id,
                score_threshold=settings.cluster_blob_threshold,
            )
            if hit.article_id in member_ids
        ]
        if found:
            hits[article_id] = found
    retrieved = propose(hits, opened)
    proposed = within_lead(
        retrieved,
        {a_id: primaries[a_id].published_at for a_id in retrieved},
        by_story,
        lead=timedelta(hours=settings.story_attach_lead_hours),
    )
    stats["tracked_candidates"] = len(proposed)
    stats["refused_as_earlier"] = len(retrieved) - len(proposed)
    if not proposed:
        return {}, stats, set()

    articles_of_stories = {
        link.article_id: link.article for story in stories for link in story.story_articles
    }
    for story in stories:
        for release in story.releases:
            for source in release.sources:
                articles_of_stories.setdefault(source.article_id, source.article)
    texts = {a_id: embeddable_text(primaries[a_id]) for a_id in proposed}
    texts.update({a_id: embeddable_text(a) for a_id, a in articles_of_stories.items()})
    scores = score_pairs(
        session,
        pairs_to_score(proposed, by_story),
        texts,
        scorer,
        batch=settings.rerank_batch,
        confirm_above=settings.story_attach_threshold,
    )
    chosen = assign(proposed, by_story, scores, threshold=settings.story_attach_threshold)
    held: set[uuid.UUID] = set()
    if settings.tracking_attachment_check and chosen:
        if client is None:
            raise Failure("tracking_attachment_check is on but no LLM client was passed")
        outcome = filter_attachments(
            session,
            client,
            settings,
            chosen,
            anchors_of={
                story_id: [articles_of_stories[a] for a in by_story[story_id].anchors]
                for story_id in set(chosen.values())
            },
            articles=primaries,
        )
        stats["attachment_checks"] = outcome.calls
        stats["attachment_checks_failed"] = outcome.calls_failed
        stats["attachment_held"] = len(outcome.held)
        for relation, count in outcome.relations.items():
            stats[f"attachment_{relation}"] = count
        # A report the model calls commentary on a running story's occurrence
        # has, by that verdict, no occurrence of its own, so it cannot found
        # one either. Released to discovery it did exactly that: on
        # 2026-10-02 every founding report of the four duplicate Parmelin
        # stories had been called commentary on the open one minutes before,
        # and the perspectives found beside it lifted it over the gate
        # (docs/evaluations/2026-10-02-story-fragmentation.md). The verdict is
        # stored, so the next run reads it again without a call.
        stats["commentary_kept_from_discovery"] = len(outcome.commentary)
        chosen, held = outcome.kept, outcome.held | set(outcome.commentary)

    rows = {story.id: story for story in stories}
    chosen, deferred = hold_for_first_review(
        chosen, _awaiting_first_review(session, stories, set(chosen.values()))
    )
    stats["deferred_for_first_review"] = len(deferred)
    held |= deferred
    members_of = {story.id: [link.article for link in story.story_articles] for story in stories}
    gained: dict[uuid.UUID, list[Article]] = defaultdict(list)
    for article_id, story_id in chosen.items():
        gained[story_id].append(primaries[article_id])
    for story_id, articles in gained.items():
        added = attach_articles(
            session,
            rows[story_id],
            with_syndication_siblings(session, articles),
            members=members_of[story_id],
        )
        stats["attached"] += added
        log.info("tracked %d articles into /%s", added, rows[story_id].slug)
    return chosen, stats, held


@asset(
    group_name=GROUP,
    compute_kind="python",
    # The kind decides what may be tracked, clustered or stand alone
    # (docs/decisions/0023), so it has to exist before anything is placed.
    deps=[syndication_detect, classify_kind],
    retry_policy=RETRY,
)
def cluster_stories(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
    vector_store: VectorStoreResource,
    reranker: RerankerResource,
) -> Output[int]:
    """Track first, then group what is left into clusters. Deliberately boring.

    Two passes, in an order that is the whole design (docs/decisions/0011).
    First every article that belongs to no story is tested against the open
    stories and attached where the cross-encoder says it is the same event as
    their founding coverage. Then only what attached nowhere goes to Qdrant for
    nearest neighbours and to union-find over the confirmed edges. A discovery
    cluster therefore holds only articles about events no story covers yet,
    which keeps it small: the size bound is a sanity ceiling again, not the
    instrument that used to split a real story into fragments every hour.

    Clusters are disposable and a backfill recreates them, which is exactly why
    stories keep their own membership.

    What may go where is the article's kind (docs/decisions/0023). Only a
    report is tracked into a running story or stands alone. Reports and
    perspectives are clustered, because a perspective found beside the
    reports of a new occurrence may count towards its founding
    (`story_gate`). A discard goes nowhere. An article without a kind -- not
    read yet, or the classifier failed on it -- is held out of every pass
    and counted, and waits for `classify_kind` to retry it: placing it as a
    report would let a classifier outage decide what founds a story.
    """
    settings = get_settings()
    if not settings.classify_kind:
        raise Failure(
            "cluster_stories: classify_kind is off, and placing articles reads their kind "
            "(docs/decisions/0023); switch it on rather than place unclassified articles"
        )
    params = ClusterParams.from_settings(settings)
    store = vector_store.store()
    # One instance for every scoring stage. A `Reranker` counts its own token
    # spend, so a second one for the singleton pass split the number this asset
    # reports across two counters and neither was the run's bill.
    scorer = reranker.reranker()
    now = datetime.now(UTC)
    window_start = now - timedelta(days=settings.cluster_window_days)

    with db.session() as session:
        articles = session.scalars(
            select(Article)
            .options(selectinload(Article.outlet))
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

        # One article per text. A syndicated copy or a newsroom's own later
        # version follows its primary into a story (`with_syndication_siblings`)
        # and is never scored on its own: the clusterer would otherwise count a
        # Tamedia piece four times and a re-headlined ticker seven.
        primaries = {a.id: a for a in articles if a.is_syndication_primary}
        vectors = fetch_vectors(store, list(primaries))
        without_vectors = len(primaries) - len(vectors)
        if without_vectors:
            context.log.warning(
                "%d of %d articles in the window have no vector and cannot cluster",
                without_vectors,
                len(primaries),
            )

        in_a_story = {row[0] for row in session.execute(select(StoryArticle.article_id).distinct())}
        kinds = by_kind(a for a_id, a in primaries.items() if a_id not in in_a_story)
        unplaced = sum(
            len(group)
            for group in (kinds.reports, kinds.perspectives, kinds.discards, kinds.unclassified)
        )
        placement = {
            "reports_unassigned": len(kinds.reports),
            "perspectives_unassigned": len(kinds.perspectives),
            "discards_placed_nowhere": len(kinds.discards),
            "unclassified_held": len(kinds.unclassified),
        }
        if unplaced and len(kinds.unclassified) == unplaced:
            # Nothing in the window has a kind: the classifier is not running,
            # and a green run placing nothing would look like a quiet news day.
            raise Failure(
                f"cluster_stories: none of the {unplaced} unassigned articles in the window "
                "has a kind; classify_kind has not run or fails on every article"
            )
        if kinds.unclassified:
            context.log.warning(
                "%d of %d unassigned articles have no kind yet and are held out of tracking, "
                "discovery and singletons until classify_kind reads them",
                len(kinds.unclassified),
                unplaced,
            )
        report_ids = {a.id for a in kinds.reports}
        placeable = report_ids | {a.id for a in kinds.perspectives}
        tracked, tracking, held = _track(
            session,
            store,
            scorer,
            settings,
            primaries=primaries,
            # Only a report grows a story. A perspective on it is the
            # commentary linker's, and a discard is nobody's.
            vectors={a_id: v for a_id, v in vectors.items() if a_id in report_ids},
            in_a_story=in_a_story,
            now=now,
            log=context.log,
            client=llm.client() if settings.tracking_attachment_check else None,
        )
        in_a_story |= set(tracked)
        # The siblings attached alongside are members now too, and a member is
        # not a discovery candidate.
        in_a_story |= {
            row[0] for row in session.execute(select(StoryArticle.article_id).distinct())
        }
        context.log.info(
            "tracking: %d open stories, %d candidates retrieved, %d articles attached",
            tracking["open_stories"],
            tracking["tracked_candidates"],
            tracking["attached"],
        )

        # Discovery runs over what no story took, less what tracking held:
        # clustering any of those could found a second story about the
        # occurrence an open story already covers. A report linked as
        # commentary has its place too, and keeps it once its story closes
        # and tracking stops proposing it (docs/decisions/0027), and so does
        # one check B placed on a story in an earlier run, whether or not
        # tracking proposed it again in this one.
        linked_reports = {
            row[0]
            for row in session.execute(
                select(StoryCommentary.article_id)
                .join(Article, Article.id == StoryCommentary.article_id)
                .where(Article.kind == ArticleKind.REPORT)
                .distinct()
            )
        }
        placed = reports_with_a_place(session)
        tracking["placed_kept_from_discovery"] = len((placed & placeable) - held - in_a_story)
        by_id = {
            a_id: a
            for a_id, a in primaries.items()
            if a_id in placeable
            and a_id not in in_a_story
            and a_id not in held
            and a_id not in linked_reports
            and a_id not in placed
        }
        pool_vectors = {a_id: vectors[a_id] for a_id in by_id if a_id in vectors}
        context.log.info(
            "clustering %d unassigned articles (%d with vectors), threshold %.2f",
            len(by_id),
            len(pool_vectors),
            settings.cluster_similarity_threshold,
        )

        candidates = candidate_pairs(store, by_id, pool_vectors, settings, window_start)
        edges, pair_scores, rerank_stats = decide_edges(
            session, candidates, by_id, settings, scorer
        )
        if settings.discovery_event_check:
            # Pairs the event check has already put in different occurrences
            # stay apart. Without this the stray it removed would join the
            # same cluster again next hour, on the same cross-encoder edge.
            apart = separated_pairs(session, list(by_id))
            edges = [edge for edge in edges if ordered(edge.a, edge.b) not in apart]
            pair_scores = {pair: s for pair, s in pair_scores.items() if pair not in apart}
            rerank_stats["pairs_kept_apart"] = len(apart)
        grouping = group(
            list(by_id),
            edges,
            pair_scores,
            distance_cut=settings.cluster_distance_cut,
            max_cluster_size=settings.cluster_max_size,
        )

        # Clusters are rebuilt from scratch each run; stories are not touched,
        # because they carry their own membership.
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
        # A third way, found on 2026-09-07: story membership is empty the morning
        # after the story table is rebuilt, so every outlet reads as essayistic
        # until stories accumulate. `enough_history` refuses to read a rate off
        # a corpus that young.
        rates: dict[uuid.UUID, tuple[int, int]] = {}
        for article_id, outlet_id in session.execute(select(Article.id, Article.outlet_id)):
            total, joined = rates.get(outlet_id, (0, 0))
            has_cluster = article_id in clustered_ids or article_id in in_a_story
            rates[outlet_id] = (total + 1, joined + (1 if has_cluster else 0))
        oldest_story = session.scalar(select(func.min(Story.created_at)))
        history_ok = enough_history(oldest_story, now=now, settings=settings)
        if not history_ok:
            context.log.warning(
                "singletons skipped: oldest story is %s, rule needs %d days of membership",
                oldest_story,
                settings.singleton_min_history_days,
            )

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
            singleton_start = now - timedelta(days=settings.singleton_window_days)
            older = session.scalars(
                select(Article)
                .options(selectinload(Article.outlet))
                .where(
                    Article.published_at >= singleton_start,
                    Article.published_at < window_start,
                    Article.title != "",
                    Article.is_syndication_primary.is_(True),
                )
                .order_by(Article.published_at.desc())
            ).all()
            pool.update({a.id: a for a in older})
        singleton_vectors = fetch_vectors(store, [a_id for a_id in pool if a_id not in vectors])
        context.log.info(
            "singleton pool: %d articles over %d days (%d in the clustering window)",
            len(pool),
            settings.singleton_window_days,
            len(by_id),
        )

        # Only a report stands alone. A lone perspective founded a story here
        # for years, which is how the WOZ's essays reached the page; they are
        # commentary and debate voices now, and a story needs an occurrence
        # (docs/decisions/0023). They stay in the pool as the reference the
        # connectedness score is measured against.
        not_reports = {a_id for a_id, a in pool.items() if a.kind != ArticleKind.REPORT}
        picked = (
            choose_singletons(
                pool,
                # Membership in *any* story counts as clustered, not just this run's
                # grouping. Outside the seven-day window `clustered_ids` is silent by
                # construction, so without this an older article already published as
                # part of a story could be promoted a second time on its own.
                clustered_ids | in_a_story | not_reports,
                {**vectors, **singleton_vectors, **member_vectors},
                recurring_heads,
                rates,
                settings,
                reranker=scorer,
                member_texts=member_texts,
                candidate_texts={a_id: embeddable_text(a) for a_id, a in pool.items()},
            )
            if history_ok
            else []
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

    if tracking.get("attachment_checks") and (
        tracking["attachment_checks_failed"] == tracking["attachment_checks"]
    ):
        # Held articles are safe, but a run in which the model answered for no
        # story at all is an outage, and a green run would hide it.
        raise Failure(
            f"cluster_stories: all {tracking['attachment_checks']} attachment checks failed; "
            f"{tracking['attachment_held']} articles held for the next run"
        )
    return Output(
        created,
        metadata={
            "articles_without_vectors": without_vectors,
            "clusters": created,
            "articles_in_window": len(articles),
            "primaries_in_window": len(primaries),
            **placement,
            **tracking,
            "unassigned_articles": len(by_id),
            "candidate_pairs": len(candidates),
            "edges": len(edges),
            **rerank_stats,
            # Read after every stage, so it is the run's whole bill. Documents
            # per request is the grouping's work (rerank_edges.group_by_query);
            # the account limits requests, so that ratio is the step's speed.
            "reranker_tokens": scorer.total_tokens,
            "reranker_requests": scorer.requests,
            "reranker_documents": scorer.documents,
            "size_histogram": MetadataValue.json(grouping.sizes),
            "singleton_history_ok": history_ok,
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
    """Promote clusters past the newsroom gate into new stories.

    Whether a cluster is a story at all is `clustering.gate`, which is pure and
    knows nothing about the database. Which story it *is* was decided before
    the cluster existed: tracking attached every article that continues an
    open story, so a cluster here is about an event no story covers, and it
    becomes a new one. The exception is a burst so large that the size bound
    split it inside one run; those fragments are disjoint, so no overlap test
    could reunite them, but their cross scores are cached from the blob and
    `cluster_attaches` reads them.

    A story is founded by reports (docs/decisions/0023): a cluster without
    one is held as ``no_report``, and a perspective in it counts towards the
    newsrooms only where check B places it on the reports' occurrence
    (`gate.founding_members`). If that check cannot run, the cluster waits.
    """
    settings = get_settings()
    store = vector_store.store()
    client = llm.client()
    promoted = fragments = skipped = 0
    sport_filtered = 0
    checks = checks_failed = checks_split = 0
    founding_checks = founding_checks_failed = 0
    perspectives_counted = perspectives_refused = 0
    held: dict[str, int] = defaultdict(int)

    with db.session() as session:
        clusters = session.scalars(
            select(Cluster).options(
                selectinload(Cluster.members)
                .selectinload(ClusterMember.article)
                .selectinload(Article.outlet)
            )
        ).all()
        # Largest first, so a burst's biggest fragment founds the story and the
        # smaller ones are tested against it rather than the other way round.
        # A cluster row that founded a story outlives its members, which
        # `cluster_stories` deletes every run; read as a cluster here, each
        # of them counted as `no_report`: 1,371 such rows on 2026-10-02 put
        # that counter at about 1,430 a run, against 496 clusters formed.
        clusters = sorted((c for c in clusters if c.members), key=lambda c: -len(c.members))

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
        # the same floor. Shared with the region map's denominator, so the gate
        # and the page cannot disagree about how many newsrooms a region has.
        region_counts = tracked_newsrooms(session)
        context.log.info("tracked newsrooms per region: %s", region_counts)

        # Which (outlet, headline-head) pairs recur, for the single-newsroom check.
        recurring: dict[tuple[uuid.UUID, str], int] = defaultdict(int)
        for outlet_id, title in session.execute(select(Article.outlet_id, Article.title)):
            recurring[(outlet_id, title_head(title))] += 1

        #: Stories minted this run: the row, its membership as it grows, and
        #: the founding cluster a later fragment is measured against. Measured
        #: against the growing membership, each joined fragment would become
        #: part of the bar for the next one, and a burst could walk away from
        #: its own event within one run.
        minted: list[tuple[Story, list[Article], list[uuid.UUID]]] = []

        for cluster in clusters:
            kinds = by_kind(m.article for m in cluster.members)
            if not kinds.reports:
                # Discussion alone is not an occurrence, however many
                # newsrooms it reaches (docs/decisions/0023).
                skipped += 1
                held["no_report"] += 1
                continue
            # What discovery pools is reports and perspectives; anything else
            # in a cluster row goes nowhere.
            articles = [*kinds.reports, *kinds.perspectives]
            # Counting every perspective is the most the founding rule below
            # can allow, so a cluster that fails even so costs no model call.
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

            if len(articles) > 1 and minted:
                member_ids = [a.id for a in articles]
                pairs = {
                    ordered(a, founder)
                    for a in member_ids
                    for _, _, founders in minted
                    for founder in founders
                }
                scores = load_cached(session, pairs, settings.pair_score_model)
                joined = next(
                    (
                        (story, members)
                        for story, members, founders in minted
                        # A sport fragment does not ride into a news story
                        # minted beside it; it meets the sport filter below.
                        if sport_may_join(
                            (a.url for a in articles), (m.url for m in members), settings
                        )
                        and cluster_attaches(
                            member_ids,
                            founders,
                            scores,
                            threshold=settings.story_attach_threshold,
                        )
                    ),
                    None,
                )
                if joined is not None:
                    story, members = joined
                    # A fragment grows the story it belongs to the way tracking
                    # would: by its reports. Its perspectives stay for the
                    # commentary linker.
                    attach_articles(
                        session,
                        story,
                        with_syndication_siblings(session, list(kinds.reports)),
                        members=members,
                    )
                    fragments += 1
                    context.log.info(
                        "fragment of %d articles joined /%s minted this run",
                        len(articles),
                        story.slug,
                    )
                    continue

            # The one topic this product excludes, decided before a slug is
            # generated so a sport cluster costs no model call at all.
            # Re-evaluated every run and skipped again: cheaper than a held row,
            # and the count below keeps the decision visible.
            if is_sport((a.url for a in articles), settings):
                sport_filtered += 1
                continue

            # The event check may split the cluster into occurrences or drop
            # members; it never adds one (docs/decisions/0022). Each part is
            # a candidate story in its own right and passes the gate again,
            # because a part the stray had lifted over it no longer does.
            parts = [articles]
            if settings.discovery_event_check:
                checks += 1
                partition = check_cluster(session, client, settings, articles)
                if partition is None:
                    # Not minted unchecked: the cluster re-forms next run.
                    checks_failed += 1
                    continue
                by_article = {a.id: a for a in articles}
                parts = [[by_article[a] for a in group] for group in partition.groups]
                if len(parts) != 1 or partition.unrelated:
                    checks_split += 1
            for part in parts:
                if part is not articles:
                    again = decide(
                        part,
                        tracked_on_side=tracked_on_side,
                        tracked_in_region=region_counts,
                        recurring_heads=recurring,
                        settings=settings,
                    )
                    if not again.promote:
                        held[f"event_check_{again.reason}"] += 1
                        continue
                    if is_sport((a.url for a in part), settings):
                        sport_filtered += 1
                        continue
                # A story is founded by its reports, and a perspective beside
                # them counts only when the model places it on their
                # occurrence (docs/decisions/0023).
                part_kinds = by_kind(part)
                if not part_kinds.reports:
                    # Check A can leave a part of perspectives alone. It has
                    # no occurrence to anchor a check on, and none to found.
                    held["event_check_no_report"] += 1
                    continue
                relations: dict[uuid.UUID, str] | None = None
                if part_kinds.perspectives and settings.tracking_attachment_check:
                    founding_checks += 1
                    relations = check_founding(
                        session,
                        client,
                        settings,
                        reports=part_kinds.reports,
                        perspectives=part_kinds.perspectives,
                    )
                    if relations is None:
                        # Not founded on a guess: the cluster re-forms next run.
                        founding_checks_failed += 1
                        continue
                founders = founding_members(part_kinds.reports, part_kinds.perspectives, relations)
                if not founders:
                    held["event_check_no_report"] += 1
                    continue
                if len(founders) != len(part):
                    founding = decide(
                        founders,
                        tracked_on_side=tracked_on_side,
                        tracked_in_region=region_counts,
                        recurring_heads=recurring,
                        settings=settings,
                    )
                    if not founding.promote:
                        held[f"founding_{founding.reason}"] += 1
                        continue
                    perspectives_refused += len(part) - len(founders)
                perspectives_counted += len(founders) - len(part_kinds.reports)
                members = with_syndication_siblings(session, founders)
                story = create_story(
                    session,
                    cluster_id=cluster.id,
                    slug=name_story(founders, vectors, session, client, settings),
                    articles=members,
                )
                minted.append((story, members, [m.id for m in members]))
                promoted += 1

        # Whether a story just founded is a new step of an earlier one is
        # already stored: tracking asked check B of its founding reports
        # against the open stories before discovery saw them
        # (docs/decisions/0028). Read after the loop, so a fragment that
        # joined a minted story counts among its founders.
        founded_at = datetime.now(UTC)
        follow_ups = write_links(
            session,
            find_links(
                session,
                [
                    Founding(
                        story_id=story.id,
                        founded_at=founded_at,
                        reports=founding_reports(members),
                    )
                    for story, members, _ in minted
                ],
            ),
        )

        total = session.scalar(select(func.count()).select_from(Story)) or 0

    if checks and checks_failed == checks:
        # Every cluster waits for the next run, which is safe, and a green run
        # would hide that nothing can be founded until the provider answers.
        raise Failure(f"story_gate: all {checks} event checks failed; no story was minted")
    if founding_checks and founding_checks_failed == founding_checks:
        raise Failure(
            f"story_gate: all {founding_checks} founding checks failed; "
            "no story with a perspective beside its reports was minted"
        )
    context.log.info(
        "promoted %d new stories, %d fragments joined them, %d below the gate, %d sport filtered",
        promoted,
        fragments,
        skipped,
        sport_filtered,
    )
    return Output(
        promoted,
        metadata={
            "new_stories": promoted,
            "follow_ups_linked": follow_ups,
            "fragments_joined": fragments,
            "below_gate": skipped,
            # Which rule held them back, because "below the gate" alone cannot
            # tell a working blind-spot rule from an ingestion outage.
            "below_gate_by_reason": MetadataValue.json(dict(held)),
            "sport_filtered": sport_filtered,
            "event_checks": checks,
            "event_checks_failed": checks_failed,
            "event_checks_split": checks_split,
            "founding_checks": founding_checks,
            "founding_checks_failed": founding_checks_failed,
            # Perspectives the model placed on a new story's occurrence, which
            # count towards its newsrooms, and those it placed elsewhere.
            "founding_perspectives_counted": perspectives_counted,
            "founding_perspectives_refused": perspectives_refused,
            "min_newsrooms": settings.story_gate_min_newsrooms,
            "stories_total": total,
        },
    )


@asset(group_name=GROUP, compute_kind="qdrant", deps=[story_gate], retry_policy=RETRY)
def link_commentary(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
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
    precisely the range this product exists to show (docs/product.md 1.1).

    Nothing here counts. Links live in `story_commentary`, no gate or newsroom
    total reads that table, and the page gives them their own heading. A
    commentary is context, not coverage.

    What is linked is a perspective, and each sits beside at most
    `commentary_stories_per_article` stories of distinct occurrences
    (docs/decisions/0023).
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

    linked = members_without_vectors = frozen = deferred = 0
    checks_answered = checks_failed = 0
    client = llm.client() if settings.commentary_check else None
    now = datetime.now(UTC)
    with db.session() as session:
        stories = published_stories(session)
        occurrences = Occurrences(session, scorer, settings)
        # Newest first, so a run that hits its request budget spends it on the
        # stories whose pools are still moving.
        stories.sort(key=lambda story: story.last_activity_at or now, reverse=True)
        for story in stories:
            # A story whose candidate window has closed can gain nothing from
            # another look and keeps the links it has; re-scoring it every run
            # was most of this asset's 21 to 26 minutes (measured 2026-09-15).
            if not accepts_new_candidates(story, settings.commentary_window_days, now):
                frozen += 1
                continue
            # The budget bounds the run whatever the cache holds. A cold cache
            # after a deploy would otherwise take hours and block every ingest
            # tick; the stories left over keep their links and get their turn
            # next run, by which time the cache is warmer.
            if scorer.requests >= settings.commentary_max_requests_per_run:
                deferred += 1
                continue
            try:
                got, unvectorised = link_story_commentary(
                    session,
                    story,
                    store=store,
                    reranker=scorer,
                    settings=settings,
                    occurrences=occurrences,
                    client=client,
                )
            except CommentaryCheckFailedError:
                # The story keeps its links; its candidates are asked again
                # next run. Counted, and red below when no story was judged.
                checks_failed += 1
                continue
            checks_answered += 1
            linked += got
            members_without_vectors += unvectorised
        context.log.info(
            "linked %d commentary articles across %d stories "
            "(%d frozen, %d deferred to the next run, %d reranker requests)",
            linked,
            len(stories) - frozen - deferred,
            frozen,
            deferred,
            scorer.requests,
        )
        if members_without_vectors:
            context.log.warning(
                "%d story members had no vector; their stories drew fewer commentary candidates",
                members_without_vectors,
            )
    if checks_failed and not checks_answered:
        raise Failure(
            f"link_commentary: the commentary check failed for all {checks_failed} stories "
            "it was asked about; their links are unchanged"
        )
    return Output(
        linked,
        metadata={
            "linked": linked,
            "stories": len(stories) - frozen - deferred,
            "stories_frozen": frozen,
            "stories_deferred": deferred,
            "reranker_requests": scorer.requests,
            "reranker_documents": scorer.documents,
            "members_without_vectors": members_without_vectors,
            # Perspectives not offered to a story because they already sit
            # beside `commentary_stories_per_article` others, or beside one of
            # the same occurrence.
            "refused_at_cap": occurrences.refused["cap"],
            "refused_same_occurrence": occurrences.refused["same_occurrence"],
            "commentary_checks_failed": checks_failed,
        },
    )


@asset(group_name=GROUP, compute_kind="qdrant", deps=[link_commentary], retry_policy=RETRY)
def discover_debates(
    context: AssetExecutionContext,
    db: PostgresResource,
    llm: LlmResource,
    vector_store: VectorStoreResource,
) -> Output[int]:
    """Perspectives that fit no event story: join a running debate, or found one.

    Runs after commentary is linked on purpose (docs/decisions/0012): a
    perspective on an event that has a story belongs beside that story as
    commentary, and only what no event claimed is a candidate here. Then a
    piece joins the open debate whose founding pieces it is closest to in
    subject, or, with pieces from enough other newsrooms, founds a new one.

    Subject proposes and a question decides (docs/decisions/0023): with
    `debate_question_check`, the model keeps only pieces that argue one
    concrete question, both for a new debate and for a piece joining one. A
    group the model could not judge waits for the next run.
    """
    settings = get_settings()
    store = vector_store.store()
    client = llm.client()
    now = datetime.now(UTC)
    since = now - timedelta(days=settings.debate_window_days)
    joined = promoted = skipped = 0
    question_checks = question_checks_failed = 0
    held: dict[str, int] = defaultdict(int)

    with db.session() as session:
        homed = select(StoryArticle.article_id).union(select(StoryCommentary.article_id))
        pool = {
            a.id: a
            for a in session.scalars(
                select(Article)
                .options(selectinload(Article.outlet))
                .where(
                    # A discard -- a Weltwoche Daily bundle, a letters page, an
                    # advertisement headed «Meinung» -- is no voice.
                    Article.kind == ArticleKind.PERSPECTIVE,
                    Article.is_syndication_primary.is_(True),
                    Article.title != "",
                    Article.published_at >= since,
                    Article.id.notin_(homed),
                )
            )
            # A digest headline is no voice either, and left in the pool it
            # sinks the whole group it clusters with at the newsroom rule,
            # taking the genuine pieces beside it down too: a Weltwoche
            # bundle that mentioned Xhaka did that to the Xhaka debate.
            if not looks_like_digest(a.title)
        }
        debates = (
            session.scalars(
                select(Story)
                .options(
                    selectinload(Story.story_articles)
                    .selectinload(StoryArticle.article)
                    .selectinload(Article.outlet),
                    selectinload(Story.releases)
                    .selectinload(StoryRelease.sources)
                    .selectinload(StoryReleaseSource.article),
                )
                .where(
                    Story.kind == StoryKind.DEBATE,
                    Story.status.in_(TRACKABLE),
                    Story.last_activity_at >= now - timedelta(days=settings.debate_open_days + 1),
                )
            )
            .unique()
            .all()
        )
        opened = open_stories(
            debates,
            now=now,
            open_days=settings.debate_open_days,
            max_age_days=settings.debate_max_age_days,
            anchor_size=settings.story_anchor_size,
        )
        vectors = fetch_vectors(store, [*pool, *(anchor for o in opened for anchor in o.anchors)])
        context.log.info(
            "debates: %d unhomed perspectives, %d open debates", len(pool), len(opened)
        )

        # 1. join a running debate by subject, where the pieces argue its question
        if opened and pool:
            by_story = {o.story_id: o for o in opened}
            scores = anchor_scores(list(pool), [a for o in opened for a in o.anchors], vectors)
            proposed = {a_id: [o.story_id for o in opened] for a_id in pool}
            chosen = assign(proposed, by_story, scores, threshold=settings.debate_topic_min)
            rows = {story.id: story for story in debates}
            members_of = {s.id: [link.article for link in s.story_articles] for s in debates}
            gained: dict[uuid.UUID, list[Article]] = defaultdict(list)
            for article_id, story_id in chosen.items():
                gained[story_id].append(pool[article_id])
            for story_id, articles in gained.items():
                if settings.debate_question_check:
                    anchors = [
                        a for a in members_of[story_id] if a.id in by_story[story_id].anchors
                    ]
                    question_checks += 1
                    answer = check_debate(session, client, settings, [*anchors, *articles])
                    if answer is None:
                        # Neither joined nor founding elsewhere this run.
                        question_checks_failed += 1
                        for article in articles:
                            pool.pop(article.id, None)
                        continue
                    kept = on_the_debates_question(answer, anchors, articles)
                    held["joining_off_question"] += len(articles) - len(kept)
                    articles = kept
                for article in articles:
                    pool.pop(article.id, None)
                if articles:
                    joined += attach_articles(
                        session,
                        rows[story_id],
                        with_syndication_siblings(session, articles),
                        members=members_of[story_id],
                    )

        # 2. found new debates from what is left
        edges, scores = topic_edges(
            list(pool),
            vectors,
            floor=settings.debate_topic_min,
            neighbours=settings.cluster_neighbours,
        )
        grouping = group(
            list(pool),
            edges,
            scores,
            distance_cut=1.0 - settings.debate_topic_min,
            max_cluster_size=settings.cluster_max_size,
        )
        for members in sorted(grouping.clusters, key=len, reverse=True):
            articles = [pool[m] for m in members]
            # The newsroom rule first: a group that fails it even whole costs
            # no model call.
            verdict = decide_debate(articles, settings=settings)
            if not verdict.promote:
                skipped += 1
                held[verdict.reason] += 1
                continue
            if is_sport((a.url for a in articles), settings):
                skipped += 1
                held["sport"] += 1
                continue
            parts = [articles]
            if settings.debate_question_check:
                question_checks += 1
                answer = check_debate(session, client, settings, articles)
                if answer is None:
                    question_checks_failed += 1
                    continue
                by_article = {a.id: a for a in articles}
                parts = [[by_article[a] for a in group] for group in answer.groups]
                if not parts:
                    skipped += 1
                    held["no_shared_question"] += 1
                    continue
            for part in parts:
                again = decide_debate(part, settings=settings)
                if not again.promote:
                    skipped += 1
                    held[f"question_{again.reason}"] += 1
                    continue
                story = create_story(
                    session,
                    cluster_id=None,
                    slug=name_story(part, vectors, session, client, settings),
                    articles=with_syndication_siblings(session, part),
                    kind=StoryKind.DEBATE,
                )
                promoted += 1
                context.log.info(
                    "debate founded: /%s from %d newsrooms", story.slug, len(again.newsrooms)
                )

    if question_checks and question_checks_failed == question_checks:
        raise Failure(
            f"discover_debates: all {question_checks} question checks failed; "
            "no debate was founded or grown"
        )
    return Output(
        promoted,
        metadata={
            "new_debates": promoted,
            "pieces_joined": joined,
            "question_checks": question_checks,
            "question_checks_failed": question_checks_failed,
            "groups_below_gate": skipped,
            "below_gate_by_reason": MetadataValue.json(dict(held)),
            "min_newsrooms": settings.debate_min_newsrooms,
            "window_days": settings.debate_window_days,
            "topic_min": settings.debate_topic_min,
        },
    )


@asset(group_name=GROUP, compute_kind="postgres", deps=[discover_debates], retry_policy=RETRY)
def thread_stories(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Group stories into the subjects they share, and name each subject once.

    Last in the lane because it reads what the others wrote: the follow-up
    links `story_gate` records, and the check B verdicts on the founders of
    new events and new debates (docs/decisions/0032). Each new link is
    confirmed once by the subject check before it joins two stories; a name
    costs three calls, one per language, once per subject.
    """
    settings = get_settings()
    client = llm.client()
    with db.session() as session:
        grown = grow(session, client, settings)
        named = label_threads(session, client, settings)
    if grown["subject_checks"] and grown["subject_checks_failed"] == grown["subject_checks"]:
        raise Failure(
            f"thread_stories: all {grown['subject_checks']} subject checks failed; "
            "no link could join a subject"
        )
    if named.calls and named.failed == named.calls:
        # The subjects are grouped and stay grouped; only their blocks wait.
        # Green would hide that no block can appear until the provider answers.
        raise Failure(f"thread_stories: all {named.calls} naming calls failed")
    context.log.info(
        "threads: %d created, %d joined, %d members added, %d named",
        grown["threads_created"],
        grown["threads_joined"],
        grown["thread_members_added"],
        named.named,
    )
    return Output(
        grown["thread_members_added"],
        metadata={
            **grown,
            "threads_named": named.named,
            "naming_calls": named.calls,
            "naming_calls_failed": named.failed,
            # A name the checks refused leaves its subject unshown; counted
            # so a prompt that names badly is visible before readers miss it.
            "names_refused": named.refused,
            "naming_skipped_for_spend": named.skipped_for_spend,
        },
    )


__all__ = [
    "cluster_stories",
    "discover_debates",
    "embed",
    "link_commentary",
    "story_gate",
    "syndication_detect",
    "thread_stories",
]
