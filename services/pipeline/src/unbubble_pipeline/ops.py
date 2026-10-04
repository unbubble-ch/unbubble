"""``python -m unbubble_pipeline.ops`` -- the run queue, from the command line.

Three verbs, all of which were done by hand through the instance API on
2026-08-27 while un-jamming four days of stalled schedule. They exist as a
module so the next person does not have to rediscover them, and so `deploy.sh`
can cancel in-flight runs before it recreates the code server -- which is the
step that orphans them (docs/ARCHITECTURE.md 5, Deployment).

    ops queue                          what is queued or running
    ops cancel-in-flight [--reason R]  cancel every QUEUED/STARTING/STARTED run
    ops fail-zombies [--idle-minutes N] fail STARTED runs with no event for N min
    ops backfill --limit N [--max-usd X]  launch synthesis_backfill through the queue
    ops await-launch --since T [--probe]  exit 0 once a run created since T has started
    ops dedupe-articles [--outlet S] [--apply]  fold rows stored twice (dry run without --apply)
    ops link-follow-ups [--since T] [--apply]  link stories to the earlier story they follow

Must run where the Dagster instance is reachable: inside the webserver or
code-server container (`docker compose exec dagster-webserver uv run python -m
unbubble_pipeline.ops ...`), or on a host with DAGSTER_HOME pointed at the same
storage.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from dagster import DagsterInstance, DagsterRunStatus, RunsFilter

from unbubble_pipeline import launch_check
from unbubble_pipeline.run_queue import IN_FLIGHT

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


def queue(instance: DagsterInstance) -> int:
    runs = instance.get_runs(filters=RunsFilter(statuses=list(IN_FLIGHT)), limit=200)
    if not runs:
        print("queue empty")
        return 0
    for run in runs:
        print(f"{run.status.value:10} {run.job_name:18} {run.run_id}")
    return 0


def cancel_in_flight(instance: DagsterInstance, reason: str) -> int:
    """Cancel every queued or running run -- and actually stop the workers.

    `report_run_canceled` only writes the status. Under the DockerRunLauncher
    that left two run containers alive for an hour after their runs read
    CANCELED (2026-08-28): still calling the model, still holding database
    transactions. A run with a worker is terminated through the launcher, which
    stops the container; only a run that never got one (QUEUED) is merely
    marked. A launcher that cannot find the worker is reported, not ignored.
    """
    runs = instance.get_runs(filters=RunsFilter(statuses=list(IN_FLIGHT)), limit=200)
    for run in runs:
        if run.status in (DagsterRunStatus.QUEUED, DagsterRunStatus.NOT_STARTED):
            instance.report_run_canceled(run, reason)
            print(f"canceled (queued) {run.job_name} {run.run_id}")
            continue
        try:
            terminated = instance.run_launcher.terminate(run.run_id)
        except Exception as exc:  # noqa: BLE001  # printed and followed by a status write; the deploy log shows both
            terminated = False
            print(f"!! terminate raised for {run.run_id}: {type(exc).__name__}: {exc}")
        if terminated:
            print(f"terminated {run.job_name} {run.run_id}")
        else:
            # No worker to stop -- already gone, or the launcher lost track of
            # it. Record the cancel so the lane frees, and say so.
            instance.report_run_canceled(run, f"{reason} (worker not found; status only)")
            print(f"!! no worker found for {run.job_name} {run.run_id}; marked canceled")
    print(f"{len(runs)} run(s) canceled")
    return 0


def fail_zombies(instance: DagsterInstance, idle_minutes: int) -> int:
    """A STARTED run with no event for `idle_minutes` has lost its worker.

    The DefaultRunLauncher cannot tell us this itself -- it does not implement
    run-worker health checks -- so the event log is the only evidence: a live
    run emits something every few seconds, a dead one never again.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=idle_minutes)
    started = instance.get_runs(filters=RunsFilter(statuses=[DagsterRunStatus.STARTED]), limit=200)
    failed = 0
    for run in started:
        records = instance.get_records_for_run(run.run_id, limit=1, ascending=False).records
        last = (
            datetime.fromtimestamp(records[0].event_log_entry.timestamp, tz=UTC)
            if records
            else None
        )
        if last is None or last < cutoff:
            when = last.isoformat(timespec="minutes") if last else "never"
            instance.report_run_failed(
                run,
                f"no run event since {when}; worker presumed dead "
                f"(idle > {idle_minutes} min). Failed by unbubble_pipeline.ops.",
            )
            print(f"failed zombie {run.job_name} {run.run_id} (last event {when})")
            failed += 1
    print(f"{failed} zombie(s) failed")
    return 0


