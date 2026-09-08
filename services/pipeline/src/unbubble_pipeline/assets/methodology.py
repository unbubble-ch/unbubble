"""Display-safe snapshots used by the methodology figures."""

from datetime import UTC, datetime, timedelta

from dagster import AssetExecutionContext, Failure, Output, asset

from unbubble_pipeline.export_relationships import (
    WINDOW_DAYS,
    export_embedding_map,
    export_pair_relationships,
)


@asset(group_name="methodology")
def methodology_figures(context: AssetExecutionContext) -> Output[int]:
    """Refresh both real-data figures without erasing a usable old sample."""
    window_start = datetime.now(UTC) - timedelta(days=WINDOW_DAYS)
    points = export_embedding_map(window_start)
    pairs = export_pair_relationships(window_start)
    if not points or not pairs:
        raise Failure(
            f"methodology figures incomplete: embedding points={points}, relationship pairs={pairs}"
        )
    context.log.info("refreshed methodology figures: %d points, %d pairs", points, pairs)
    return Output(
        points + pairs, metadata={"embedding_points": points, "relationship_pairs": pairs}
    )


__all__ = ["methodology_figures"]
