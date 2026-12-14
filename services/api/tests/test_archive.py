"""The archive and the sitemap file every published story under its Swiss day.

Through HTTP rather than by calling the route functions, because half of what
is promised here is the contract itself: which addresses answer 404 and which
422, and that `month` means nothing without `year`.

Every story is dated in 2091, a year nothing else in a shared test database
reaches, so the filters below see only what each test wrote. Its two clock
changes fall on 25 March and 28 October.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_corpus import _publish

from unbubble_api.archive import day_bounds, day_of
from unbubble_api.deps import get_db
from unbubble_api.main import app
from unbubble_core.enums import StoryStatus
from unbubble_core.models import Story
from unbubble_core.seed import load_seeds


@pytest.fixture
def client(session: Session) -> Iterator[TestClient]:
    """The API reading the test's own transaction, without its startup checks."""
    load_seeds(session)
    session.flush()
    app.dependency_overrides[get_db] = lambda: session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _story(session: Session, at: datetime, *, last_activity: datetime | None = None) -> Story:
    story = _publish(session)
    story.first_published_at = at
    story.last_activity_at = last_activity
    session.flush()
    return story


def _utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)  # type: ignore[misc]


def _days(client: TestClient, **params: int) -> dict[str, int]:
    response = client.get("/v1/archive/days", params=params)
    assert response.status_code == 200
    return {row["date"]: row["story_count"] for row in response.json()}


def _slugs_on(client: TestClient, day: str) -> list[str]:
    response = client.get(f"/v1/archive/days/{day}")
    assert response.status_code == 200, response.text
    return [card["slug"] for card in response.json()["items"]]


def test_half_past_eleven_utc_is_already_tomorrow_in_switzerland(
    client: TestClient, session: Session
) -> None:
    """00:30 in Zurich on 10 January, which is what every reader saw."""
    story = _story(session, _utc(2091, 1, 9, 23, 30))

    assert _days(client, year=2091, month=1) == {"2091-01-10": 1}
    assert _slugs_on(client, "2091-01-10") == [story.slug]
    assert client.get("/v1/archive/days/2091-01-09").status_code == 404


def test_a_story_names_the_day_the_archive_files_it_under(
    client: TestClient, session: Session
) -> None:
    """The story page links to its day without working the day out itself."""
    story = _story(session, _utc(2091, 1, 9, 23, 30))
    undated = _story(session, _utc(2091, 1, 9, 12))
    undated.first_published_at = None
    session.flush()

    detail = client.get(f"/v1/stories/{story.slug}").json()

    assert detail["archive_date"] == "2091-01-10"
    assert story.slug in _slugs_on(client, detail["archive_date"])
    assert client.get(f"/v1/stories/{undated.slug}").json()["archive_date"] is None


@pytest.mark.parametrize(
    ("at", "day"),
    [
        # The night the clocks go forward: midnight is 22:00 UTC, an hour
        # earlier than the night before, so a fixed winter offset files this
        # under the 25th.
        (_utc(2091, 3, 25, 22, 30), "2091-03-26"),
        # The night they go back: midnight is 23:00 UTC again, so a fixed
        # summer offset files this under the 29th.
        (_utc(2091, 10, 28, 22, 30), "2091-10-28"),
        # High summer, two hours ahead.
        (_utc(2091, 7, 9, 22, 30), "2091-07-10"),
        (_utc(2091, 7, 9, 21, 30), "2091-07-09"),
    ],
)
def test_the_day_follows_swiss_summer_time(
    client: TestClient, session: Session, at: datetime, day: str
) -> None:
    story = _story(session, at)

    assert day_of(at).isoformat() == day
    assert list(_days(client, year=2091)) == [day]
    assert _slugs_on(client, day) == [story.slug]


def test_the_days_the_clocks_change_are_23_and_25_hours_long() -> None:
    spring = day_bounds(date(2091, 3, 25), date(2091, 3, 26))
    autumn = day_bounds(date(2091, 10, 28), date(2091, 10, 29))

    # Measured as instants: Python subtracts two times in one zone on the wall
    # clock, which would call both days 24 hours long.
    assert spring[1].astimezone(UTC) - spring[0].astimezone(UTC) == timedelta(hours=23)
    assert autumn[1].astimezone(UTC) - autumn[0].astimezone(UTC) == timedelta(hours=25)


