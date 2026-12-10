"""``python -m unbubble_pipeline.health`` -- is the model pipeline working?

The gap this fills is specific. Between 2026-08-21 and 22 every model call
failed on an absent credential for over a day, and nothing showed it: the assets
reported success, the site kept serving the syntheses it already had, and
"stories stopped updating" is indistinguishable from a quiet news day. The
credential bug is fixed and an asset that achieves nothing now fails loudly, but
until error tracking is wired up (docs/project-status.md 10 (open item 6)) there is still no
standing answer to "is inference healthy right now".

So: one command, no infrastructure, reading the ledger we already write. It
prints what a monitoring backend would have alerted on, and it exits non-zero
when something is wrong so a cron job or a human can act on it.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import Float, cast, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus
from unbubble_core.models import (
    Article,
    Feed,
    LlmCall,
    Story,
    StoryArticle,
    StoryRelease,
    Synthesis,
)
from unbubble_core.spend import over_cap, spend_today

#: A window long enough to span several hourly runs, short enough that a
#: problem that started this morning is still the dominant signal.
WINDOW = timedelta(hours=24)


#: How long the pipeline may be silent before that is itself the problem.
#:
#: The schedule is hourly and the quietest real hour still ingests something, so
#: three hours of complete silence is not a quiet news day, it is a stopped
#: pipeline.
MAX_SILENCE = timedelta(hours=3)


def _staleness(session: Session, now: datetime) -> list[str]:
    """Has anything happened recently at all?

    This is the check that was missing, and it is the one that matters most.
    Every other number here is an aggregate over 24 hours, so a pipeline that
    died fourteen hours ago still showed a full day of healthy-looking calls and
    this command printed "healthy" -- while four zombie Dagster runs held every
    concurrency slot and nothing had been ingested since the previous afternoon.

    An aggregate cannot see a stop. Only a timestamp can.
    """
    print("last activity")
    problems: list[str] = []
    checks = (
        ("articles ingested", select(func.max(Article.fetched_at))),
        ("model calls", select(func.max(LlmCall.created_at))),
        ("syntheses written", select(func.max(Synthesis.created_at))),
    )
    for label, statement in checks:
        last = session.scalar(statement)
        if last is None:
            print(f"  {label:20} never")
            problems.append(f"{label}: never happened")
            continue
        hours = (now - last).total_seconds() / 3600
        stale = (now - last) > MAX_SILENCE
        print(
            f"  {label:20} {last:%Y-%m-%d %H:%M} ({hours:.1f}h ago)"
            f"{'   <-- STALE' if stale else ''}"
        )
        if stale:
            problems.append(f"{label}: nothing for {hours:.1f}h")
    return problems


#: A queued run older than this has been waiting behind something, not for a slot.
MAX_QUEUE_AGE = timedelta(hours=2)
#: A STARTED run emits an event every few seconds; this long without one and its
#: worker is dead. Generous, because fetch_fulltext legitimately spends minutes
#: inside one step at polite crawl delays.
MAX_RUN_IDLE = timedelta(minutes=30)
#: How long each scheduled lane may go without a success before that is a
#: stopped scheduler rather than a slow hour: ingest ticks twice an hour,
#: synthesis once.
LANE_ALLOWANCE = {
    "ingest": timedelta(hours=1, minutes=30),
    "synthesise": timedelta(hours=3),
}


def _scheduler(now: datetime) -> list[str]:
    """Is Dagster actually running the schedules?

    Everything else in this command reads the application database, which is
    exactly why it stayed green for four days while the scheduler was wedged:
    manual runs kept ingesting, so freshness looked fine. Only Dagster's own run
    table can say whether the *schedule* is doing it. Three questions, each a way
    the queue has actually failed:

    * a run QUEUED for hours -- something ahead of it never finished;
    * a run STARTED with no event for half an hour -- its worker died and the
      DefaultRunLauncher cannot notice (dagster.yaml explains why);
    * a lane with no success inside its allowance -- whatever the reason.
    """
    settings = get_settings()
    url = make_url(str(settings.database_url)).set(database=settings.dagster_database_name)
    problems: list[str] = []
    print("\nscheduler")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            queued = conn.execute(
                text("select run_id, create_timestamp from runs where status='QUEUED'")
            ).all()
            started = conn.execute(
                text(
                    "select r.run_id, r.pipeline_name, max(e.timestamp) "
                    "from runs r left join event_logs e on e.run_id = r.run_id "
                    "where r.status='STARTED' group by r.run_id, r.pipeline_name"
                )
            ).all()
            lanes = conn.execute(
                text(
                    "select pipeline_name, max(update_timestamp) from runs "
                    "where status='SUCCESS' and pipeline_name in ('ingest','synthesise') "
                    "group by pipeline_name"
                )
            ).all()
    finally:
        engine.dispose()
    last_ok: dict[str, datetime] = {str(name): ts for name, ts in lanes}

    # Timestamps in Dagster's tables are naive UTC.
    def age(ts: datetime | None) -> timedelta | None:
        return None if ts is None else now - ts.replace(tzinfo=UTC)

    print(f"  queued {len(queued):>3}   started {len(started):>3}   image {settings.git_sha}")
    for run_id, created in queued:
        waited = age(created)
        if waited and waited > MAX_QUEUE_AGE:
            problems.append(f"run {run_id[:8]} queued for {waited.total_seconds() / 3600:.1f}h")
    for run_id, job, last_event in started:
        idle = age(last_event)
        if idle is None or idle > MAX_RUN_IDLE:
            since = (
                "never emitted an event"
                if idle is None
                else f"idle {idle.total_seconds() / 60:.0f} min"
            )
            problems.append(
                f"run {run_id[:8]} ({job}) STARTED but {since} -- zombie; "
                "`make ops ARGS=fail-zombies`"
            )
    for lane, allowed in LANE_ALLOWANCE.items():
        since_ok = age(last_ok.get(lane))
        if since_ok is None:
            print(f"  last {lane} success: never")
            problems.append(f"{lane} has never succeeded")
            continue
        hours = since_ok.total_seconds() / 3600
        stale = "   <-- STALE" if since_ok > allowed else ""
        print(f"  last {lane} success: {hours:.1f}h ago{stale}")
        if since_ok > allowed:
            problems.append(f"no successful {lane} run for {hours:.1f}h")
    return problems


MIN_DISK_FREE_SHARE = 0.10
MIN_DISK_FREE_BYTES = 5 * 1024**3


def _disk() -> list[str]:
    """Free space is the one resource a pipeline exhausts silently over weeks:
    Postgres, Qdrant, image layers and logs all grow, and nothing else here
    would notice until a write failed inside a run."""
    path = get_settings().disk_path
    usage = shutil.disk_usage(path)
    free_share = usage.free / usage.total
    free_gib = usage.free / 1024**3
    total_gib = usage.total / 1024**3
    print(f"\ndisk {path}: {free_gib:.1f} GiB free of {total_gib:.0f} ({free_share:.0%})")
    if usage.free < MIN_DISK_FREE_BYTES or free_share < MIN_DISK_FREE_SHARE:
        return [f"disk {path} has {free_gib:.1f} GiB free ({free_share:.0%})"]
    return []


def _backup(now: datetime) -> list[str]:
    """Require the last fully uploaded and verified backup to be recent."""
    settings = get_settings()
    if settings.backup_success_path is None:
        print("\nbackup: freshness monitoring not configured")
        return []
    marker = Path(settings.backup_success_path)
    try:
        modified = datetime.fromtimestamp(marker.stat().st_mtime, tz=UTC)
    except FileNotFoundError:
        print(f"\nbackup: no success marker at {marker}")
        return ["no verified off-site backup has succeeded"]
    except OSError as exc:
        # Anything else the filesystem can say -- permission denied on a parent
        # directory, a stale mount -- means the marker's age is unknown, which
        # is not the same claim as "no backup ran" and must not be reported as
        # one. Returned as a problem rather than raised because this is one of
        # nine checks: a monitor that dies on the backup question stops
        # answering the other eight, and the outage it exists to catch
        # disappears behind its own stack trace.
        print(f"\nbackup: cannot read {marker}: {exc.strerror}")
        return [f"backup freshness unknown: cannot read {marker} ({exc.strerror})"]
    age = now - modified
    age_hours = age.total_seconds() / 3600
    print(f"\nbackup: last verified upload {age_hours:.1f}h ago")
    if age > timedelta(hours=settings.backup_max_age_hours):
        return [f"last verified off-site backup is {age_hours:.1f}h old"]
    return []


#: How long the API may take to say it is ready. Readiness is one `SELECT 1`
#: and answers in well under a second; ten is a process that is not serving.
API_READY_TIMEOUT_SECONDS = 10.0


def _api() -> list[str]:
    """Whether the API answers its own readiness probe.

    Everything else here reads the pipeline's ledgers, and all of it stayed
    green on 2026-12-10 while the API sat at its memory limit and answered
    nothing for hours: the pipeline was publishing, the scheduler was running,
    and the site hung. Docker had marked the container unhealthy, which tells
    nobody.
    """
    url = get_settings().api_ready_url
    if url is None:
        print("\napi: readiness monitoring not configured")
        return []
    try:
        response = httpx.get(url, timeout=API_READY_TIMEOUT_SECONDS)
    except httpx.TimeoutException:
        print(f"\napi: no answer from {url} in {API_READY_TIMEOUT_SECONDS:.0f}s")
        return [f"API did not answer {url} within {API_READY_TIMEOUT_SECONDS:.0f}s"]
    except httpx.HTTPError as exc:
        print(f"\napi: {url} unreachable: {exc!r}")
        return [f"API unreachable at {url}: {type(exc).__name__}"]
    print(f"\napi: {url} answered {response.status_code}")
    if response.status_code != httpx.codes.OK:
        return [f"API not ready: {url} answered {response.status_code}"]
    return []


def _triage(session: Session, since: datetime) -> None:
    """What the LLM reviewer decided in the window, and how many stories still wait.

    Informational, not a problem: a high raise rate is a prompt question, not an
    outage. The number that would be a problem -- ready stories nobody has
    triaged for hours -- is the synthesise lane's own success age, reported above.
    """
    from unbubble_core.models import SynthesisReview

    rows = session.execute(
        select(SynthesisReview.verdict, func.count(func.distinct(SynthesisReview.synthesis_id)))
        .where(SynthesisReview.reviewer.like("llm:%"), SynthesisReview.created_at >= since)
        .group_by(SynthesisReview.verdict)
    ).all()
    counts: dict[str | None, int] = {}
    for verdict, n in rows:
        counts[verdict] = n
    approved, raised = counts.get("approve", 0), counts.get("raise", 0)
    total = approved + raised
    share = f"  ({raised / total:.0%} raised)" if total else ""
    print(f"\ntriage, last 24h: approved {approved}   raised {raised}{share}")


@dataclass(slots=True)
class Report:
    """What the checks found, before anyone renders it.

    The verdict exists twice over -- once as printed text for a human at a
    terminal, once as this. The alerter used to reconstruct the second from the
    first by looking for a line beginning "PROBLEMS", which made the exact
    wording of a console message load-bearing for whether anyone got told.
    """

    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def exit_code(self) -> int:
        return 1 if self.problems else 0


def _publication(session: Session, now: datetime) -> list[str]:
    """Is anything actually reaching readers?"""
    published = (
        session.scalar(
            select(func.count())
            .select_from(Story)
            .where(
                Story.status == StoryStatus.PUBLISHED,
                Story.published_release_id.is_not(None),
            )
        )
        or 0
    )
    newest = session.scalar(select(func.max(Story.first_published_at)))
    when = f"{newest:%Y-%m-%d %H:%M}" if newest else "none"
    print(f"\npublished stories: {published}   newest: {when}")
    if published == 0:
        return ["zero published stories: the site is serving an empty front page"]
    if newest is not None and now - newest > timedelta(hours=12):
        age = (now - newest).total_seconds() / 3600
        return [f"newest published story is {age:.0f}h old"]
    return []


def _spend(session: Session) -> list[str]:
    """How much of today's cap is gone, and whether the LLM assets are skipping."""
    settings = get_settings()
    spent = spend_today(session)
    cap = settings.llm_daily_spend_cap_usd
    capped = over_cap(spent, cap)
    flag = "   <-- CAP REACHED" if capped else ""
    print(f"\nspend today: USD {spent:.2f} of {cap:.2f} cap{flag}")
    if not capped:
        return []
    return [
        f"daily spend cap reached (USD {spent:.2f} >= {cap:.2f}); LLM assets are skipping batches"
    ]


