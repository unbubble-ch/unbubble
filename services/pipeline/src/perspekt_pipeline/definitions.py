"""Top-level Dagster ``Definitions`` for the perspekt code location."""

import structlog
from dagster import Definitions

from perspekt_core.config import get_settings
from perspekt_pipeline.assets import ALL_ASSETS
from perspekt_pipeline.jobs import ALL_JOBS, ALL_SCHEDULES
from perspekt_pipeline.resources import RESOURCES

log = structlog.get_logger(__name__)


def _init_sentry() -> None:
    """Silent pipeline failures are stories that never publish (CLAUDE.md 5)."""
    settings = get_settings()
    if settings.sentry_dsn is None:
        return
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.environment,
        traces_sample_rate=0.1,
    )


_init_sentry()

defs = Definitions(
    assets=ALL_ASSETS,
    jobs=ALL_JOBS,
    schedules=ALL_SCHEDULES,
    resources=RESOURCES,
)
