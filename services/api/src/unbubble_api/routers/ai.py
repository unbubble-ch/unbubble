"""The `/ai` page's data: which models, what they cost, and every prompt.

The page argues that our use of language models is inspectable. That argument
survives exactly as long as the page reads from the running system, so nothing
here is typed prose: models come from `Settings`, tokens and cost from the
`llm_call` ledger, and the prompts from the same `prompts/` directory
`load_prompt` reads at call time. A prompt edited and deployed changes this
response on the next request.

Serving the prompts in full is the deliberate part. They are instructions to a
model that only ever sees article text as untrusted data, and publishing them
lets a publisher check what we ask about their work -- which is worth more
than the little a reader could do with them.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from unbubble_api.deps import AppSettings, DbSession
from unbubble_api.schemas import (
    AiReport,
    CorpusScale,
    CostComparison,
    FootprintEstimate,
    ModelUse,
    PromptFile,
    TokenUsage,
)
from unbubble_core.config import Settings
from unbubble_core.enums import StoryStatus
from unbubble_core.llm import footprint, pricing
from unbubble_core.llm.prompts import PROMPT_ROLES, load_prompt, prompt_names
from unbubble_core.models import Article, LlmCall, Newsroom, Outlet, Story

router = APIRouter(prefix="/ai", tags=["ai"])

#: Default reporting window. Thirty days rather than the methodology page's
#: shorter one because this window answers "what does running this cost",
#: which a week of unusual news would misreport in either direction.
DEFAULT_WINDOW_DAYS = 30


def _models(settings: Settings) -> list[ModelUse]:
    """Every model in the pipeline, by the job it does.

    Embedding and reranking are here although they write no text: they decide
    which articles are called one story, and a reader who is told "AI writes
    the comparison" and not "AI decides what is being compared" has been told
    the smaller half.
    """
    jobs = (
        ("extraction", settings.model_extraction),
        ("synthesis", settings.model_synthesis),
        # `model_review` unset does not mean no reviewer: the synthesis model
        # does that job, exactly as `triage.py` resolves it. Reporting the raw
        # `None` would tell a reader nothing checks the text, which is the
        # opposite of what an unset value means here.
        ("review", settings.model_review or settings.model_synthesis),
        ("embedding", settings.model_embedding),
        (
            "reranker",
            settings.jev_model
            if settings.reranker_api_format == "jev"
            else settings.model_reranker,
        ),
        ("decisions", settings.jev_model if settings.decisions_backend == "jev" else None),
    )
    return [
        ModelUse(job=job, model=str(model), served_as=pricing.served_as(str(model)))
        for job, model in jobs
        if model
    ]


def _prompts() -> list[PromptFile]:
    """Every prompt on disk, in the registry's order, text and all.

    A file with no `PROMPT_ROLES` entry is still served -- silently dropping it
    would make the page's "all of them" false in the one case that matters, a
    prompt somebody added without describing. It is served under the `other`
    stage, which the page renders as an undescribed prompt rather than hiding.
    """
    order = list(PROMPT_ROLES)
    names = sorted(
        prompt_names(), key=lambda name: (order.index(name) if name in order else 999, name)
    )
    out: list[PromptFile] = []
    for name in names:
        text, digest = load_prompt(name)
        role = PROMPT_ROLES.get(name)
        out.append(
            PromptFile(
                name=name,
                digest=digest,
                stage=role.stage if role else "other",
                reader_facing=bool(role and role.reader_facing),
                text=text,
            )
        )
    return out


@router.get("", response_model=AiReport, summary="How unbubble uses language models")
def get_ai_report(
    db: DbSession,
    settings: AppSettings,
    window_days: Annotated[int, Query(ge=1, le=365)] = DEFAULT_WINDOW_DAYS,
) -> AiReport:
    since = datetime.now(UTC) - timedelta(days=window_days)
    calls, prompt_sum, cached_sum, completion_sum, cost_sum = db.execute(
        select(
            func.count(),
            func.sum(LlmCall.prompt_tokens),
            func.sum(LlmCall.cached_prompt_tokens),
            func.sum(LlmCall.completion_tokens),
            func.sum(LlmCall.cost_usd),
        ).where(LlmCall.created_at >= since)
    ).one()
    # SUM over a window without a call is NULL. Turning that into zero here
    # rather than in SQL keeps the nullability visible to the type checker,
    # which cannot see that COALESCE(..., 0) is never NULL.
    prompt_tokens = prompt_sum or 0
    cached_tokens = cached_sum or 0
    completion_tokens = completion_sum or 0
    cost = cost_sum or 0.0

    outlets_active = db.scalar(
        select(func.count()).select_from(Outlet).where(Outlet.active.is_(True))
    )
    newsrooms = db.scalar(
        select(func.count(func.distinct(Newsroom.id)))
        .select_from(Newsroom)
        .join(Outlet, Outlet.newsroom_id == Newsroom.id)
        .where(Outlet.active.is_(True))
    )
    articles_7d = db.scalar(
        select(func.count())
        .select_from(Article)
        .where(Article.fetched_at >= datetime.now(UTC) - timedelta(days=7))
    )

    stories_in_window = db.scalar(
        select(func.count())
        .select_from(Story)
        .where(Story.status == StoryStatus.PUBLISHED, Story.first_published_at >= since)
    )

    estimate = footprint.estimate(
        prompt_tokens=prompt_tokens,
        cached_prompt_tokens=cached_tokens,
        completion_tokens=completion_tokens,
    )

    return AiReport(
        corpus=CorpusScale(
            outlets=outlets_active or 0,
            newsrooms=newsrooms or 0,
            articles_last_7d=articles_7d or 0,
            stories_in_window=stories_in_window or 0,
        ),
        models=_models(settings),
        usage=TokenUsage(
            window_days=window_days,
            calls=calls,
            prompt_tokens=prompt_tokens,
            cached_prompt_tokens=cached_tokens,
            completion_tokens=completion_tokens,
        ),
        cost=CostComparison(
            paid_usd=round(cost, 2),
            alternative_model=pricing.COMPARISON_MODEL,
            alternative_chf=round(pricing.flat_cost(prompt_tokens, completion_tokens), 2),
            alternative_input_rate_chf=pricing.COMPARISON_RATES_CHF[0],
            alternative_output_rate_chf=pricing.COMPARISON_RATES_CHF[1],
        ),
        footprint=FootprintEstimate(
            billed_prompt_tokens=estimate.billed_prompt_tokens,
            kwh=estimate.kwh,
            litres=estimate.litres,
            grams_co2=estimate.grams_co2,
            streaming_hours=estimate.streaming_hours,
            beef_grams=estimate.beef_grams,
        ),
        prompts=_prompts(),
        human_approves_every_text=not settings.review_auto_publish,
        fulltext_retention_days=settings.fulltext_retention_days,
        quote_max_words=settings.quote_max_words,
        perspective_max_pieces=settings.perspective_max_pieces,
        generated_at=datetime.now(UTC),
    )