def _call_rates(session: Session, since: datetime) -> tuple[list[str], float]:
    """Success rate per purpose, and what the window cost.

    Zero successes with attempts is the outage shape; a low rate is a prompt or
    provider drifting. Both want a human, at different urgencies, so both are
    reported and only the first is fatal.
    """
    rows = session.execute(
        select(
            LlmCall.purpose,
            func.count(),
            func.count().filter(LlmCall.ok.is_(True)),
            func.sum(cast(LlmCall.cost_usd, Float)),
            func.avg(LlmCall.latency_ms).filter(LlmCall.ok.is_(True)),
        )
        .where(LlmCall.created_at >= since)
        .group_by(LlmCall.purpose)
        .order_by(LlmCall.purpose)
    ).all()

    problems: list[str] = []
    if not rows:
        problems.append("no model calls at all in the window -- is the schedule running?")
        print("  (none)")

    total_cost = 0.0
    for purpose, calls, ok, cost, latency in rows:
        cost = float(cost or 0.0)
        total_cost += cost
        rate = (ok or 0) / calls if calls else 0.0
        flag = "" if rate >= 0.5 else "   <-- FAILING"
        print(
            f"  {purpose:20} {ok or 0:>4}/{calls:<4} ok  "
            f"{rate * 100:5.1f}%  USD {cost:6.3f}  "
            f"{int(latency or 0):>6}ms{flag}"
        )
        if calls and not ok:
            problems.append(f"{purpose}: {calls} calls, none succeeded")
        elif rate < 0.5:
            problems.append(f"{purpose}: only {rate * 100:.0f}% of calls succeeded")
    return problems, total_cost


