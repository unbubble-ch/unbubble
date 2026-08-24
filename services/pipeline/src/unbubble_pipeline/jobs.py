"""Jobs and schedules.

Two cadences: the ingest-to-synthesis chain runs hourly, and retention runs
once a night. Everything else is a backfill someone triggers deliberately.
"""

from dagster import (
    AssetSelection,
    DefaultScheduleStatus,
    ScheduleDefinition,
    define_asset_job,
)

from unbubble_pipeline.assets import retention_purge

hourly_pipeline_job = define_asset_job(
    name="hourly_pipeline",
    # `include_sources` so the prompt files are *observed* on every run.
    #
    # An observable source asset only reports a new data version when something
    # observes it, so without this the prompts would be declared as inputs and
    # then never read -- the assets downstream would never go unsynced and the
    # whole signal would be decorative. Observing is a file read and a sha256,
    # which is free next to anything else in this job.
    selection=AssetSelection.all(include_sources=True) - AssetSelection.assets(retention_purge),
    description="RSS -> full text -> clustering -> story gate -> synthesis.",
)

# Observing on its own, for the case the hourly run is not what you want: after
# editing a prompt, this says immediately whether the change is live and which
# assets it made stale, without waiting for the top of the hour or spending a
# model call to find out.
observe_prompts_job = define_asset_job(
    name="observe_prompts",
    # By key: `AssetSelection.assets` takes definitions or keys, and an
    # observable source asset is a `SourceAsset`, which is neither.
    selection=AssetSelection.keys("extract_prompt", "synthesis_prompt"),
    description="Re-read the prompt files and record their hashes.",
)

retention_job = define_asset_job(
    name="retention",
    selection=AssetSelection.assets(retention_purge),
    description="Nightly purge of the analysis store.",
)

# RUNNING, not the Dagster default of STOPPED: a deployment whose schedules
# have to be switched on by hand is a deployment that silently does nothing.
hourly_schedule = ScheduleDefinition(
    name="hourly_pipeline_schedule",
    job=hourly_pipeline_job,
    cron_schedule="7 * * * *",
    execution_timezone="Europe/Zurich",
    default_status=DefaultScheduleStatus.RUNNING,
)

retention_schedule = ScheduleDefinition(
    name="nightly_retention_schedule",
    job=retention_job,
    cron_schedule="30 3 * * *",
    execution_timezone="Europe/Zurich",
    default_status=DefaultScheduleStatus.RUNNING,
)

ALL_JOBS = [hourly_pipeline_job, observe_prompts_job, retention_job]
ALL_SCHEDULES = [hourly_schedule, retention_schedule]
