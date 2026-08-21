"""``python -m unbubble_pipeline.status`` -- is ingestion actually working?

Written for the unattended-run acceptance check: one command that answers
"are all sources still delivering, and is anything silently broken".
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from unbubble_core.db import session_scope
from unbubble_core.enums import Cadence, FulltextStatus
from unbubble_core.models import Article, ArticleContent, Feed, Outlet


def main() -> int:
    now = datetime.now(UTC)
    with session_scope() as session:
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

        print("\nper outlet (articles / newest):")
        rows = session.execute(
            select(
                Outlet.slug, Outlet.cadence, func.count(Article.id), func.max(Article.published_at)
            )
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
            active = session.scalar(
                select(func.count()).select_from(Feed).where(Feed.active.is_(True))
            )
            print(f"  all {active} active feeds healthy")

        if stale:
            print(f"\nWARNING: no fresh articles in 12h from: {', '.join(stale)}")

        pending = session.scalar(
            select(func.count())
            .select_from(Article)
            .where(Article.fulltext_status == FulltextStatus.PENDING)
        )
        print(f"\nawaiting full text: {pending}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
