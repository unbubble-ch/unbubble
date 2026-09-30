"""Replay stage 2 of decision 0023 on a local copy, and roll everything back.

Two questions, one subcommand each:

    uv run python -m unbubble_pipeline.experiments.article_kind_stage2 founding --days 14
    uv run python -m unbubble_pipeline.experiments.article_kind_stage2 placement --days 14 --out DIR

`founding` asks, of every published event story created in the span, whether
it would still be founded when only reports found and a perspective counts
only where check B places it on the reports' occurrence. Check A is not
replayed; the founding check B is, with the production prompt.

`placement` runs the real `link_commentary` and `discover_debates` assets
against the local database inside one transaction that is rolled back at the
end, with two changes from production: every published event story of the
span is linked as if its candidate window were still open, so the fortnight
is measured rather than the last few days, and the request cap per run is
lifted. It writes the links and debates it formed as CSV files for reading.

Everything the assets write is rolled back, including the model's verdicts.
The one exception is the reranker's score cache (`pair_score`,
`directed_score`), which is derived data, is copied back after the rollback
so a second run costs nothing, as `replay_tracking` does. It refuses any
database not on this machine.

A placement replay holds its transaction for as long as the reranker takes,
about an hour at the hosted endpoint's pace, and with it row locks on every
story it relinks. Run it against a scratch copy of the local database
(``createdb`` plus ``pg_restore`` of a dump, then ``make migrate`` with
``UNBUBBLE_DATABASE_URL`` pointing at it) when anyone else uses the local one.
"""

from __future__ import annotations

import argparse
import csv
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, inspect, select
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.orm import Session, selectinload, sessionmaker

from unbubble_core import db as core_db
from unbubble_core.config import get_settings
from unbubble_core.enums import ArticleKind, StoryKind, StoryStatus
from unbubble_core.models import (
    Article,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
)
from unbubble_core.ratings import bucket_of, title_head
from unbubble_core.sources import tracked_newsrooms
from unbubble_pipeline.clustering import rerank_edges
from unbubble_pipeline.clustering.confirm import check_founding
from unbubble_pipeline.clustering.gate import by_kind, decide, founding_members
from unbubble_pipeline.clustering.tracking import founding_ids
from unbubble_pipeline.experiments.article_kind import LOCAL_HOSTS, MeteredClient

NEW_TABLES = ("founding_check", "debate_check")


def _refuse_remote() -> None:
    host = make_url(str(get_settings().database_url)).host
    if host not in LOCAL_HOSTS:
        raise SystemExit(f"refusing to replay against a database on {host!r}: local copies only")


class CacheCopy:
    """Reranker scores written during the replay, to be kept after the rollback."""

    def __init__(self) -> None:
        self.writes: list[tuple[Callable[..., None], dict[Any, float], str]] = []
        original = rerank_edges._Checkpoint.add

        def add(checkpoint: Any, scores: dict[Any, float], *, force: bool = False) -> None:
            before = dict(checkpoint.buffered) | dict(scores)
            original(checkpoint, scores, force=force)
            if not checkpoint.buffered and before:
                self.writes.append((checkpoint.write, before, checkpoint.model))

        setattr(rerank_edges._Checkpoint, "add", add)  # noqa: B010  # a replay's patch, undone by process exit

    def keep(self) -> int:
        kept = 0
        session = sessionmaker(bind=core_db.get_engine())()
        try:
            for write, scores, model in self.writes:
                write(session, scores, model)
                kept += len(scores)
            session.commit()
        finally:
            session.close()
        return kept