def merge_candidates(min_shared_ratio: float = 0.5) -> int:
    """List pairs of live stories that look like one event, for an operator to read.

    Shared working members as a share of the smaller story. Before tracking
    existed this was how duplicates formed, and 44 published pairs sat above
    one half on 2026-09-14; new ones cannot form now, so this list is the
    cleanup queue and afterwards a canary. Changes nothing: the merge itself is
    `merge`, one pair at a time, with a reason.
    """
    from collections import defaultdict

    from sqlalchemy import select

    from unbubble_core.db import session_scope
    from unbubble_core.enums import StoryStatus
    from unbubble_core.models import Story, StoryArticle

    live = (StoryStatus.PUBLISHED, StoryStatus.CANDIDATE, StoryStatus.HELD)
    with session_scope() as session:
        slugs = {
            story_id: (slug, created)
            for story_id, slug, created in session.execute(
                select(Story.id, Story.slug, Story.created_at).where(Story.status.in_(live))
            )
        }
        members: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        of_article: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for story_id, article_id in session.execute(
            select(StoryArticle.story_id, StoryArticle.article_id).where(
                StoryArticle.story_id.in_(list(slugs))
            )
        ):
            members[story_id].add(article_id)
            of_article[article_id].add(story_id)
    shared: dict[tuple[uuid.UUID, uuid.UUID], int] = defaultdict(int)
    for stories in of_article.values():
        ordered_ids = sorted(stories, key=lambda s: slugs[s][1])
        for i, a in enumerate(ordered_ids):
            for b in ordered_ids[i + 1 :]:
                shared[(a, b)] += 1
    rows = []
    for (older, newer), n in shared.items():
        ratio = n / min(len(members[older]), len(members[newer]))
        if ratio >= min_shared_ratio:
            rows.append((ratio, n, slugs[newer][0], slugs[older][0]))
    for ratio, n, newer_slug, older_slug in sorted(rows, reverse=True):
        print(f"  {ratio:4.0%}  {n:3d} shared   merge {newer_slug} {older_slug}")
    print(
        f"{len(rows)} pair(s) of live stories share at least {min_shared_ratio:.0%} of the smaller"
    )
    return 0


def merge(from_slug: str, into_slug: str, *, note: str) -> int:
    """Fold one live story into an older one; the old URL keeps working."""
    import getpass

    from unbubble_pipeline.review.actions import merge_story

    print(merge_story(from_slug, into_slug, reviewer=getpass.getuser(), note=note))
    return 0


def purge_outlet(slug: str, *, apply: bool) -> int:
    """Delete everything ingested from one outlet, for a source we drop.

    Removing an outlet from `seeds/outlets.yaml` stops the next poll and
    nothing else: the seed loader never deletes, because an outlet row is
    referenced by every article. So a source dropped to respect a publisher's
    wish would keep its text in `article_content` until retention caught up,
    and its rows for good. This is the other half of that removal.

    Refuses while a published story still cites the outlet. Retract or reprune
    those first -- silently pulling a source out from under a published story
    would leave the page claiming coverage it can no longer show.

    Dry run by default; `--apply` writes.
    """
    from sqlalchemy import delete, func, select

    from unbubble_core.db import session_scope
    from unbubble_core.enums import StoryStatus
    from unbubble_core.models import (
        Article,
        ArticleContent,
        ClusterMember,
        Feed,
        Outlet,
        Story,
        StoryArticle,
        StoryCommentary,
    )

    with session_scope() as session:
        outlet = session.scalar(select(Outlet).where(Outlet.slug == slug))
        if outlet is None:
            raise SystemExit(f"no outlet with slug {slug!r}")

        article_ids = list(
            session.scalars(select(Article.id).where(Article.outlet_id == outlet.id))
        )
        published = (
            session.scalar(
                select(func.count(func.distinct(Story.id)))
                .join(StoryArticle, StoryArticle.story_id == Story.id)
                .where(
                    StoryArticle.article_id.in_(article_ids),
                    Story.status == StoryStatus.PUBLISHED,
                )
            )
            or 0
        )

        counts = {
            "articles": len(article_ids),
            "full texts": session.scalar(
                select(func.count())
                .select_from(ArticleContent)
                .where(ArticleContent.article_id.in_(article_ids))
            )
            or 0,
            "story memberships": session.scalar(
                select(func.count())
                .select_from(StoryArticle)
                .where(StoryArticle.article_id.in_(article_ids))
            )
            or 0,
            "commentary links": session.scalar(
                select(func.count())
                .select_from(StoryCommentary)
                .where(StoryCommentary.article_id.in_(article_ids))
            )
            or 0,
            "feeds": session.scalar(
                select(func.count()).select_from(Feed).where(Feed.outlet_id == outlet.id)
            )
            or 0,
        }
        for label, n in counts.items():
            print(f"  {n:6d}  {label}")
        print(f"  {published:6d}  published stories citing it")

        if published:
            raise SystemExit(
                f"{slug} is cited by {published} published stor"
                f"{'y' if published == 1 else 'ies'}; retract those before purging"
            )
        if not apply:
            print(f"dry run: pass --apply to delete the above and the {slug} outlet row")
            return 0

        if article_ids:
            for model, column in (
                (ArticleContent, ArticleContent.article_id),
                (StoryArticle, StoryArticle.article_id),
                (StoryCommentary, StoryCommentary.article_id),
                (ClusterMember, ClusterMember.article_id),
            ):
                session.execute(delete(model).where(column.in_(article_ids)))
            session.execute(delete(Article).where(Article.id.in_(article_ids)))
        session.execute(delete(Feed).where(Feed.outlet_id == outlet.id))
        session.delete(outlet)
        session.flush()
        _drop_orphaned_publishers(session, apply=True)
    print(f"purged {slug}; drop its vectors with a Qdrant rebuild, they are derived")
    return 0


