"""End-to-end seeding against a real Postgres."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from perspekt_core.enums import Language, RatingDimension
from perspekt_core.models import Newsroom, Outlet, OutletRating
from perspekt_core.seed import load_seeds


def test_seeding_is_idempotent(session: Session) -> None:
    first = load_seeds(session)
    session.flush()
    before = session.scalar(select(func.count()).select_from(Outlet))
    second = load_seeds(session)
    session.flush()
    after = session.scalar(select(func.count()).select_from(Outlet))

    assert first == second
    assert before == after


def test_story_gate_can_be_satisfied(session: Session) -> None:
    """At least three distinct newsrooms must exist or nothing ever publishes."""
    load_seeds(session)
    session.flush()
    count = session.scalar(select(func.count()).select_from(Newsroom))
    assert count is not None and count >= 3


def test_srg_portals_are_three_newsrooms_under_one_owner(session: Session) -> None:
    """The gate counts newsrooms, and SRF/RTS/RSI genuinely are three."""
    load_seeds(session)
    session.flush()
    outlets = session.scalars(
        select(Outlet).where(Outlet.slug.in_(["srf-news", "rts-info", "rsi-news"]))
    ).all()
    assert len(outlets) == 3
    assert len({outlet.newsroom_id for outlet in outlets}) == 3
    assert len({outlet.newsroom.owner_id for outlet in outlets}) == 1


def test_italian_outlets_carry_no_foeg_rating(session: Session) -> None:
    load_seeds(session)
    session.flush()
    ratings = session.scalars(
        select(OutletRating)
        .join(Outlet)
        .where(
            Outlet.language == Language.IT,
            OutletRating.dimension == RatingDimension.LEFT_RIGHT,
            OutletRating.scale.startswith("foeg"),
        )
    ).all()
    assert not ratings


def test_unverified_feeds_are_seeded_inactive(session: Session) -> None:
    """An unattended run must never silently depend on a guessed feed URL."""
    load_seeds(session)
    session.flush()
    outlet = session.scalar(select(Outlet).where(Outlet.slug == "nzz"))
    assert outlet is not None
    assert all(not feed.active for feed in outlet.feeds)
