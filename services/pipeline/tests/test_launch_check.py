"""The verdict the release waits on, fed the run states production has shown."""

from datetime import UTC, datetime

from unbubble_pipeline.launch_check import FailedTick, RunSeen, Verdict, launch_verdict
from unbubble_pipeline.ops import main as ops_main

AT = datetime(2026, 10, 3, 17, 37, tzinfo=UTC)


def run(status: str, *, started: bool, job: str = "ingest") -> RunSeen:
    return RunSeen(
        job_name=job, run_id=f"{job}-{status}", status=status, created=AT, started=started
    )


def test_a_started_run_is_a_launch() -> None:
    verdict, reason = launch_verdict([run("STARTED", started=True, job="observe_prompts")], [])
    assert verdict is Verdict.LAUNCHED
    assert "observe_prompts" in reason


def test_a_run_that_finished_also_launched() -> None:
    assert launch_verdict([run("SUCCESS", started=True)], [])[0] is Verdict.LAUNCHED
    # Its step failed, but a worker ran it: launching works.
    assert launch_verdict([run("FAILURE", started=True)], [])[0] is Verdict.LAUNCHED


def test_nothing_created_yet_is_waiting() -> None:
    assert launch_verdict([], []) == (Verdict.WAITING, "no run created yet")


def test_runs_left_unstarted_are_waiting_not_launched() -> None:
    """2026-10-03 from the run table: created, never started."""
    verdict, reason = launch_verdict(
        [run("NOT_STARTED", started=False), run("QUEUED", started=False, job="observe_prompts")],
        [],
    )
    assert verdict is Verdict.WAITING
    assert "NOT_STARTED" in reason
    assert "QUEUED" in reason


def test_a_cancelled_run_counts_for_nothing() -> None:
    """Every deploy cancels the run in flight; neither a launch nor a failure."""
    assert launch_verdict([run("CANCELED", started=True)], [])[0] is Verdict.WAITING
    assert launch_verdict([run("CANCELING", started=True)], [])[0] is Verdict.WAITING
    assert launch_verdict([run("CANCELED", started=False)], [])[0] is Verdict.WAITING


def test_a_run_that_failed_before_starting_fails_the_check() -> None:
    verdict, reason = launch_verdict([run("FAILURE", started=False)], [])
    assert verdict is Verdict.FAILED
    assert "before it started" in reason


def test_one_started_run_outweighs_one_that_never_did() -> None:
    runs = [run("FAILURE", started=False), run("STARTED", started=True, job="observe_prompts")]
    assert launch_verdict(runs, [])[0] is Verdict.LAUNCHED


def test_a_failed_schedule_tick_fails_the_check_even_beside_a_launch() -> None:
    """2026-10-03 from the scheduler's side: the ticks that tried to create runs failed."""
    tick = FailedTick(schedule="ingest_schedule", at=AT, error="syntax error at or near $1")
    verdict, reason = launch_verdict([run("SUCCESS", started=True)], [tick])
    assert verdict is Verdict.FAILED
    assert "ingest_schedule" in reason
    assert "17:37:00" in reason
    assert "syntax error" in reason


def test_the_cli_reads_the_activation_time_as_utc(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    seen = {}

    def fake(instance, **kwargs):  # type: ignore[no-untyped-def]
        seen.update(kwargs)
        return 0

    monkeypatch.setattr("unbubble_pipeline.ops.DagsterInstance.get", lambda: object())
    monkeypatch.setattr("unbubble_pipeline.launch_check.await_launch", fake)
    assert ops_main(["await-launch", "--since", "2026-10-03T17:21:00Z", "--probe"]) == 0
    assert seen["since"] == datetime(2026, 10, 3, 17, 21, tzinfo=UTC)
    assert seen["probe"] is True
    assert seen["timeout_seconds"] == 600


def test_reads_runs_and_ticks_from_a_real_instance(capsys, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The instance calls behind the verdict, against Dagster's own storage."""
    from dagster import DagsterInstance, job, op

    from unbubble_pipeline.launch_check import _failed_ticks_since, _runs_since, report

    @op
    def noop() -> None:
        return None

    @job
    def probe() -> None:
        noop()

    # A local instance, not an ephemeral one: only it has schedule storage.
    with DagsterInstance.local_temp(str(tmp_path)) as instance:
        before = datetime.now(UTC)
        assert probe.execute_in_process(instance=instance).success
        runs = _runs_since(instance, before)
        assert [(r.job_name, r.status, r.started) for r in runs] == [("probe", "SUCCESS", True)]
        assert launch_verdict(runs, _failed_ticks_since(instance, before))[0] is Verdict.LAUNCHED
        assert _runs_since(instance, datetime.now(UTC)) == []
        report(instance)
    assert "probe" in capsys.readouterr().out