def _drop_orphaned_publishers(session: Session, *, apply: bool) -> list[str]:
    """Delete newsrooms left with no outlet, then owners left with no newsroom.

    A dropped outlet's newsroom and publisher are otherwise kept, because the
    seed loader never deletes. They still render: `/publisher/<slug>` served
    the Schaffhauser AZ's publishing house for weeks after the outlet was
    purged at the publisher's wish, which a reader would take as the outlet
    still being tracked.

    A row still in the seeds is never touched, whatever references it: the
    seeds are the authority on who we track, and an owner kept there only as
    a parent company is a deliberate row, not debris.
    """
    import yaml
    from sqlalchemy import select

    from unbubble_core.models import Newsroom, Outlet, Owner
    from unbubble_core.seed.loader import seeds_dir

    def seeded(name: str) -> set[str]:
        rows = yaml.safe_load((seeds_dir() / name).read_text(encoding="utf-8")) or []
        return {row["slug"] for row in rows}

    seeded_newsrooms, seeded_owners = seeded("newsrooms.yaml"), seeded("owners.yaml")
    orphaned_newsrooms = list(
        session.scalars(
            select(Newsroom).where(
                Newsroom.slug.not_in(seeded_newsrooms),
                ~select(Outlet.id).where(Outlet.newsroom_id == Newsroom.id).exists(),
            )
        )
    )
    # Counted against the newsrooms that survive, so a dry run reports the
    # owner that the newsroom's removal would leave behind.
    surviving = select(Newsroom.id).where(
        Newsroom.owner_id == Owner.id,
        Newsroom.id.not_in([n.id for n in orphaned_newsrooms]),
    )
    orphaned_owners = list(
        session.scalars(select(Owner).where(Owner.slug.not_in(seeded_owners), ~surviving.exists()))
    )
    dropped = [f"newsroom {n.slug}" for n in orphaned_newsrooms]
    dropped += [f"owner {o.slug}" for o in orphaned_owners]
    if apply:
        for newsroom in orphaned_newsrooms:
            session.delete(newsroom)
        session.flush()
        for owner in orphaned_owners:
            session.delete(owner)
    for label in dropped:
        print(f"  {'dropped' if apply else 'would drop'} {label}")
    return dropped


def purge_orphans(*, apply: bool) -> int:
    """Remove publishers an earlier `purge-outlet` left behind. Dry run by default."""
    from unbubble_core.db import session_scope

    with session_scope() as session:
        dropped = _drop_orphaned_publishers(session, apply=apply)
    if not dropped:
        print("no orphaned newsrooms or owners")
    elif not apply:
        print("dry run: pass --apply to delete the above")
    return 0


