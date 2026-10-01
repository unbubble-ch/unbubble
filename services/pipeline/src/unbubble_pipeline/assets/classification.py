"""The opinion label and the article kind, for every article the crawl brought in."""

import uuid
from concurrent.futures import ThreadPoolExecutor

from dagster import AssetExecutionContext, Output, RetryPolicy, asset
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.config import get_settings
from unbubble_core.enums import ArticleKind
from unbubble_core.models import Article
from unbubble_pipeline import article_kind, opinion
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

    The label is the «Meinung» mark readers see (docs/decisions/0012); where
    an article is placed is its kind's business (`classify_kind`). One
    transaction per article, `llm_concurrency` abreast, the same shape as
    Stage 1; a provider failure halfway keeps the labels already written.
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


def kind_totals(session: Session) -> dict[ArticleKind | None, int]:
    """How many articles carry each kind, for the asset's metadata.

    Materialised with `.all()` first: a SQLAlchemy result has a `keys()`
    method, so `dict(result)` takes it for a mapping and indexes it. That failed
    `classify_kind` on its first production run after the stage-2 deploy,
    and with it every story founded in that run.
    """
    rows = session.execute(select(Article.kind, func.count()).group_by(Article.kind)).tuples()
    return dict(rows.all())


@asset(group_name=GROUP, compute_kind="deepseek", deps=[fetch_fulltext], retry_policy=RETRY)
def classify_kind(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Report, perspective or discard, for each primary without a kind.

    Beside `classify_opinion`, not after it and not instead of it: the two
    labels answer different questions (docs/decisions/0023). The kind decides
    where an article may go, so `cluster_stories` waits on this asset, and an
    article the provider could not classify is held out of placement until a
    later run reads it. The same batch, window and shape as the opinion label.
    """
    settings = get_settings()
    if not settings.classify_kind:
        return Output(0, metadata={"skipped": "classify_kind is off"})
    if not budget_left(context, db, None):
        return Output(0, metadata={"skipped": CAP_REACHED})
    client = llm.client()
    done = failed = 0

    with db.session() as session:
        pending = article_kind.pending_articles(
            session, limit=settings.classify_batch_size, window_days=settings.classify_window_days
        )
        article_ids = [article.id for article in pending]
    context.log.info("classifying the kind of %d articles", len(article_ids))

    def one(article_id: uuid.UUID) -> bool:
        with db.session() as session:
            article = session.get(Article, article_id)
            if article is None:
                return False
            return article_kind.classify_one(session, article, client, settings)

    guarded = per_item(one, context=context, asset="classify_kind", default=False)

    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        for index, ok in enumerate(pool.map(guarded, article_ids), start=1):
            if ok:
                done += 1
            else:
                failed += 1
            if index % 50 == 0 or index == len(article_ids):
                context.log.info("kind of %d/%d (%d failed)", index, len(article_ids), failed)

    fail_if_nothing_worked(asset="classify_kind", done=done, failed=failed)

    with db.session() as session:
        counts = kind_totals(session)
    return Output(
        done,
        metadata={
            "classified": done,
            "failed": failed,
            **{f"{kind.value}_total": counts.get(kind, 0) for kind in ArticleKind},
            "model": settings.model_extraction,
        },
    )


__all__ = ["classify_kind", "classify_opinion"]