def _model_calls(session: Session, since: datetime) -> list[str]:
    """The model ledger over the window: success rates, cost and cache hits."""
    print(f"\nmodel calls, last {int(WINDOW.total_seconds() // 3600)}h")
    problems, total_cost = _call_rates(session, since)

    # A null cost is not a free call. It meant the model was unpriced, which
    # is how the cost column stayed empty for 2333 calls.
    unpriced = session.scalar(
        select(func.count())
        .select_from(LlmCall)
        .where(LlmCall.created_at >= since, LlmCall.ok.is_(True), LlmCall.cost_usd.is_(None))
    )
    # Both sums are NULL over a window without a call, and the cached one is
    # NULL too when only providers that report no cache figure were called.
    cached, prompted = session.execute(
        select(
            func.sum(LlmCall.cached_prompt_tokens),
            func.sum(LlmCall.prompt_tokens),
        ).where(LlmCall.created_at >= since, LlmCall.ok.is_(True))
    ).one()
    if prompted:
        print(f"\n  prompt cache hits: {(cached or 0) / prompted:.0%} of {prompted} prompt tokens")
    print(f"\n  spend in window: USD {total_cost:.2f}", end="")
    print(f"   (projected USD {total_cost * 30.4:.0f}/month)" if total_cost else "")
    if unpriced:
        problems.append(f"{unpriced} successful calls have no cost recorded")
    return problems