@contextmanager
def rolled_back() -> Iterator[Connection]:
    """Every session opened inside runs in one transaction that is never committed."""
    _refuse_remote()
    connection = core_db.get_engine().connect()
    missing = [name for name in NEW_TABLES if not inspect(connection).has_table(name)]
    if missing:
        # Created by the migration, not here: a CREATE TABLE referencing
        # `article` inside the replay's transaction locks that table against
        # every insert for as long as the replay runs.
        raise SystemExit(f"tables {missing} are missing; run `make migrate` on this database")
    connection.rollback()
    outer = connection.begin()
    previous = core_db._session_factory
    core_db._session_factory = sessionmaker(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    try:
        yield connection
    finally:
        core_db._session_factory = previous
        outer.rollback()
        connection.close()


def _gate_inputs(session: Session) -> tuple[dict[str, int], dict[str, int], dict[Any, int]]:
    settings = get_settings()
    on_side: dict[str, int] = defaultdict(int)
    for outlet in session.scalars(select(Outlet).options(selectinload(Outlet.ratings))):
        bucket = bucket_of(outlet, settings)
        if bucket in ("left", "right"):
            on_side[bucket] += 1
    recurring: dict[Any, int] = defaultdict(int)
    for outlet_id, title in session.execute(select(Article.outlet_id, Article.title)):
        recurring[(outlet_id, title_head(title))] += 1
    return on_side, tracked_newsrooms(session), recurring


def founding(days: int, out: Path | None) -> None:
    settings = get_settings()
    client = MeteredClient(settings)
    tally: Counter[str] = Counter()
    rows: list[list[Any]] = []
    with rolled_back():
        session = core_db.get_session_factory()()
        on_side, regions, recurring = _gate_inputs(session)
        end = session.scalar(select(func.max(Article.fetched_at))) or datetime.now(UTC)
        stories = session.scalars(
            select(Story)
            .options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
            )
            .where(
                Story.status == StoryStatus.PUBLISHED,
                Story.kind == StoryKind.EVENT,
                Story.created_at >= end - timedelta(days=days),
            )
        ).all()

        def gate(articles: list[Article]) -> bool:
            return decide(
                articles,
                tracked_on_side=on_side,
                tracked_in_region=regions,
                recurring_heads=recurring,
                settings=settings,
            ).promote

        for story in stories:
            founders_ids = founding_ids(story)
            founders = [
                link.article for link in story.story_articles if link.article_id in founders_ids
            ]
            primaries = [a for a in founders if a.is_syndication_primary] or founders
            kinds = by_kind(primaries)
            if kinds.unclassified:
                tally["founder_without_kind"] += 1
                continue
            founded_at = min(
                link.added_at for link in story.story_articles if link.added_at is not None
            )
            later_reports = [
                link.article
                for link in story.story_articles
                if link.article_id not in founders_ids
                and link.article.is_syndication_primary
                and link.article.kind == ArticleKind.REPORT
                and link.added_at is not None
                and link.added_at <= founded_at + timedelta(hours=48)
            ]
            outcome: str
            relations: dict[uuid.UUID, str] | None = {}
            if not kinds.reports:
                outcome = "no_report"
            elif not kinds.perspectives and gate(list(kinds.reports)):
                outcome = "pass_reports"
            else:
                relations = check_founding(
                    session,
                    client,
                    settings,
                    reports=kinds.reports,
                    perspectives=kinds.perspectives,
                )
                if relations is None:
                    outcome = "check_failed"
                else:
                    members = founding_members(kinds.reports, kinds.perspectives, relations)
                    if gate(members):
                        outcome = (
                            "pass_reports"
                            if gate(list(kinds.reports))
                            else "pass_with_perspectives"
                        )
                    elif gate([*members, *later_reports]):
                        outcome = "pass_after_48h_reports"
                    else:
                        outcome = "fail"
            if outcome == "no_report" and later_reports:
                # Founded later, perhaps, once reports arrived; the
                # perspectives are not asked about, so this is an upper bound.
                outcome = (
                    "no_report_founder_pass_after_48h"
                    if gate(later_reports)
                    else "no_report_founder_fail_after_48h"
                )
            tally[outcome] += 1
            rows.append(
                [
                    story.slug,
                    outcome,
                    len(kinds.reports),
                    len(kinds.perspectives),
                    len(kinds.discards),
                    " | ".join(
                        f"{a.outlet.slug}:{a.kind.value if a.kind else '-'}:"
                        f"{(relations or {}).get(a.id, '')}:{a.title[:70]}"
                        for a in primaries
                    ),
                ]
            )
        session.close()
    print(f"published event stories created in the {days} days before {end:%Y-%m-%d %H:%M}")
    print(dict(tally), "total", sum(tally.values()))
    print(client.summary())
    if out is not None:
        with out.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["slug", "outcome", "reports", "perspectives", "discards", "founders"])
            writer.writerows(rows)


def placement(days: int, out_dir: Path) -> None:
    # Imported here: the asset module pulls in Dagster, which `founding` does not need.
    from dagster import build_asset_context

    from unbubble_pipeline.assets import clustering as assets
    from unbubble_pipeline.resources import (
        LlmResource,
        PostgresResource,
        RerankerResource,
        VectorStoreResource,
    )

    settings = get_settings()
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = CacheCopy()
    metered = MeteredClient(settings)
    setattr(LlmResource, "client", lambda self: metered)  # noqa: B010  # a replay's patch
    with rolled_back():
        session = core_db.get_session_factory()()
        end = session.scalar(select(func.max(Article.fetched_at))) or datetime.now(UTC)
        since = end - timedelta(days=days)
        in_span = set(
            session.scalars(
                select(Story.id).where(
                    Story.status == StoryStatus.PUBLISHED,
                    Story.kind == StoryKind.EVENT,
                    Story.last_activity_at >= since,
                )
            )
        )
        before = _links(session, in_span)
        debates_before = _debates(session, since)
        session.close()

        # Every story of the span as if its window were open, and no cap on
        # the requests one run may spend.
        original_stories = getattr(assets, "published_stories")  # noqa: B009
        setattr(assets, "accepts_new_candidates", lambda story, window_days, now: True)  # noqa: B010
        setattr(  # noqa: B010
            assets,
            "published_stories",
            lambda s: [story for story in original_stories(s) if story.id in in_span],
        )
        context = build_asset_context()
        linked: Any = assets.link_commentary(
            context,
            db=PostgresResource(),
            vector_store=VectorStoreResource(),
            reranker=RerankerResource(),
        )
        print("link_commentary:", dict(linked.metadata))
        debates: Any = assets.discover_debates(
            build_asset_context(),
            db=PostgresResource(),
            llm=LlmResource(),
            vector_store=VectorStoreResource(),
        )
        print("discover_debates:", dict(debates.metadata))

        session = core_db.get_session_factory()()
        after = _links(session, in_span)
        debates_after = _debates(session, since)
        _report(before, after, debates_before, debates_after, out_dir)
        session.close()
    print(metered.summary())
    print(f"kept {cache.keep()} reranker scores in the cache")


