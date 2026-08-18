"""Jobs and schedules.

Two cadences: the ingest-to-synthesis chain runs hourly, and retention runs
once a night. Everything else is a backfill someone triggers deliberately.
"""

from dagster import (
    AssetSelection,
    ScheduleDefinition,
    define_asset_job,
)

from perspekt_pipeline.assets import retention_purge

hourly_pipeline_job = define_asset_job(
    name="hourly_pipeline",
    selection=AssetSelection.all() - AssetSelection.assets(retention_purge),
    description="RSS -> full text -> clustering -> story gate -> synthesis.",
)

retention_job = define_asset_job(
    name="retention",
    selection=AssetSelection.assets(retention_purge),
    description="Nightly purge of the analysis store.",
)

hourly_schedule = ScheduleDefinition(
    name="hourly_pipeline_schedule",
    job=hourly_pipeline_job,
    cron_schedule="7 * * * *",
    execution_timezone="Europe/Zurich",
)

retention_schedule = ScheduleDefinition(
    name="nightly_retention_schedule",
    job=retention_job,
    cron_schedule="30 3 * * *",
    execution_timezone="Europe/Zurich",
)

ALL_JOBS = [hourly_pipeline_job, retention_job]
ALL_SCHEDULES = [hourly_schedule, retention_schedule]
