"""Display-safe snapshots used by the methodology figures."""

from datetime import UTC, datetime, timedelta

from dagster import AssetExecutionContext, Failure, Output, asset

from unbubble_pipeline.export_relationships import (
    WINDOW_DAYS,
    export_embedding_map,
    export_pair_relationships,
)
from unbubble_pipeline.resources import VectorStoreResource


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


__all__ = ["methodology_figures"]