def _backlog(session: Session) -> list[str]:
    """What the pipeline still owes, and the one part of it that is a fault."""
    print("\nbacklog")
    unextracted = (
        session.scalar(
            select(func.count())
            .select_from(Article)
            .join(StoryArticle, StoryArticle.article_id == Article.id)
            .where(Article.extraction.is_(None))
        )
        or 0
    )
    published = (
        session.scalar(
            select(func.count()).select_from(Story).where(Story.status == StoryStatus.PUBLISHED)
        )
        or 0
    )
    print(f"  story members unextracted : {unextracted}")
    print(f"  published stories         : {published}")

    # A live story must always point at a complete release. Working source
    # changes are a separate backlog: the previous release remains valid
    # while its successor is built.
    broken_release = (
        session.scalar(
            select(func.count())
            .select_from(Story)
            .where(
                Story.status == StoryStatus.PUBLISHED,
                Story.published_release_id.is_(None),
            )
        )
        or 0
    )
    awaiting_release = (
        session.scalar(
            select(func.count())
            .select_from(Story)
            .where(
                Story.status == StoryStatus.PUBLISHED,
                Story.published_release_id.is_not(None),
                Story.source_revision
                > select(StoryRelease.source_revision)
                .where(StoryRelease.id == Story.published_release_id)
                .scalar_subquery(),
            )
        )
        or 0
    )
    print(f"  published without a release : {broken_release}")
    print(f"  newer working revision      : {awaiting_release}")
    if broken_release:
        return [f"{broken_release} published stories have no atomic release"]
    return []


