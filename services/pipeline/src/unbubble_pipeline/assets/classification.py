"""The opinion label, for every article the crawl brought in."""

import uuid
from concurrent.futures import ThreadPoolExecutor

from dagster import AssetExecutionContext, Output, RetryPolicy, asset
from sqlalchemy import func, select

from unbubble_core.config import get_settings
from unbubble_core.models import Article
from unbubble_pipeline import opinion
from unbubble_pipeline.assets._common import (
    CAP_REACHED,
    budget_left,
    fail_if_nothing_worked,
    per_item,
)
from unbubble_pipeline.assets.ingestion import fetch_fulltext
from unbubble_pipeline.resources import LlmResource, PostgresResource

GROUP = "ingestion"
RETRY = RetryPolicy(max_retries=1, delay=60)


@asset(group_name=GROUP, compute_kind="deepseek", deps=[fetch_fulltext], retry_policy=RETRY)
def classify_opinion(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Report or opinion, for each unlabelled primary with text.

    Runs in the ingestion lane so the label exists before commentary is
    linked and before debate stories are discovered, both of which read it
    (docs/decisions/0012). One transaction per article, `llm_concurrency`
    abreast, the same shape as Stage 1; a provider failure halfway keeps the
    labels already written.
    """
    settings = get_settings()
    if not budget_left(context, db, None):
        return Output(0, metadata={"skipped": CAP_REACHED})
    client = llm.client()
    done = failed = 0

    with db.session() as session:
        pending = opinion.pending_articles(
            session, limit=settings.classify_batch_size, window_days=settings.classify_window_days
        )
        article_ids = [article.id for article in pending]
    context.log.info("classifying %d articles", len(article_ids))

    def one(article_id: uuid.UUID) -> bool:
        with db.session() as session:
            article = session.get(Article, article_id)
            if article is None:
                return False
            return opinion.classify_one(session, article, client, settings)

    guarded = per_item(one, context=context, asset="classify_opinion", default=False)

    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        for index, ok in enumerate(pool.map(guarded, article_ids), start=1):
            if ok:
                done += 1
            else:
                failed += 1
            if index % 50 == 0 or index == len(article_ids):
                context.log.info("classified %d/%d (%d failed)", index, len(article_ids), failed)

    fail_if_nothing_worked(asset="classify_opinion", done=done, failed=failed)

    with db.session() as session:
        labelled = session.scalar(
            select(func.count()).select_from(Article).where(Article.is_opinion.isnot(None))
        )
        opinions = session.scalar(
            select(func.count()).select_from(Article).where(Article.is_opinion.is_(True))
        )
    return Output(
        done,
        metadata={
            "classified": done,
            "failed": failed,
            "labelled_total": labelled or 0,
            "opinion_total": opinions or 0,
            "model": settings.model_extraction,
        },
    )


__all__ = ["classify_opinion"]