def _links(session: Session, stories: set[uuid.UUID]) -> list[dict[str, Any]]:
    rows = session.execute(
        select(StoryCommentary, Story.slug, Article, Outlet.slug)
        .join(Story, Story.id == StoryCommentary.story_id)
        .join(Article, Article.id == StoryCommentary.article_id)
        .join(Outlet, Outlet.id == Article.outlet_id)
        .where(StoryCommentary.story_id.in_(stories))
    ).all()
    return [
        {
            "story": slug,
            "article_id": str(article.id),
            "outlet": outlet,
            "kind": article.kind.value if article.kind else "",
            "is_opinion": article.is_opinion,
            "shown": article.kind == ArticleKind.PERSPECTIVE,
            "shown_today": article.is_opinion is True,
            "topic": round(link.topic_similarity or 0.0, 3),
            "event": round(link.event_score or 0.0, 3),
            "published": f"{article.published_at:%Y-%m-%d}" if article.published_at else "",
            "title": article.title,
        }
        for link, slug, article, outlet in rows
    ]


def _debates(session: Session, since: datetime) -> list[dict[str, Any]]:
    stories = session.scalars(
        select(Story)
        .options(
            selectinload(Story.story_articles)
            .selectinload(StoryArticle.article)
            .selectinload(Article.outlet)
        )
        .where(Story.kind == StoryKind.DEBATE, Story.last_activity_at >= since)
    ).all()
    return [
        {
            "story": story.slug,
            "status": story.status.value,
            "members": " | ".join(
                f"{link.article.outlet.slug}: {link.article.title[:90]}"
                for link in story.story_articles
                if link.article.is_syndication_primary
            ),
            "newsrooms": story.newsroom_count,
        }
        for story in stories
    ]


def _report(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    debates_before: list[dict[str, Any]],
    debates_after: list[dict[str, Any]],
    out_dir: Path,
) -> None:
    def summary(links: list[dict[str, Any]], shown: str) -> dict[str, Any]:
        visible = [r for r in links if r[shown]]
        per_outlet = Counter(r["outlet"] for r in {r["article_id"]: r for r in visible}.values())
        return {
            "links": len(visible),
            "stories_with_commentary": len({r["story"] for r in visible}),
            "articles_placed": len({r["article_id"] for r in visible}),
            "republik/woz/ps/le-courrier articles": [
                per_outlet.get(o, 0) for o in ("republik", "woz", "ps-zeitung", "le-courrier")
            ],
        }

    print("today, links a reader sees (is_opinion):", summary(before, "shown_today"))
    print("stage 2, links a reader sees (perspective):", summary(after, "shown"))
    old = {(r["story"], r["article_id"]) for r in before if r["shown_today"]}
    new_links = [r for r in after if r["shown"] and (r["story"], r["article_id"]) not in old]
    print(f"new links: {len(new_links)}")
    per_article = Counter(r["article_id"] for r in after if r["shown"])
    print("stories per placed article:", dict(sorted(Counter(per_article.values()).items())))
    known = {d["story"] for d in debates_before}
    fresh = [d for d in debates_after if d["story"] not in known]
    print(f"debates in the span: {len(debates_before)} before, {len(fresh)} new")
    for name, data in (
        ("links_after.csv", after),
        ("links_new.csv", new_links),
        ("debates_new.csv", fresh),
        ("debates_before.csv", debates_before),
    ):
        if not data:
            continue
        with (out_dir / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    found = sub.add_parser("founding")
    found.add_argument("--days", type=int, default=14)
    found.add_argument("--out", type=Path)
    place = sub.add_parser("placement")
    place.add_argument("--days", type=int, default=14)
    place.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "founding":
        founding(args.days, args.out)
    else:
        placement(args.days, args.out)


if __name__ == "__main__":
    main()