def dedupe_articles(*, apply: bool, outlet: str | None) -> int:
    """Fold article rows that are one article stored twice (`unbubble_pipeline.dedupe`).

    Dry run by default: the whole collapse runs and is rolled back, so the
    counts printed are exactly what `--apply` would write. The discarded
    copies' vectors are dropped from Qdrant after the database commits; if
    that step fails the database is already clean and retrieval skips the
    orphans, so it is reported rather than undone.
    """
    from unbubble_core.db import session_scope
    from unbubble_core.vectors import VectorStore
    from unbubble_pipeline.dedupe import collapse_duplicates

    with session_scope() as session:
        report = collapse_duplicates(session, outlet=outlet)
        for outlet, n in sorted(report.by_outlet.items(), key=lambda item: -item[1]):
            print(f"  {n:6d}  duplicate rows of {outlet}")
        print(f"  {report.groups:6d}  articles held more than once")
        print(f"  {report.rekeyed:6d}  single rows moved to their key")
        print(f"  {report.release_rows_dropped:6d}  release citations of a second copy dropped")
        print(f"  {report.release_rows_repointed:6d}  release citations moved to the kept copy")
        print(
            f"  {len(report.published_stories_deduplicated):6d}"
            "  published stories that listed an article twice"
        )
        for slug in sorted(report.stories_losing_a_member.values()):
            print(f"  story /{slug} loses a member that another story holds")
        for key in report.refused:
            print(f"  !! {key} is held by two outlets; left alone")
        if not apply:
            session.rollback()
            print("dry run: pass --apply to write the above")
            return 0
    try:
        VectorStore().delete(report.discarded)
    except Exception as exc:  # noqa: BLE001  # printed with the count; exit status 1 makes it visible
        print(f"!! {len(report.discarded)} vectors not dropped ({type(exc).__name__}: {exc})")
        print("   retrieval skips them; a Qdrant rebuild removes them")
        return 1
    print(f"dropped {len(report.discarded)} vectors of discarded copies")
    return 0


#: When check B began storing its verdicts on production: stage 2 went live
#: on 2026-10-01 at 06:25 UTC (docs/evaluations/2026-10-02-story-fragmentation.md).
#: No story founded earlier has verdicts to read.
FOLLOW_UPS_SINCE = datetime(2026, 10, 1, 6, 25, tzinfo=UTC)


def _utc(value: str) -> datetime:
    """An ISO 8601 time; one written without a zone is read as UTC, as the docs give times."""
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def link_follow_ups(*, since: datetime, apply: bool) -> int:
    """Record which stories founded since ``since`` follow an earlier one.

    The gate records the link as a story is founded; this is the same rule
    over stories founded before it did (docs/decisions/0028). It reads only
    stored verdicts, asks no model, and leaves a story that already has its
    link alone, so it can be run again. Dry run by default: the links are
    printed, earlier story first, for an operator to read before ``--apply``.
    """
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from unbubble_core.db import session_scope
    from unbubble_core.enums import StoryKind
    from unbubble_core.models import Story, StoryArticle, StoryFollowUp
    from unbubble_pipeline.clustering.follow_ups import (
        Founding,
        find_links,
        founding_reports,
        write_links,
    )
    from unbubble_pipeline.clustering.tracking import founding_ids

    with session_scope() as session:
        stories = session.scalars(
            select(Story)
            .options(selectinload(Story.story_articles).selectinload(StoryArticle.article))
            .where(Story.kind == StoryKind.EVENT, Story.created_at >= since)
            .order_by(Story.created_at)
        ).all()
        foundings = []
        for story in stories:
            founders = founding_ids(story)
            foundings.append(
                Founding(
                    story_id=story.id,
                    founded_at=story.created_at,
                    reports=founding_reports(
                        link.article for link in story.story_articles if link.article_id in founders
                    ),
                )
            )
        links = find_links(session, foundings)
        named = {
            row.id: row
            for row in session.execute(
                select(Story.id, Story.slug, Story.status, Story.created_at).where(
                    Story.id.in_({s for link in links for s in (link.earlier, link.later)})
                )
            )
        }
        existing = set(
            session.scalars(
                select(StoryFollowUp.later_story_id).where(
                    StoryFollowUp.later_story_id.in_([link.later for link in links])
                )
            )
        )
        for link in sorted(links, key=lambda link: named[link.later].created_at):
            earlier, later = named[link.earlier], named[link.later]
            mark = "  (already linked)" if link.later in existing else ""
            print(
                f"  {earlier.created_at:%m-%d %H:%M} {earlier.status.value:9} {earlier.slug}\n"
                f"    -> {later.created_at:%m-%d %H:%M} {later.status.value:9} {later.slug}"
                f"  [{link.founders_on_earlier}/{link.founders} founding reports]{mark}"
            )
        print(
            f"{len(stories)} event stories founded since {since:%Y-%m-%d %H:%M} UTC, "
            f"{len(links)} follow a story founded before them, "
            f"{len(existing)} of those already linked"
        )
        if not apply:
            session.rollback()
            print("dry run: pass --apply to write the links")
            return 0
        written = write_links(session, links)
        print(f"{written} link(s) written")
    return 0


