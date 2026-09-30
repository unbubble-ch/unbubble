"""The methodology page's data: parameters, corpus, guardrails, triage, cost.

This product's whole legitimacy argument against Ground News-style rating
panels is provenance (docs/product.md 1.3): unbubble cites a study instead
of judging in its own voice. The
same standard applies to the method itself -- a page that *claims* to be
transparent but hand-types its thresholds into prose is not transparent, it is
describing a snapshot that silently drifts from the running code. Every number
here is either read straight from `Settings` or computed live over the same
tables the pipeline writes; there is no third copy to fall out of sync.

This module touches `llm_call`, `synthesis_review` and `validation_report` --
none of them the analysis store (`services/api/tests/test_no_analysis_store_access.py`
enforces that boundary on the whole package, this file included).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from unbubble_api.deps import AppSettings, DbSession
from unbubble_api.queries import published_stories
from unbubble_api.schemas import (
    ClusteringParameters,
    CommentaryParameters,
    CorpusStats,
    CostByPurpose,
    CostStats,
    DebateParameters,
    EmbeddingMap,
    EmbeddingParameters,
    EmbeddingPoint,
    FrontpageParameters,
    GuardrailFailure,
    GuardrailStats,
    IngestionParameters,
    MethodologyParameters,
    MethodologyReport,
    PairRelationship,
    RelationshipSample,
    SingletonParameters,
    SourceStats,
    StoryGateParameters,
    StoryStats,
    StoryTrackingParameters,
    SynthesisParameters,
    SynthesisStats,
    TriageStats,
)
from unbubble_core.config import Settings
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.frontpage import FRONTPAGE_STORY_CAP, PAGE_BLOCKS, SECTION_FLOORS
from unbubble_core.llm.validation import BUCKETS, shape_of
from unbubble_core.models import (
    Article,
    EmbeddingMapPoint,
    LlmCall,
    Newsroom,
    Outlet,
    PairRelationshipSample,
    Story,
    Synthesis,
    SynthesisReview,
)
from unbubble_core.spend import spend_today

router = APIRouter(prefix="/methodology", tags=["methodology"])

#: How many guardrail failure shapes to show. The long tail beyond this is
#: real but not the point of a methodology page -- `syntheses_checked` and
#: `total_failures` still cover the whole window.
TOP_GUARDRAIL_SHAPES = 12

#: How many cost rows to show, i.e. one per `llm_call.purpose` value in
#: practice (extract, perspective, synthesize, synthesize_retry, review,
#: translate_headline) -- generous headroom for a new purpose to appear
#: without silently dropping off the page.
MAX_COST_PURPOSES = 20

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
            reranker_model=settings.model_reranker,
            rerank_threshold=settings.rerank_threshold,
            rerank_batch=settings.rerank_batch,
            distance_cut=settings.cluster_distance_cut,
            max_cluster_size=settings.cluster_max_size,
            syndication_similarity_threshold=settings.syndication_similarity_threshold,
        ),
        tracking=StoryTrackingParameters(
            attach_threshold=settings.story_attach_threshold,
            open_days=settings.story_open_days,
            max_age_days=settings.story_max_age_days,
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
            classifier_model=settings.model_extraction,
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
            quality_when_unrated=settings.frontpage_quality_when_unrated,
            max_age_hours=settings.frontpage_max_age_hours,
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
            revision_rounds=settings.review_revision_rounds,
            quote_max_words=settings.quote_max_words,
            daily_spend_cap_usd=settings.llm_daily_spend_cap_usd,
        ),
    )


def build_guardrail_stats(reports: list[dict[str, object]], *, window_days: int) -> GuardrailStats:
    """Rank guardrail failures the way `unbubble_pipeline.quality._guardrails` does.

    Takes already-fetched `validation_report` dicts rather than a session, so
    the ranking itself -- the part worth getting right -- is testable without a
    database.
    """
    counts: dict[tuple[str, str], int] = {}
    for report in reports:
        for bucket in BUCKETS:
            messages = report.get(bucket)
            if not isinstance(messages, list):
                continue
            for message in messages:
                key = (bucket, shape_of(str(message)))
                counts[key] = counts.get(key, 0) + 1

    total: int = sum(counts.values())
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])[:TOP_GUARDRAIL_SHAPES]
    return GuardrailStats(
        window_days=window_days,
        syntheses_checked=len(reports),
        total_failures=total,
        top=[
            GuardrailFailure(
                bucket=bucket,
                shape=shape,
                count=count,
                share=count / total if total else 0.0,
            )
            for (bucket, shape), count in ranked
        ],
    )


def build_triage_stats(rows: list[tuple[str | None, int]], *, window_days: int) -> TriageStats:
    """Turn `(verdict, distinct story count)` rows into the published/raised split."""
    by_verdict: dict[str | None, int] = {}
    for verdict, count in rows:
        by_verdict[verdict] = count
    approved = by_verdict.get("approve", 0)
    raised = by_verdict.get("raise", 0)
    total = approved + raised
    return TriageStats(
        window_days=window_days,
        approved=approved,
        raised=raised,
        raise_rate=raised / total if total else 0.0,
    )


def build_cost_stats(
    rows: list[tuple[str, int, int, float | None, int | None, int | None]],
    *,
    window_days: int,
    spend_today_usd: float,
    daily_cap_usd: float,
) -> CostStats:
    """Turn per-purpose aggregate rows into `CostStats`.

    Each row is `(purpose, calls, ok_calls, cost_usd_sum, prompt_tokens_sum,
    cached_prompt_tokens_sum)` -- exactly what one `GROUP BY purpose` query
    returns, so the SQL stays in the endpoint and the arithmetic here is
    testable without one.
    """
    by_purpose = [
        CostByPurpose(
            purpose=purpose,
            calls=calls,
            ok_calls=ok_calls,
            cost_usd=cost or 0.0,
            cache_hit_share=(cached / prompt_tokens)
            if prompt_tokens and cached is not None
            else None,
        )
        for purpose, calls, ok_calls, cost, prompt_tokens, cached in rows
    ]
    by_purpose.sort(key=lambda row: -row.cost_usd)
    return CostStats(
        window_days=window_days,
        spend_usd=sum(row.cost_usd for row in by_purpose),
        spend_today_usd=spend_today_usd,
        daily_cap_usd=daily_cap_usd,
        by_purpose=by_purpose[:MAX_COST_PURPOSES],
    )


@router.get("", summary="Live numbers behind the methodology page")
def get_methodology_report(
    db: DbSession,
    settings: AppSettings,
    window_days: Annotated[int, Query(ge=1, le=90)] = 30,
) -> MethodologyReport:
    now = datetime.now(UTC)
    since = now - timedelta(days=window_days)

    outlets_active = db.scalar(
        select(func.count()).select_from(Outlet).where(Outlet.active.is_(True))
    )
    newsroom_count = db.scalar(
        select(func.count(func.distinct(Outlet.newsroom_id))).where(Outlet.active.is_(True))
    )
    owner_count = db.scalar(
        select(func.count(func.distinct(Newsroom.owner_id)))
        .select_from(Newsroom)
        .join(Outlet, Outlet.newsroom_id == Newsroom.id)
        .where(Outlet.active.is_(True))
    )

    articles_total = db.scalar(select(func.count()).select_from(Article))
    articles_last_24h = db.scalar(
        select(func.count())
        .select_from(Article)
        .where(Article.fetched_at >= now - timedelta(hours=24))
    )

    story_rows: dict[StoryStatus, int] = {}
    for status, count in db.execute(select(Story.status, func.count()).group_by(Story.status)):
        story_rows[status] = count
    served = db.scalar(select(func.count()).select_from(published_stories().subquery())) or 0

    synthesis_rows: dict[SynthesisStatus, int] = {}
    for status, count in db.execute(
        select(Synthesis.status, func.count()).group_by(Synthesis.status)
    ):
        synthesis_rows[status] = count

    reports = list(
        db.scalars(
            select(Synthesis.validation_report).where(
                Synthesis.created_at >= since, Synthesis.validation_report.isnot(None)
            )
        )
    )
    guardrails = build_guardrail_stats(
        [report for report in reports if isinstance(report, dict)], window_days=window_days
    )

    triage_rows = db.execute(
        select(SynthesisReview.verdict, func.count(func.distinct(Synthesis.story_id)))
        .select_from(SynthesisReview)
        .join(Synthesis, Synthesis.id == SynthesisReview.synthesis_id)
        .where(SynthesisReview.reviewer.like("llm:%"), SynthesisReview.created_at >= since)
        .group_by(SynthesisReview.verdict)
    ).all()
    triage = build_triage_stats([tuple(row) for row in triage_rows], window_days=window_days)

    cost_rows = db.execute(
        select(
            LlmCall.purpose,
            func.count(),
            func.count().filter(LlmCall.ok.is_(True)),
            func.sum(LlmCall.cost_usd),
            func.sum(LlmCall.prompt_tokens),
            func.sum(LlmCall.cached_prompt_tokens),
        )
        .where(LlmCall.created_at >= since)
        .group_by(LlmCall.purpose)
    ).all()
    cost = build_cost_stats(
        [tuple(row) for row in cost_rows],
        window_days=window_days,
        spend_today_usd=spend_today(db),
        daily_cap_usd=settings.llm_daily_spend_cap_usd,
    )

    return MethodologyReport(
        parameters=build_parameters(settings),
        corpus=CorpusStats(
            outlets=SourceStats(
                outlets_active=outlets_active or 0,
                newsrooms=newsroom_count or 0,
                owners=owner_count or 0,
            ),
            articles_total=articles_total or 0,
            articles_last_24h=articles_last_24h or 0,
            stories=StoryStats(
                published=story_rows.get(StoryStatus.PUBLISHED, 0),
                candidate=story_rows.get(StoryStatus.CANDIDATE, 0),
                held=story_rows.get(StoryStatus.HELD, 0),
                retracted=story_rows.get(StoryStatus.RETRACTED, 0),
                merged=story_rows.get(StoryStatus.MERGED, 0),
                served=served,
            ),
            syntheses=SynthesisStats(
                published=synthesis_rows.get(SynthesisStatus.PUBLISHED, 0),
                draft=synthesis_rows.get(SynthesisStatus.DRAFT, 0),
                rejected=synthesis_rows.get(SynthesisStatus.REJECTED, 0),
            ),
        ),
        guardrails=guardrails,
        triage=triage,
        cost=cost,
        generated_at=now,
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
