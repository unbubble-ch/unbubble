"""Display-safe snapshots used by the methodology page."""

from datetime import UTC, datetime, timedelta

from dagster import AssetExecutionContext, Failure, Output, asset

from unbubble_core.config import get_settings
from unbubble_core.methodology import compute_figures, store_figures
from unbubble_pipeline.export_relationships import (
    WINDOW_DAYS,
    export_embedding_map,
    export_pair_relationships,
)
from unbubble_pipeline.resources import PostgresResource, VectorStoreResource


@asset(group_name="methodology")
def methodology_figures(
    context: AssetExecutionContext, vector_store: VectorStoreResource
) -> Output[int]:
    """Refresh both real-data figures without erasing a usable old sample."""
    window_start = datetime.now(UTC) - timedelta(days=WINDOW_DAYS)
    # Both figures read the same vectors; one store is one connection.
    store = vector_store.store()
    points = export_embedding_map(window_start, store)
    pairs = export_pair_relationships(window_start, store)
    if not points or not pairs:
        raise Failure(
            f"methodology figures incomplete: embedding points={points}, relationship pairs={pairs}"
        )
    context.log.info("refreshed methodology figures: %d points, %d pairs", points, pairs)
    return Output(
        points + pairs, metadata={"embedding_points": points, "relationship_pairs": pairs}
    )


@asset(group_name="methodology")
def methodology_report(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Take the methodology page's counts and store them for the API to serve.

    Hourly, because the counts move with ingestion and synthesis, which run
    through the day; taken per request they cost the API about two seconds a
    call (2026-10-02). The stored row is replaced only once the whole set is
    counted, so a failed run leaves the previous set and its date in place
    rather than a half-counted page.
    """
    taken = datetime.now(UTC)
    with db.session() as session:
        figures = compute_figures(
            session, daily_cap_usd=get_settings().llm_daily_spend_cap_usd, now=taken
        )
        store_figures(session, figures, generated_at=taken)
    checked = figures.guardrails.syntheses_checked
    context.log.info(
        "stored methodology figures: %d syntheses checked, %d stories served",
        checked,
        figures.corpus.stories.served,
    )
    return Output(
        checked,
        metadata={
            "window_days": figures.window_days,
            "syntheses_checked": checked,
            "guardrail_failures": figures.guardrails.total_failures,
            "stories_served": figures.corpus.stories.served,
            "articles_last_24h": figures.corpus.articles_last_24h,
        },
    )


__all__ = ["methodology_figures", "methodology_report"]
