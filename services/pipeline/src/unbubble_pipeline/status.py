"""``python -m unbubble_pipeline.status`` -- is ingestion actually working?

Written for the unattended-run acceptance check: one command that answers
"are all sources still delivering, and is anything silently broken".
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.db import session_scope
from unbubble_core.enums import Cadence, FulltextStatus
from unbubble_core.models import Article, ArticleContent, Feed, Outlet


def _corpus(session: Session) -> None:
    """How much we hold, and in what state."""
    total = session.scalar(select(func.count()).select_from(Article)) or 0
    stored = session.scalar(select(func.count()).select_from(ArticleContent)) or 0
    print(f"articles: {total}   full text stored: {stored}\n")

    print("status:")
    for status, count in session.execute(
        select(Article.fulltext_status, func.count()).group_by(Article.fulltext_status)
    ).all():
        print(f"  {status.value:12} {count:>6}")

    print("\nlanguage coverage:")
    for language, count in session.execute(
        select(Outlet.language, func.count(Article.id))
        .join(Article, Article.outlet_id == Outlet.id)
        .group_by(Outlet.language)
    ).all():
        print(f"  {language.value}  {count:>6}")


def _per_outlet(session: Session, now: datetime) -> list[str]:
    """Volume and freshness per masthead; answers with the outlets that went quiet."""
    print("\nper outlet (articles / newest):")
    rows = session.execute(
        select(Outlet.slug, Outlet.cadence, func.count(Article.id), func.max(Article.published_at))
        .join(Article, Article.outlet_id == Outlet.id)
        .group_by(Outlet.slug, Outlet.cadence)
        .order_by(Outlet.slug)
    ).all()
    stale = []
    for slug, cadence, count, newest in rows:
        age = f"{(now - newest).total_seconds() / 3600:.1f}h ago" if newest else "unknown"
        mark = " (weekly)" if cadence == Cadence.WEEKLY else ""
        print(f"  {slug:22} {count:>6}  {age}{mark}")
        # A weekly that has not published for two days is behaving
        # normally; flagging it would train everyone to ignore the warning.
        limit = timedelta(days=9) if cadence == Cadence.WEEKLY else timedelta(hours=12)
        if newest and (now - newest) > limit:
            stale.append(slug)
    return stale


def _feeds(session: Session) -> None:
    """Which feeds are erroring, or the reassurance that none are."""
    print("\nfeeds:")
    failing = []
    for feed in session.scalars(select(Feed).where(Feed.active.is_(True)).order_by(Feed.url)):
        if feed.consecutive_failures:
            failing.append(feed)
    if failing:
        for feed in failing:
            print(f"  FAILING x{feed.consecutive_failures}  {feed.url}")
            print(f"            {feed.last_error}")
    else:
        active = session.scalar(select(func.count()).select_from(Feed).where(Feed.active.is_(True)))
        print(f"  all {active} active feeds healthy")


def _depth(session: Session, now: datetime) -> None:
    """How much history a source actually gives us.

    A different question from whether it is fresh -- and the one that was
    invisible.

    The 2026-08-24 ingestion audit found Blick's entire French masthead missing
    (~73 articles a day, 100% of it) and Le Courrier holding ten articles from a
    single day against ~12.5 published daily. Neither tripped a single check
    above: the feeds returned 200 with zero failures, and the articles they did
    return were minutes old. A ten-item WordPress feed on a daily is perfectly
    *fresh* and perfectly *healthy* while losing half of every day.

    It was caught by a human noticing that three outlets held exactly 10
    articles. Depth is the number that makes that visible without the
    coincidence, so it is printed for every outlet rather than only warned
    about: a daily whose feed is a few hours deep loses everything during any
    outage longer than that, permanently, because a feed window moves away from
    a late arrival rather than towards it (docs/ARCHITECTURE.md 4.4).
    """
    print("\nsource depth (distinct days held / articles per day, last 14d):")
    window = now - timedelta(days=14)
    depth_rows = session.execute(
        select(
            Outlet.slug,
            Outlet.cadence,
            func.count(func.distinct(func.date(Article.published_at))),
            func.count(Article.id),
            func.min(Article.fetched_at),
        )
        .join(Article, Article.outlet_id == Outlet.id)
        .where(Article.published_at >= window)
        .group_by(Outlet.slug, Outlet.cadence)
        .order_by(Outlet.slug)
    ).all()
    shallow = []
    for slug, cadence, days_held, count, first_seen in depth_rows:
        per_day = count / 14
        print(f"  {slug:22} {days_held:>3}d  {per_day:>6.1f}/day")
        # An outlet we started tracking days ago cannot have deep history
        # yet, and flagging it would be flagging our own start date.
        tracked_days = (now - first_seen).days if first_seen else 0
        if cadence == Cadence.WEEKLY or tracked_days < 14:
            continue
        if days_held < 10:
            shallow.append(f"{slug} ({days_held}d of 14)")
    if shallow:
        print(
            "\nWARNING: dailies holding sparse history -- suspect a feed cap "
            f"or gaps: {', '.join(shallow)}"
        )


def main() -> int:
    now = datetime.now(UTC)
    with session_scope() as session:
        _corpus(session)
        stale = _per_outlet(session, now)
        _feeds(session)
        if stale:
            print(f"\nWARNING: no fresh articles in 12h from: {', '.join(stale)}")
        _depth(session, now)

        pending = session.scalar(
            select(func.count())
            .select_from(Article)
            .where(Article.fulltext_status == FulltextStatus.PENDING)
        )
        print(f"\nawaiting full text: {pending}")
    return 0


if __name__ == "__main__":
    # Kept because the Makefile, docker-compose and the deploy scripts invoke
    # this path; the parsing lives in one place (`unbubble_pipeline.cli`).
    from unbubble_pipeline.cli import main as cli

    raise SystemExit(cli(["status"]))
