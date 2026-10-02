"""The Dagster definitions resolve, and the hourly schedule does not stack runs.

Both halves of the overlap guard are asserted: the run carries the tag the
coordinator limits, and the schedule declines to tick while a run is in flight.
"""

import uuid

from dagster import DagsterInstance, DagsterRun, DagsterRunStatus, build_schedule_context
from dagster._core.test_utils import instance_for_test

from unbubble_pipeline.jobs import (
    HOURLY_QUEUE,
    IN_FLIGHT,
    INGEST_QUEUE,
    QUEUE_TAG,
    hourly_pipeline_job,
    ingest_job,
    ingest_schedule,
    methodology_figures_job,
    methodology_figures_schedule,
    methodology_report_job,
    methodology_report_schedule,
    skip_while_running,
    synthesis_job,
    synthesis_schedule,
)


def _run(instance: DagsterInstance, status: DagsterRunStatus, job: str = "hourly_pipeline") -> None:
    instance.run_storage.add_run(DagsterRun(job_name=job, run_id=str(uuid.uuid4()), status=status))


def test_each_lane_carries_its_limited_tag() -> None:
    assert ingest_job.tags[QUEUE_TAG] == INGEST_QUEUE
    assert synthesis_job.tags[QUEUE_TAG] == HOURLY_QUEUE


def test_lanes_do_not_overlap_in_assets() -> None:
    """The point of the split: no asset in both, so a slow model never sits
    inside the ingest run."""
    ingest = {str(k) for k in ingest_job.selection.resolve(_repo().asset_graph)}
    synth = {str(k) for k in synthesis_job.selection.resolve(_repo().asset_graph)}
    assert not (ingest & synth), ingest & synth
    assert "AssetKey(['synthesize'])" in synth
    assert "AssetKey(['story_gate'])" in ingest


def _repo():  # type: ignore[no-untyped-def]
    from unbubble_pipeline.definitions import defs

    return defs.get_repository_def()


def test_the_whole_repository_resolves() -> None:
    """A bare import succeeds on definitions the code server then refuses to
    load, so resolve every asset, check, job and schedule the way it does."""
    repo = _repo()
    assert repo.get_all_jobs()
    assert repo.schedule_defs
    assert repo.asset_checks_defs_by_key


def test_the_schedules_themselves_skip_while_their_lane_is_in_flight() -> None:
    """Through the public evaluation path, so the wiring is what is tested."""
    for schedule, job in ((ingest_schedule, "ingest"), (synthesis_schedule, "synthesise")):
        with instance_for_test() as instance:
            _run(instance, DagsterRunStatus.STARTED, job=job)
            data = schedule.evaluate_tick(build_schedule_context(instance=instance))
            assert not data.run_requests, job
            assert data.skip_message, job

    with instance_for_test() as instance:
        data = ingest_schedule.evaluate_tick(build_schedule_context(instance=instance))
        # The job's own tags are merged onto the run by the launcher, not by
        # `evaluate_tick`, so the tag itself is asserted on the job above.
        assert len(data.run_requests) == 1


def test_tick_runs_when_nothing_is_in_flight() -> None:
    guard = skip_while_running("ingest")
    with instance_for_test() as instance:
        _run(instance, DagsterRunStatus.SUCCESS, job="ingest")
        _run(instance, DagsterRunStatus.FAILURE, job="ingest")
        _run(instance, DagsterRunStatus.CANCELED, job="ingest")
        assert guard(build_schedule_context(instance=instance)) is True


def test_methodology_figures_have_a_daily_job_and_running_schedule() -> None:
    # Resolve the complete repository as CI and Dagster do. Asset-job name
    # collisions are only detected at this point, not when the definitions are
    # first imported or an individual selection is resolved.
    _repo().get_all_jobs()
    assert methodology_figures_schedule.job.name == methodology_figures_job.name
    assert methodology_figures_job.name == "methodology_figures_refresh"
    assert methodology_figures_schedule.cron_schedule == "10 4 * * *"
    hourly = {str(k) for k in hourly_pipeline_job.selection.resolve(_repo().asset_graph)}
    assert "AssetKey(['methodology_figures'])" not in hourly


def test_methodology_counts_are_taken_hourly_outside_both_lanes() -> None:
    """Hourly is the staleness the page promises (its SWR window is the same
    hour), and outside the lanes so a slow count never delays a feed poll."""
    _repo().get_all_jobs()
    assert methodology_report_job.name == "methodology_report_refresh"
    assert methodology_report_schedule.job.name == methodology_report_job.name
    assert methodology_report_schedule.cron_schedule == "50 * * * *"
    assert QUEUE_TAG not in methodology_report_job.tags
    assert methodology_report_schedule.default_status.value == "RUNNING"
    for lane in (ingest_job, synthesis_job, hourly_pipeline_job):
        assets = {str(k) for k in lane.selection.resolve(_repo().asset_graph)}
        assert "AssetKey(['methodology_report'])" not in assets


def test_tick_is_skipped_while_a_run_is_queued_or_started() -> None:
    """A queued tick counts as in flight too -- that is exactly the backlog this
    guard exists to prevent -- but a synthetic QUEUED run needs a remote job
    origin the test cannot fake, so the two launch states stand in for it here;
    `IN_FLIGHT` is asserted to include QUEUED separately."""
    assert DagsterRunStatus.QUEUED in IN_FLIGHT
    guard = skip_while_running("ingest")
    for status in (DagsterRunStatus.STARTING, DagsterRunStatus.STARTED):
        with instance_for_test() as instance:
            _run(instance, status, job="ingest")
            assert guard(build_schedule_context(instance=instance)) is False, status


def test_other_jobs_do_not_block_the_hourly_tick() -> None:
    """Retention or a backfill running is not a reason to skip ingestion."""
    with instance_for_test() as instance:
        _run(instance, DagsterRunStatus.STARTED, job="retention")
        _run(instance, DagsterRunStatus.STARTED, job="synthesise")
        assert skip_while_running("ingest")(build_schedule_context(instance=instance)) is True


def test_backfill_shares_the_hourly_queue_key() -> None:
    """A backfill and the hourly run select the same pending stories; letting
    them execute at once would spend every call twice."""
    from unbubble_pipeline.jobs import synthesis_backfill_job

    assert synthesis_backfill_job.tags[QUEUE_TAG] == HOURLY_QUEUE


def test_the_synthesis_tick_reads_both_lanes_from_the_run_table() -> None:
    """Through `evaluate_tick`, so the rule's inputs are what Dagster stores:
    a fresh instance runs at once, and a synthesis run just made is not due
    again (the rule itself is pinned in test_one_story_per_occurrence)."""
    with instance_for_test() as instance:
        data = synthesis_schedule.evaluate_tick(build_schedule_context(instance=instance))
        assert len(data.run_requests) == 1

    with instance_for_test() as instance:
        _run(instance, DagsterRunStatus.SUCCESS, job="synthesise")
        data = synthesis_schedule.evaluate_tick(build_schedule_context(instance=instance))
        assert not data.run_requests