def _feeds(session: Session) -> list[str]:
    """Which sources are failing, and how hard."""
    print("\nfeeds")
    broken = session.execute(
        select(Feed.url, Feed.consecutive_failures, Feed.last_error)
        .where(Feed.active.is_(True), Feed.consecutive_failures > 0)
        .order_by(Feed.consecutive_failures.desc())
    ).all()
    if not broken:
        print("  all active feeds healthy")
    problems: list[str] = []
    for url, failures, error in broken:
        print(f"  {failures:>3} failures  {url}")
        if error:
            print(f"              {error[:100]}")
        if failures >= 3:
            problems.append(f"feed failing {failures}x: {url}")
    return problems


def check() -> Report:
    """Run every check, printing the human report as it goes.

    Each section prints its own part of the report and answers with the problems
    it found, so the order the reader sees is the order written here.
    """
    now = datetime.now(UTC)
    since = now - WINDOW
    problems: list[str] = []

    problems.extend(_scheduler(now))
    problems.extend(_disk())
    problems.extend(_backup(now))
    problems.extend(_api())

    with session_scope() as session:
        problems.extend(_staleness(session, now))
        problems.extend(_publication(session, now))
        problems.extend(_spend(session))
        problems.extend(_model_calls(session, since))
        problems.extend(_backlog(session))
        problems.extend(_feeds(session))

    with session_scope() as session:
        _triage(session, since)

    return Report(problems)


def main() -> int:
    report = check()
    print()
    if report.problems:
        print(f"PROBLEMS ({len(report.problems)}):")
        for problem in report.problems:
            print(f"  - {problem}")
    else:
        print("healthy")
    return report.exit_code


if __name__ == "__main__":
    # Kept because the Makefile, docker-compose and the deploy scripts invoke
    # this path; the parsing lives in one place (`unbubble_pipeline.cli`).
    from unbubble_pipeline.cli import main as cli

    raise SystemExit(cli(["health"]))