def backfill(limit: int, max_usd: float | None) -> int:
    """Launch `synthesis_backfill` with per-run config, through the queue.

    Goes via the CLI rather than the instance API because launching needs the
    code location, which only the workspace knows; the queue then applies the
    same concurrency key as the hourly run.
    """
    cfg: dict[str, object] = {"limit": limit}
    if max_usd is not None:
        cfg["max_usd"] = max_usd
    run_config = json.dumps({"ops": {"synthesize": {"config": cfg}}})
    cmd = [
        "dagster",
        "job",
        "launch",
        "-j",
        "synthesis_backfill",
        "-w",
        "/opt/dagster/workspace.yaml",
        "--config-json",
        run_config,
    ]
    print(" ".join(cmd))
    return subprocess.call(cmd)  # noqa: S603  # fixed argv, no shell


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ops")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("queue")
    c = sub.add_parser("cancel-in-flight")
    c.add_argument("--reason", default="cancelled by unbubble_pipeline.ops before a deploy")
    z = sub.add_parser("fail-zombies")
    z.add_argument("--idle-minutes", type=int, default=30)
    b = sub.add_parser("backfill")
    b.add_argument("--limit", type=int, required=True)
    b.add_argument("--max-usd", type=float, default=None)
    o = sub.add_parser("purge-outlet")
    o.add_argument("slug")
    o.add_argument("--apply", action="store_true")
    po = sub.add_parser("purge-orphans", help="newsrooms and owners no outlet uses any more")
    po.add_argument("--apply", action="store_true")
    d = sub.add_parser("dedupe-articles", help="fold article rows stored twice under two URLs")
    d.add_argument("--apply", action="store_true")
    d.add_argument("--outlet", default=None, help="one outlet's rows only, by slug")
    mc = sub.add_parser("merges", help="live story pairs that look like one event")
    mc.add_argument("--min-shared", type=float, default=0.5)
    m = sub.add_parser("merge", help="fold FROM into the older INTO; FROM's URL redirects")
    m.add_argument("from_slug")
    m.add_argument("into_slug")
    m.add_argument("--note", required=True)
    lf = sub.add_parser(
        "link-follow-ups", help="record which stories follow an earlier one, from stored verdicts"
    )
    lf.add_argument(
        "--since",
        type=_utc,
        default=FOLLOW_UPS_SINCE,
        help="stories founded at or after this time (ISO 8601, default: stage 2 going live)",
    )
    lf.add_argument("--apply", action="store_true")
    al = sub.add_parser(
        "await-launch", help="wait for a run created since T to start; the deploy's last check"
    )
    al.add_argument("--since", type=_utc, required=True, help="ISO 8601, e.g. the activation time")
    al.add_argument(
        "--probe", action="store_true", help=f"submit one {launch_check.PROBE_JOB} run first"
    )
    al.add_argument("--timeout", type=int, default=launch_check.DEFAULT_TIMEOUT_SECONDS)
    al.add_argument("--interval", type=int, default=launch_check.DEFAULT_INTERVAL_SECONDS)
    args = parser.parse_args(argv)
    if args.cmd == "link-follow-ups":
        return link_follow_ups(since=args.since, apply=args.apply)
    if args.cmd == "merges":
        return merge_candidates(args.min_shared)
    if args.cmd == "merge":
        return merge(args.from_slug, args.into_slug, note=args.note)
    if args.cmd == "backfill":
        return backfill(args.limit, args.max_usd)
    if args.cmd == "purge-outlet":
        return purge_outlet(args.slug, apply=args.apply)
    if args.cmd == "purge-orphans":
        return purge_orphans(apply=args.apply)
    if args.cmd == "dedupe-articles":
        return dedupe_articles(apply=args.apply, outlet=args.outlet)

    instance = DagsterInstance.get()
    if args.cmd == "queue":
        return queue(instance)
    if args.cmd == "cancel-in-flight":
        return cancel_in_flight(instance, args.reason)
    if args.cmd == "await-launch":
        return launch_check.await_launch(
            instance,
            since=args.since,
            probe=args.probe,
            timeout_seconds=args.timeout,
            interval_seconds=args.interval,
        )
    return fail_zombies(instance, args.idle_minutes)


if __name__ == "__main__":
    # Kept because the Makefile, docker-compose and the deploy scripts invoke
    # this path; the parsing lives in one place (`unbubble_pipeline.cli`).
    import sys

    from unbubble_pipeline.cli import main as cli

    raise SystemExit(cli(["ops", *sys.argv[1:]]))
