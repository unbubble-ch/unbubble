"""``python -m unbubble_pipeline.health`` -- is the model pipeline working?

The gap this fills is specific. Between 2026-08-21 and 22 every model call
failed on an absent credential for over a day, and nothing showed it: the assets
reported success, the site kept serving the syntheses it already had, and
"stories stopped updating" is indistinguishable from a quiet news day. The
credential bug is fixed and an asset that achieves nothing now fails loudly, but
until error tracking is wired up (CLAUDE.md open item 6) there is still no
standing answer to "is inference healthy right now".

So: one command, no infrastructure, reading the ledger we already write. It
prints what a monitoring backend would have alerted on, and it exits non-zero
when something is wrong so a cron job or a human can act on it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import Float, cast, func, select
from sqlalchemy.orm import Session

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus
from unbubble_core.models import Article, Feed, LlmCall, Story, StoryArticle, Synthesis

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


def main() -> int:
    now = datetime.now(UTC)
    since = now - WINDOW
    problems: list[str] = []

    with session_scope() as session:
        problems.extend(_staleness(session, now))

        print(f"\nmodel calls, last {int(WINDOW.total_seconds() // 3600)}h")
        rows = session.execute(
            select(
                LlmCall.purpose,
                func.count(),
                func.count().filter(LlmCall.ok.is_(True)),
                func.sum(cast(LlmCall.cost_chf, Float)),
                func.avg(LlmCall.latency_ms).filter(LlmCall.ok.is_(True)),
            )
            .where(LlmCall.created_at >= since)
            .group_by(LlmCall.purpose)
            .order_by(LlmCall.purpose)
        ).all()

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
                f"{rate * 100:5.1f}%  CHF {cost:6.3f}  "
                f"{int(latency or 0):>6}ms{flag}"
            )
            # Zero successes with attempts is the outage shape; a low rate is a
            # prompt or provider drifting. Both want a human, at different
            # urgencies, so both are reported and only the first is fatal.
            if calls and not ok:
                problems.append(f"{purpose}: {calls} calls, none succeeded")
            elif rate < 0.5:
                problems.append(f"{purpose}: only {rate * 100:.0f}% of calls succeeded")

        # A null cost is not a free call. It meant the model was unpriced, which
        # is how the cost column stayed empty for 2333 calls.
        unpriced = session.scalar(
            select(func.count())
            .select_from(LlmCall)
            .where(LlmCall.created_at >= since, LlmCall.ok.is_(True), LlmCall.cost_chf.is_(None))
        )
        print(f"\n  spend in window: CHF {total_cost:.2f}", end="")
        print(f"   (projected CHF {total_cost * 30.4:.0f}/month)" if total_cost else "")
        if unpriced:
            problems.append(f"{unpriced} successful calls have no cost recorded")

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

        # The point of the pipeline is a synthesis per published story per
        # language. Anything short of that is the number to watch.
        missing = (
            session.scalar(
                select(func.count())
                .select_from(Story)
                .where(
                    Story.status == StoryStatus.PUBLISHED,
                    ~Story.id.in_(select(Synthesis.story_id)),
                )
            )
            or 0
        )
        print(f"  published, no synthesis   : {missing}")
        if missing:
            problems.append(f"{missing} published stories have no synthesis at all")

        print("\nfeeds")
        broken = session.execute(
            select(Feed.url, Feed.consecutive_failures, Feed.last_error)
            .where(Feed.active.is_(True), Feed.consecutive_failures > 0)
            .order_by(Feed.consecutive_failures.desc())
        ).all()
        if not broken:
            print("  all active feeds healthy")
        for url, failures, error in broken:
            print(f"  {failures:>3} failures  {url}")
            if error:
                print(f"              {error[:100]}")
            if failures >= 3:
                problems.append(f"feed failing {failures}x: {url}")

    print()
    if problems:
        print(f"PROBLEMS ({len(problems)}):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("healthy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
