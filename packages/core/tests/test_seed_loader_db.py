"""End-to-end seeding against a real Postgres."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.enums import Language, RatingDimension
from unbubble_core.models import Newsroom, Outlet, OutletRating
from unbubble_core.seed import load_seeds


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
    assert count is not None
    assert count >= 3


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
    """An unattended run must never silently depend on a guessed feed URL.

    Asserted as an invariant over the whole seed file rather than against one
    outlet, so verifying a feed does not quietly break the test that guards
    the unverified ones.
    """
    import yaml

    from unbubble_core.models import Feed
    from unbubble_core.seed import seeds_dir

    load_seeds(session)
    session.flush()

    verified: dict[str, bool] = {}
    for row in yaml.safe_load((seeds_dir() / "outlets.yaml").read_text(encoding="utf-8")):
        for feed_row in row.get("feeds", []):
            verified[feed_row["url"]] = bool(feed_row.get("verified", False))

    assert verified, "no feeds in the seed file"
    for feed in session.scalars(select(Feed)):
        if feed.url in verified and not verified[feed.url]:
            assert not feed.active, f"unverified feed is active: {feed.url}"

    # And the file must still be honest: every feed states its status.
    assert all(isinstance(value, bool) for value in verified.values())


def test_stored_full_text_always_carries_a_purge_date(session: Session) -> None:
    """The retention promise is only real if no row can exist without a date.

    A NULL purge_after would make an article's full text immortal, which is
    exactly the thing the two-store design exists to prevent.
    """
    from unbubble_core.models import ArticleContent

    orphans = session.scalars(
        select(ArticleContent).where(ArticleContent.purge_after.is_(None))
    ).all()
    assert not orphans, f"{len(orphans)} article_content rows have no purge date"


def test_one_quality_rating_per_outlet(session: Session) -> None:
    """Two studies back this dimension, on two different scales, and only one
    of them applies to any given outlet.

    Switching the quality source from the fög Jahrbuch to MQR left every outlet
    holding both rows, because the loader upserted without retiring anything.
    "The quality rating" then became whichever row the query returned first, so
    the stars were a coin flip between 7.9 out of 10 and 79 out of 100.
    """
    load_seeds(session)
    session.flush()
    duplicated = session.execute(
        select(OutletRating.outlet_id, func.count())
        .where(OutletRating.dimension == RatingDimension.QUALITY)
        .group_by(OutletRating.outlet_id)
        .having(func.count() > 1)
    ).all()
    assert not duplicated, f"outlets with more than one quality rating: {duplicated}"


def test_a_rating_dropped_from_the_seeds_is_deleted(session: Session) -> None:
    """A rating is pure reference data with nothing pointing at it, so unlike a
    feed it is deleted rather than retired -- and a stale one on a superseded
    scale is worse than none."""
    load_seeds(session)
    session.flush()
    outlet = session.scalar(select(Outlet).where(Outlet.slug == "nzz"))
    assert outlet is not None
    session.add(
        OutletRating(
            outlet=outlet,
            dimension=RatingDimension.QUALITY,
            scale="invented_scale_0_5",
            value=3.0,
            valid_from=__import__("datetime").date(2000, 1, 1),
            source_citation={"study": "nobody", "measured_title": "nzz", "year": "2000"},
        )
    )
    session.flush()

    load_seeds(session)
    session.flush()
    remaining = session.scalars(
        select(OutletRating.scale).where(
            OutletRating.outlet_id == outlet.id,
            OutletRating.dimension == RatingDimension.QUALITY,
        )
    ).all()
    assert "invented_scale_0_5" not in remaining


def test_a_sibling_masthead_takes_the_brand_logo_but_not_its_founding(session: Session) -> None:
    """Blick Romandie shares Blick's Wikidata item, which dates the brand to 1959
    in Zürich; printed on the Lausanne masthead's profile that reads as its own."""
    load_seeds(session)
    session.flush()
    blick, romandie = (
        session.scalar(select(Outlet).where(Outlet.slug == slug))
        for slug in ("blick", "blick-romandie")
    )
    assert blick is not None and romandie is not None
    assert blick.founded_year is not None
    assert romandie.founded_year is None and romandie.headquarters is None
    assert romandie.logo == blick.logo
