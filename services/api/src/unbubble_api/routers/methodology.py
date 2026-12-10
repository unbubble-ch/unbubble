"""The methodology page's data: parameters, corpus, guardrails, triage, cost.

This product's whole legitimacy argument against Ground News-style rating
panels is provenance (docs/product.md 1.3): unbubble cites a study instead
of judging in its own voice. The
same standard applies to the method itself -- a page that *claims* to be
transparent but hand-types its thresholds into prose is not transparent, it is
describing a snapshot that silently drifts from the running code. Every number
here is either read straight from `Settings` or counted over the same tables
the pipeline writes; there is no third copy to fall out of sync.

The counts are taken by the pipeline once an hour and stored
(`unbubble_core.methodology`); this router reads the latest set and says when
it was taken. Nothing here touches the analysis store
(`services/api/tests/test_no_analysis_store_access.py` enforces that boundary
on the whole package, this file included).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from unbubble_api.deps import AppSettings, DbSession
from unbubble_api.errors import ErrorDetail
from unbubble_api.schemas import (
    ClusteringParameters,
    CommentaryParameters,
    DebateParameters,
    EmbeddingMap,
    EmbeddingParameters,
    EmbeddingPoint,
    FrontpageParameters,
    IngestionParameters,
    MethodologyParameters,
    MethodologyReport,
    PairRelationship,
    RelationshipSample,
    SingletonParameters,
    StoryGateParameters,
    StoryTrackingParameters,
    SynthesisParameters,
)
from unbubble_core.config import Settings
from unbubble_core.frontpage import (
    FRONTPAGE_STORY_CAP,
    LIFTED_SECTIONS,
    PAGE_BLOCKS,
    SECTION_FLOORS,
    SECTIONS,
)
from unbubble_core.methodology import latest_figures
from unbubble_core.models import EmbeddingMapPoint, PairRelationshipSample
from unbubble_core.occurrence import NEWS_CYCLE_HOURS

router = APIRouter(prefix="/methodology", tags=["methodology"])

#: Kept in sync by hand with `unbubble_pipeline.export_relationships.WINDOW_DAYS`
#: -- the export table itself has no column for the window it was drawn from,
#: only `generated_at`, so this is what the figure's caption states as "the
#: last N days" rather than something computed from the rows.
EXPORT_WINDOW_DAYS = 7


def build_parameters(settings: Settings) -> MethodologyParameters:
    """Group the running configuration the way the prose refers to it.

    A pure function of `Settings`, deliberately: it is what makes "the ±15 cut
    is unbubble's decision, read here" a checkable sentence rather than a claim.
    """
    jev_pairs = settings.reranker_api_format == "jev"
    jev_checks = settings.decisions_backend == "jev"
    pair_model = settings.jev_model if jev_pairs else settings.model_reranker
    return MethodologyParameters(
        ingestion=IngestionParameters(
            crawl_delay_seconds=settings.crawl_delay_seconds,
            request_timeout_seconds=settings.request_timeout_seconds,
            fetch_batch_size=settings.fetch_batch_size,
            teaser_max_chars=settings.teaser_max_chars,
            article_retention_days=settings.fulltext_retention_days,
            user_agent=settings.user_agent,
        ),
        embedding=EmbeddingParameters(
            model=settings.model_embedding,
            dimensions=settings.embedding_dim,
            body_chars=settings.embedding_body_chars,
            window_days=settings.embed_window_days,
            backfill_days=settings.embed_backfill_days,
            neighbours=settings.cluster_neighbours,
        ),
        clustering=ClusteringParameters(
            blob_threshold=settings.cluster_blob_threshold,
            similarity_threshold=settings.cluster_similarity_threshold,
            reranker_model=pair_model,
            rerank_threshold=settings.rerank_threshold,
            rerank_batch=settings.rerank_batch,
            distance_cut=settings.cluster_distance_cut,
            max_cluster_size=settings.cluster_max_size,
            syndication_similarity_threshold=settings.syndication_similarity_threshold,
            pair_scorer="decision_model" if jev_pairs else "cross_encoder",
            decision_model=settings.jev_model if jev_checks else None,
            kind_min_confidence=settings.jev_kind_min_confidence if jev_checks else None,
        ),
        tracking=StoryTrackingParameters(
            attach_threshold=settings.story_attach_threshold,
            open_days=settings.story_open_days,
            max_age_days=settings.story_max_age_days,
            news_cycle_hours=NEWS_CYCLE_HOURS,
        ),
        story_gate=StoryGateParameters(
            min_newsrooms=settings.story_gate_min_newsrooms,
            one_sided_min_newsrooms=settings.story_gate_one_sided_min_newsrooms,
            sport_filtered=settings.topic_filter_sport,
            sport_share_threshold=settings.sport_share_threshold,
        ),
        debates=DebateParameters(
            min_newsrooms=settings.debate_min_newsrooms,
            two_sides_suffice=settings.debate_two_sides_suffice,
            window_days=settings.debate_window_days,
            open_days=settings.debate_open_days,
            max_age_days=settings.debate_max_age_days,
            topic_min=settings.debate_topic_min,
            classifier_model=settings.jev_model if jev_checks else settings.model_extraction,
            classifier_lead_chars=settings.classify_lead_chars,
        ),
        singletons=SingletonParameters(
            window_days=settings.singleton_window_days,
            max_cluster_rate=settings.singleton_cluster_rate_max,
            min_articles=settings.singleton_min_articles,
            min_connectedness=settings.singleton_connectedness_min,
            max_per_run=settings.singleton_max_per_run,
        ),
        commentary=CommentaryParameters(
            window_days=settings.commentary_window_days,
            topic_min=settings.commentary_topic_min,
            event_min=settings.commentary_event_min,
            per_story=settings.commentary_per_story,
            stories_per_article=settings.commentary_stories_per_article,
            neighbours=settings.commentary_neighbours,
            rerank_ceiling=settings.commentary_rerank_max,
        ),
        frontpage=FrontpageParameters(
            section_cap=settings.frontpage_section_cap,
            lean_ratio=settings.frontpage_lean_ratio,
            lead_max_age_hours=settings.frontpage_lead_max_age_hours,
            recency_half_life_hours=settings.frontpage_recency_half_life_hours,
            reach_full_at=settings.frontpage_reach_full,
            weight_recency=settings.frontpage_weight_recency,
            weight_quality=settings.frontpage_weight_quality,
            weight_reach=settings.frontpage_weight_reach,
            commentary_lift=settings.frontpage_commentary_lift,
            lifted_sections=[key for key in SECTIONS if key in LIFTED_SECTIONS],
            quality_when_unrated=settings.frontpage_quality_when_unrated,
            max_age_hours=settings.frontpage_max_age_hours,
            scarce_max_age_days=settings.frontpage_scarce_max_age_days,
            min_pool=settings.frontpage_min_pool,
            fresh_min=settings.frontpage_fresh_min,
            fresh_max_age_hours=settings.frontpage_fresh_max_age_hours,
            daily_jitter=settings.frontpage_daily_jitter,
            blind_spot_floor=SECTION_FLOORS["for_the_left"],
            section_count=len(PAGE_BLOCKS),
            story_cap=FRONTPAGE_STORY_CAP,
            lean_left_max=settings.lean_left_max,
            lean_right_min=settings.lean_right_min,
            contested_spread=settings.lean_contested_spread,
        ),
        synthesis=SynthesisParameters(
            model_extraction=settings.model_extraction,
            model_synthesis=settings.model_synthesis,
            model_review=settings.model_review,
            auto_publish=settings.review_auto_publish,
            batch_size=settings.synthesis_batch_size,
            story_concurrency=settings.synthesis_story_concurrency,
            resynthesis_cooldown_hours=settings.resynthesis_cooldown_hours,
            resynthesis_cooldown_first_day_hours=settings.resynthesis_cooldown_first_day_hours,
            resynthesis_first_day_hours=settings.resynthesis_first_day_hours,
            revision_rounds=settings.review_revision_rounds,
            quote_max_words=settings.quote_max_words,
            perspective_max_pieces=settings.perspective_max_pieces,
            daily_spend_cap_usd=settings.llm_daily_spend_cap_usd,
        ),
    )


@router.get(
    "",
    summary="The numbers behind the methodology page",
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorDetail,
            "description": "The pipeline has not stored a set of figures yet.",
        }
    },
)
def get_methodology_report(db: DbSession, settings: AppSettings) -> MethodologyReport:
    """The running configuration, and the counts the pipeline last took.

    The counts are read, not computed: `methodology_report_refresh` takes them
    once an hour (`unbubble_core.methodology`). Counting them here cost about
    two seconds per request on 2026-10-02, most of it parsing every validation
    report of the last 30 days, for figures that move by the hour.

    A 503 rather than zeros before the first run: a page printing "0 stories,
    0 syntheses checked" would state something false with every appearance of
    being measured.
    """
    stored = latest_figures(db)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No methodology figures stored yet; run methodology_report_refresh.",
        )
    figures, generated_at = stored
    return MethodologyReport(
        parameters=build_parameters(settings),
        corpus=figures.corpus,
        guardrails=figures.guardrails,
        triage=figures.triage,
        cost=figures.cost,
        generated_at=generated_at,
    )


@router.get("/embedding-map", summary="A dated sample of the embedding space")
def get_embedding_map(db: DbSession) -> EmbeddingMap:
    """The figure behind §3.3: where a real week of articles actually sits.

    Read straight from `embedding_map_point`, written by the pipeline-side
    `unbubble_pipeline.export_relationships` (never generated here -- the
    projection needs the vectors, and this service has no path to Qdrant).
    """
    rows = list(db.scalars(select(EmbeddingMapPoint)))
    generated_at = max((row.generated_at for row in rows), default=None)
    return EmbeddingMap(
        points=[
            EmbeddingPoint(
                x=row.x,
                y=row.y,
                language=row.language.value,
                title=row.title,
                outlet_slug=row.outlet_slug,
                story_slug=row.story_slug,
            )
            for row in rows
        ],
        generated_at=generated_at,
        window_days=EXPORT_WINDOW_DAYS,
    )


@router.get("/pair-relationships", summary="A dated sample of cosine vs. reranker scores")
def get_pair_relationships(db: DbSession) -> RelationshipSample:
    """The figure behind §3.4: what cosine says against what the reranker says.

    Same source as `embedding_map`: written by `export_relationships`, read
    here only. `same_story` is the ground truth neither score is -- the gate's
    own, already-published decision.
    """
    rows = list(db.scalars(select(PairRelationshipSample)))
    generated_at = max((row.generated_at for row in rows), default=None)
    return RelationshipSample(
        pairs=[
            PairRelationship(
                cosine=row.cosine,
                reranker_score=row.reranker_score,
                same_story=row.same_story,
                cross_language=row.cross_language,
            )
            for row in rows
        ],
        generated_at=generated_at,
        window_days=EXPORT_WINDOW_DAYS,
    )
