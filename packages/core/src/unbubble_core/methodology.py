"""Counting the figures the methodology page reports, and keeping the result.

The pipeline runs `compute_figures` once an hour and stores the result with
`store_figures`; the API serves the stored set (`latest_figures`). Counting at
request time cost about two seconds on every call -- the guardrail ranking
alone parses every validation report in the window, 51,811 of them for the
30-day window on 2026-10-02 -- for numbers that move by the hour.

The queries and the arithmetic are the ones a per-request count would run; what
differs is when they run, and the stored `generated_at` is what lets the page
say so.

This module touches `llm_call`, `synthesis`, `synthesis_review`, `story`,
`article`, `outlet` and `newsroom` metadata -- never the analysis store, and
never an article's text.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.llm.validation import BUCKETS, shape_of
from unbubble_core.models import (
    Article,
    LlmCall,
    MethodologySnapshot,
    Newsroom,
    Outlet,
    Story,
    Synthesis,
    SynthesisReview,
)
from unbubble_core.releases import published_stories
from unbubble_core.schemas.methodology import (
    CorpusStats,
    CostByPurpose,
    CostStats,
    GuardrailFailure,
    GuardrailStats,
    MethodologyFigures,
    SourceStats,
    StoryStats,
    SynthesisStats,
    TriageStats,
)
from unbubble_core.spend import spend_today

__all__ = [
    "FIGURES_WINDOW_DAYS",
    "MAX_COST_PURPOSES",
    "TOP_GUARDRAIL_SHAPES",
    "build_cost_stats",
    "build_guardrail_stats",
    "build_triage_stats",
    "compute_figures",
    "latest_figures",
    "store_figures",
]

#: The window every stored count covers. One window, because the figures are
#: taken ahead of time and a caller cannot ask for a window of its own.
FIGURES_WINDOW_DAYS = 30

#: How many guardrail failure shapes to show. The long tail beyond this is
#: real but not the point of a methodology page -- `syntheses_checked` and
#: `total_failures` still cover the whole window.
TOP_GUARDRAIL_SHAPES = 12

#: How many cost rows to show, i.e. one per `llm_call.purpose` value in
#: practice (extract, perspective, synthesize, synthesize_retry, review,
#: translate_headline) -- generous headroom for a new purpose to appear
#: without silently dropping off the page.
MAX_COST_PURPOSES = 20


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
    returns, so the SQL stays in `compute_figures` and the arithmetic here is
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


def _corpus(db: Session, now: datetime) -> CorpusStats:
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

    story_rows: dict[StoryStatus, int] = dict(
        db.execute(select(Story.status, func.count()).group_by(Story.status)).all()
    )
    served = db.scalar(select(func.count()).select_from(published_stories().subquery())) or 0

    synthesis_rows: dict[SynthesisStatus, int] = dict(
        db.execute(select(Synthesis.status, func.count()).group_by(Synthesis.status)).all()
    )

    return CorpusStats(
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
    )


def compute_figures(
    db: Session,
    *,
    daily_cap_usd: float,
    window_days: int = FIGURES_WINDOW_DAYS,
    now: datetime | None = None,
) -> MethodologyFigures:
    """Count everything the page reports, over the window ending `now`."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=window_days)

    # Annotated because `Any` inside the JSON column's type makes mypy give up
    # on choosing a `select()` overload, and the result would be inferred empty.
    reports: list[dict[str, Any] | None] = list(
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
    triage = build_triage_stats(list(triage_rows), window_days=window_days)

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
        list(cost_rows),
        window_days=window_days,
        spend_today_usd=spend_today(db),
        daily_cap_usd=daily_cap_usd,
    )

    return MethodologyFigures(
        window_days=window_days,
        corpus=_corpus(db, now),
        guardrails=guardrails,
        triage=triage,
        cost=cost,
    )


def store_figures(db: Session, figures: MethodologyFigures, *, generated_at: datetime) -> None:
    """Replace the stored set for this window. The caller commits."""
    values = {
        "window_days": figures.window_days,
        "figures": figures.model_dump(mode="json"),
        "generated_at": generated_at,
    }
    db.execute(
        insert(MethodologySnapshot)
        .values(**values)
        .on_conflict_do_update(index_elements=["window_days"], set_=values)
    )


def latest_figures(
    db: Session, window_days: int = FIGURES_WINDOW_DAYS
) -> tuple[MethodologyFigures, datetime] | None:
    """The stored set and when it was taken, or None before the first run.

    Validated on the way out, so a stored set the current schema does not
    describe is an error here rather than a page quietly missing a number.
    """
    snapshot = db.get(MethodologySnapshot, window_days)
    if snapshot is None:
        return None
    return MethodologyFigures.model_validate(snapshot.figures), snapshot.generated_at