def test_a_withdrawn_or_unreleased_story_is_in_no_list(
    client: TestClient, session: Session
) -> None:
    at = _utc(2091, 2, 3, 9)
    shown = _story(session, at)
    withdrawn = _story(session, at + timedelta(hours=1))
    withdrawn.status = StoryStatus.RETRACTED
    # Published by status but with no release behind it: what rule 7 rules out.
    session.add(
        Story(slug="archive-no-release", status=StoryStatus.PUBLISHED, first_published_at=at)
    )
    session.flush()

    assert _days(client, year=2091, month=2) == {"2091-02-03": 1}
    assert _slugs_on(client, "2091-02-03") == [shown.slug]
    sitemap = client.get("/v1/sitemap/stories", params={"year": 2091, "month": 2}).json()
    assert [row["slug"] for row in sitemap] == [shown.slug]


def test_a_day_reads_in_the_order_it_happened_and_links_past_empty_days(
    client: TestClient, session: Session
) -> None:
    first = _story(session, _utc(2091, 4, 10, 6))
    later = _story(session, _utc(2091, 4, 15, 18))
    earlier = _story(session, _utc(2091, 4, 15, 5))
    last = _story(session, _utc(2091, 4, 20, 12))

    page = client.get("/v1/archive/days/2091-04-15", params={"lang": "fr"}).json()

    assert [card["slug"] for card in page["items"]] == [earlier.slug, later.slug]
    assert page["items"][0]["title"] == "Headline fr"
    assert (page["date"], page["previous_date"], page["next_date"]) == (
        "2091-04-15",
        "2091-04-10",
        "2091-04-20",
    )
    assert _slugs_on(client, "2091-04-10") == [first.slug]
    assert _slugs_on(client, "2091-04-20") == [last.slug]
    assert client.get("/v1/archive/days/2091-04-12").status_code == 404


@pytest.mark.parametrize("day", ["2091-02-30", "2091-1-5", "2091-01-10T00:00", "20910110", "x"])
def test_an_address_that_is_not_a_day_is_refused(client: TestClient, day: str) -> None:
    assert client.get(f"/v1/archive/days/{day}").status_code == 422


def test_the_list_narrows_to_a_year_or_a_month_and_reads_newest_first(
    client: TestClient, session: Session
) -> None:
    _story(session, _utc(2091, 5, 2, 8))
    _story(session, _utc(2091, 5, 2, 9))
    _story(session, _utc(2091, 6, 1, 8))

    assert _days(client, year=2091, month=5) == {"2091-05-02": 2}
    assert list(_days(client, year=2091)) == ["2091-06-01", "2091-05-02"]
    assert _days(client, year=2091, month=7) == {}
    assert client.get("/v1/archive/days", params={"month": 5}).status_code == 422
    assert client.get("/v1/archive/days", params={"year": 2091, "month": 13}).status_code == 422


def test_a_day_s_last_activity_is_its_latest_story_s(client: TestClient, session: Session) -> None:
    at = _utc(2091, 8, 4, 8)
    _story(session, at, last_activity=at + timedelta(days=3))
    _story(session, at + timedelta(hours=2))

    (row,) = client.get("/v1/archive/days", params={"year": 2091, "month": 8}).json()

    assert row["last_activity_at"] == "2091-08-07T08:00:00Z"


def test_the_sitemap_dates_a_story_by_its_activity_or_else_its_publication(
    client: TestClient, session: Session
) -> None:
    quiet = _story(session, _utc(2091, 9, 1, 8))
    active = _story(session, _utc(2091, 9, 2, 8), last_activity=_utc(2091, 9, 5, 10))
    # Swiss September, though UTC still says August.
    early = _story(session, _utc(2091, 8, 31, 22, 30))

    rows = client.get("/v1/sitemap/stories", params={"year": 2091, "month": 9}).json()

    assert rows == [
        {"slug": early.slug, "lastmod": "2091-08-31T22:30:00Z"},
        {"slug": quiet.slug, "lastmod": "2091-09-01T08:00:00Z"},
        {"slug": active.slug, "lastmod": "2091-09-05T10:00:00Z"},
    ]


def test_an_empty_sitemap_month_is_an_empty_list(client: TestClient) -> None:
    response = client.get("/v1/sitemap/stories", params={"year": 2091, "month": 11})

    assert (response.status_code, response.json()) == (200, [])
    assert client.get("/v1/sitemap/stories", params={"year": 2091}).status_code == 422
