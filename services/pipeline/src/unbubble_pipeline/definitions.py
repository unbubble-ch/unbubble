"""Top-level Dagster ``Definitions`` for the unbubble code location."""

import structlog
from dagster import Definitions

from unbubble_core.config import get_settings
from unbubble_pipeline.assets import ALL_ASSETS
from unbubble_pipeline.assets.checks import ALL_CHECKS
from unbubble_pipeline.jobs import ALL_JOBS, ALL_SCHEDULES
from unbubble_pipeline.resources import RESOURCES

log = structlog.get_logger(__name__)


def _init_sentry() -> None:
    """Silent pipeline failures are stories that never publish (docs/ARCHITECTURE.md 5)."""
    settings = get_settings()
    if settings.sentry_dsn is None:
        # Settings refuse this outside `local` unless allow_missing_sentry is
        # set; here it is at least never silent.
        log.error(
            "sentry.disabled", reason="no UNBUBBLE_SENTRY_DSN", environment=settings.environment
        )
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
    asset_checks=ALL_CHECKS,
    jobs=ALL_JOBS,
    schedules=ALL_SCHEDULES,
    resources=RESOURCES,
)
