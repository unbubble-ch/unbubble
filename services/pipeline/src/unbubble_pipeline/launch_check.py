"""Does Dagster launch runs after a deploy? The release waits for the answer.

On 2026-10-03 a dependency bump left the daemon unable to launch anything:
every run it created stayed unstarted, every schedule tick that tried to
create one failed, and for four hours nothing was ingested or written while
the API, the web front and every container reported healthy. The deploy had
checked exactly those, so it called the release verified.

Waiting for the schedule to prove the opposite is too slow to sit in a
release. Ingestion ticks at :07 and :37, synthesis at most once an hour, the
report at :50; the first run after that deploy was created 16 minutes after
it. So the release submits one run of its own, `observe_prompts`, which reads
two prompt files and asks no model, through the same queue the schedules use:
the daemon has to dequeue it and the Docker launcher has to start its
container before it counts. Any other run created since activation that
starts counts as well.

The rule that turns what Dagster reports into a verdict is `launch_verdict`,
kept free of the instance so the tests can hand it the states seen on
2026-10-03.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from dagster import RunsFilter

if TYPE_CHECKING:
    from collections.abc import Sequence

    from dagster import DagsterInstance

#: The run the release submits. Observing the prompt sources reads two files
#: and records their hashes: no model call, no write a later run depends on,
#: and a recorded hash is what the hourly run would record anyway.
PROBE_JOB = "observe_prompts"

#: Where the webserver and daemon containers mount the workspace.
WORKSPACE = "/opt/dagster/workspace.yaml"

#: How long the release waits for a started run. The queue normally starts a
#: run 10 to 16 seconds after creating it (four runs on production on the
#: morning of 2026-10-04), and run monitoring fails one that has not started in five
#: minutes (deploy/dagster/dagster.yaml). Twice that is the wait: a launch that
#: takes longer is a failure whatever the reason.
DEFAULT_TIMEOUT_SECONDS = 600
DEFAULT_INTERVAL_SECONDS = 30

#: A cancelled run says nothing either way. Every deploy cancels the run in
#: flight before it stops the daemon, and a run can be cancelled by hand.
_CANCELLED = frozenset({"CANCELED", "CANCELING"})


class Verdict(StrEnum):
    LAUNCHED = "launched"
    FAILED = "failed"
    WAITING = "waiting"


@dataclass(frozen=True, slots=True)
class RunSeen:
    job_name: str
    run_id: str
    status: str
    created: datetime
    #: Whether the run worker ever reported in. A run the launcher could not
    #: start fails without one, so FAILURE alone does not mean it launched.
    started: bool


@dataclass(frozen=True, slots=True)
class FailedTick:
    schedule: str
    at: datetime
    error: str


def launch_verdict(
    runs: Sequence[RunSeen], failed_ticks: Sequence[FailedTick]
) -> tuple[Verdict, str]:
    """Judge the runs created and the schedule ticks failed since activation.

    A failed tick fails the check even when some run did start: it is a
    schedule that cannot create its runs, which is how 2026-10-03 looked from
    the scheduler's side. A run that failed without ever starting fails it
    only when nothing else started, because then the launcher is the likely
    cause rather than one container.
    """
    if failed_ticks:
        tick = failed_ticks[0]
        return (
            Verdict.FAILED,
            f"schedule {tick.schedule} failed its tick at {tick.at:%H:%M:%S} UTC: {tick.error}",
        )
    counted = [run for run in runs if run.status not in _CANCELLED]
    started = [run for run in counted if run.started]
    if started:
        run = started[0]
        return Verdict.LAUNCHED, f"{run.job_name} {run.run_id} started ({run.status})"
    unlaunched = [run for run in counted if run.status == "FAILURE"]
    if unlaunched:
        run = unlaunched[0]
        return Verdict.FAILED, f"{run.job_name} {run.run_id} failed before it started"
    if counted:
        states = ", ".join(sorted({run.status for run in counted}))
        return Verdict.WAITING, f"{len(counted)} run(s) created, none started yet ({states})"
    return Verdict.WAITING, "no run created yet"


def _runs_since(instance: DagsterInstance, since: datetime) -> list[RunSeen]:
    # Run storage keeps `create_timestamp` as naive UTC and drops the zone of
    # the bound without converting it, so the bound has to be UTC already.
    records = instance.get_run_records(
        filters=RunsFilter(created_after=since.astimezone(UTC)), limit=50
    )
    return [
        RunSeen(
            job_name=record.dagster_run.job_name,
            run_id=record.dagster_run.run_id,
            status=record.dagster_run.status.value,
            created=record.create_timestamp,
            started=record.start_time is not None,
        )
        for record in records
    ]


def _failed_ticks_since(instance: DagsterInstance, since: datetime) -> list[FailedTick]:
    failed: list[FailedTick] = []
    for state in instance.all_instigator_state():
        for tick in instance.get_ticks(
            state.instigator_origin_id, state.selector_id, after=since.timestamp()
        ):
            if tick.status.value != "FAILURE":
                continue
            message = tick.error.message.strip().splitlines() if tick.error else []
            failed.append(
                FailedTick(
                    schedule=tick.instigator_name,
                    at=datetime.fromtimestamp(tick.timestamp, tz=UTC),
                    error=message[-1] if message else "no error recorded",
                )
            )
    return sorted(failed, key=lambda tick: tick.at)


def report(instance: DagsterInstance) -> None:
    """What an operator needs to see when the check fails: runs and daemons."""
    print("-- most recent runs (created UTC, status, started, job, run id)")
    for record in instance.get_run_records(limit=12):
        run = record.dagster_run
        started = "started" if record.start_time is not None else "never started"
        print(
            f"   {record.create_timestamp:%Y-%m-%d %H:%M:%S}  {run.status.value:11} "
            f"{started:13} {run.job_name:28} {run.run_id}"
        )
    print("-- daemons (type, healthy, last heartbeat UTC, errors)")
    for daemon_type, status in instance.get_daemon_statuses().items():
        beat = status.last_heartbeat
        when = (
            datetime.fromtimestamp(beat.timestamp, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
            if beat
            else "never"
        )
        errors = list(beat.errors or []) if beat else []
        print(f"   {daemon_type:30} healthy={status.healthy} last={when} errors={len(errors)}")
        for error in errors[:3]:
            lines = error.message.strip().splitlines()
            print(f"      {lines[-1] if lines else error.cls_name}")


def submit_probe() -> int:
    """Submit one `PROBE_JOB` run to the queue, the way a schedule's run arrives.

    Through the CLI because submitting needs the code location, which only
    the workspace knows; `ops backfill` launches the same way.
    """
    cmd = ["dagster", "job", "launch", "-j", PROBE_JOB, "-w", WORKSPACE]
    print(" ".join(cmd))
    return subprocess.call(cmd)  # noqa: S603  # fixed argv, no shell


def await_launch(
    instance: DagsterInstance,
    *,
    since: datetime,
    probe: bool,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
) -> int:
    """Exit 0 once a run created since ``since`` has started, 1 when none does in time."""
    if probe and submit_probe() != 0:
        print(f"!! could not submit the {PROBE_JOB} probe run")
        report(instance)
        return 1
    deadline = time.monotonic() + timeout_seconds
    while True:
        verdict, reason = launch_verdict(
            _runs_since(instance, since), _failed_ticks_since(instance, since)
        )
        if verdict is Verdict.LAUNCHED:
            print(f"Dagster launches runs: {reason}")
            return 0
        if verdict is Verdict.FAILED:
            print(f"!! Dagster is not launching runs: {reason}")
            report(instance)
            return 1
        if time.monotonic() >= deadline:
            print(
                f"!! no run created since {since:%H:%M:%S} UTC started "
                f"within {timeout_seconds} s: {reason}"
            )
            report(instance)
            return 1
        print(f"   {reason}; checking again in {interval_seconds} s")
        time.sleep(interval_seconds)
