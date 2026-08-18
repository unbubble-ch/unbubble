"""Phase 2: embeddings, clustering, and the story gate.

Cross-language clustering is the riskiest technical component of the product:
a German and a French article about the same event have to land close together
in vector space. CLAUDE.md 4.3 requires the embedding benchmark to run *before*
any of this is wired up -- see ``docs/decisions/0002-embedding-model.md``.
"""

from dagster import AssetExecutionContext, Output, asset

from perspekt_core.config import get_settings
from perspekt_pipeline.assets.ingestion import syndication_detect
from perspekt_pipeline.resources import LlmResource, PostgresResource

GROUP = "clustering"


@asset(group_name=GROUP, compute_kind="qdrant", deps=[syndication_detect])
def embed(context: AssetExecutionContext, db: PostgresResource, llm: LlmResource) -> Output[int]:
    """Embed new articles into Qdrant.

    Phase 2. Point payload is restricted to ``article_id``, ``outlet_id``,
    ``language`` and ``published_at`` -- nothing display-worthy, nothing full
    text (CLAUDE.md 6). Qdrant holds only derived data and is never backed up;
    it is rebuilt by re-running this asset.
    """
    del db, llm
    settings = get_settings()
    context.log.info("embed not implemented yet (Phase 2)")
    return Output(
        0,
        metadata={
            "model": settings.model_embedding,
            "collection": settings.qdrant_collection,
            "phase": "2 - not implemented",
        },
    )


@asset(group_name=GROUP, compute_kind="python", deps=[embed])
def cluster_stories(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Group the rolling window into clusters. Deliberately boring.

    Phase 2. Embedding similarity over a rolling 7-day window plus a lexical
    boost from shared named entities (names, dates and places transfer well
    across DE/FR/IT). Thresholds are config, and clusters are disposable: a
    backfill recreates them.
    """
    del db
    settings = get_settings()
    context.log.info("cluster_stories not implemented yet (Phase 2)")
    return Output(
        0,
        metadata={
            "window_days": settings.cluster_window_days,
            "threshold": settings.cluster_similarity_threshold,
            "phase": "2 - not implemented",
        },
    )


@asset(group_name=GROUP, compute_kind="python", deps=[cluster_stories])
def story_gate(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Promote clusters that clear the newsroom gate into stories.

    Phase 2. The gate counts distinct ``newsroom_id`` reached through
    outlet -> newsroom, with syndication groups collapsed to one. Promotion
    denormalises the counts onto the story and snapshots its membership;
    re-clustering may later propose a merge, logged in ``story_merge``, but
    never mutates a published story's slug or URL.
    """
    del db
    settings = get_settings()
    context.log.info("story_gate not implemented yet (Phase 2)")
    return Output(
        0,
        metadata={
            "min_newsrooms": settings.story_gate_min_newsrooms,
            "phase": "2 - not implemented",
        },
    )
