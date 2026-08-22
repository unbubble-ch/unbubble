"""The seed files carry the product's credibility. Check them mechanically."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from unbubble_core.enums import FeedKind, Language, PaywallModel, RatingDimension
from unbubble_core.seed import seeds_dir

REQUIRED_CITATION_KEYS = {"study", "measured_title", "year"}


def load(name: str) -> list[dict[str, Any]]:
    return yaml.safe_load((seeds_dir() / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def owners() -> list[dict[str, Any]]:
    return load("owners.yaml")


@pytest.fixture(scope="module")
def newsrooms() -> list[dict[str, Any]]:
    return load("newsrooms.yaml")


@pytest.fixture(scope="module")
def outlets() -> list[dict[str, Any]]:
    return load("outlets.yaml")


def test_seeds_directory_exists() -> None:
    assert Path(seeds_dir()).is_dir()


def test_slugs_are_unique(owners, newsrooms, outlets) -> None:  # type: ignore[no-untyped-def]
    for rows in (owners, newsrooms, outlets):
        slugs = [row["slug"] for row in rows]
        assert len(slugs) == len(set(slugs))


def test_every_newsroom_has_a_known_owner(owners, newsrooms) -> None:  # type: ignore[no-untyped-def]
    known = {row["slug"] for row in owners}
    assert all(row["owner"] in known for row in newsrooms)


def test_every_outlet_has_a_known_newsroom(newsrooms, outlets) -> None:  # type: ignore[no-untyped-def]
    known = {row["slug"] for row in newsrooms}
    assert all(row["newsroom"] in known for row in outlets)


def test_enums_are_valid(outlets) -> None:  # type: ignore[no-untyped-def]
    for row in outlets:
        Language(row["language"])
        PaywallModel(row.get("paywall_model", "free"))
        for feed in row.get("feeds", []):
            FeedKind(feed.get("kind", "rss"))


def test_every_rating_carries_full_provenance(outlets) -> None:  # type: ignore[no-untyped-def]
    """A bare number is exactly what this product must never ship."""
    for row in outlets:
        for rating in row.get("ratings", []):
            RatingDimension(rating["dimension"])
            assert rating.get("scale"), f"{row['slug']}: rating without a scale"
            citation = rating.get("citation") or {}
            missing = REQUIRED_CITATION_KEYS - set(citation)
            assert not missing, f"{row['slug']}: citation missing {sorted(missing)}"
            assert isinstance(citation["year"], int)


def test_italian_outlets_carry_no_left_right_rating(outlets) -> None:  # type: ignore[no-untyped-def]
    """fög's *political positioning* study scored no Italian-language titles.
    Borrowing a sibling's number would be the quietest way to destroy the
    product's credibility.

    Scoped to `left_right` on purpose. This test used to reject any fög-scaled
    rating on an Italian outlet, on the shorthand that "fög measured no Italian
    outlets" -- which is true of the positioning study and false of the
    Jahrbuch's quality scores, where Corriere del Ticino is rated (cdt.ch, 5.5).
    Two different studies by the same institute measure different sets, and
    conflating them would have meant discarding a real published number.
    """
    for row in outlets:
        if row["language"] != Language.IT.value:
            continue
        positioning = [
            rating
            for rating in row.get("ratings", [])
            if rating["dimension"] == RatingDimension.LEFT_RIGHT.value
        ]
        assert not positioning, (
            f"{row['slug']} has a left-right rating, but fög's positioning study "
            f"measured no Italian-language titles"
        )


def test_measured_title_is_recorded_per_rating(outlets) -> None:  # type: ignore[no-untyped-def]
    """nzz.ch's score must never be transferred to another NZZ title."""
    for row in outlets:
        for rating in row.get("ratings", []):
            assert rating["citation"]["measured_title"].strip()


def test_launch_set_spans_all_three_language_regions(outlets) -> None:  # type: ignore[no-untyped-def]
    languages = {row["language"] for row in outlets}
    assert languages == {"de", "fr", "it"}


def test_story_gate_is_satisfiable(newsrooms, outlets) -> None:  # type: ignore[no-untyped-def]
    """The gate needs 3 distinct newsrooms; the launch set must clear it with
    room to spare or no story will ever publish."""
    active_newsrooms = {row["newsroom"] for row in outlets}
    assert len(active_newsrooms) >= 3


def test_unverified_feeds_are_flagged_not_assumed(outlets) -> None:  # type: ignore[no-untyped-def]
    """Feed URLs are unverified until Phase 1 confirms them (CLAUDE.md 10.1).
    Each must say so explicitly rather than defaulting to 'probably fine'."""
    for row in outlets:
        for feed in row.get("feeds", []):
            assert "verified" in feed, f"{row['slug']}: feed {feed['url']} has no verified flag"


def test_every_outlet_has_a_favicon(outlets) -> None:  # type: ignore[no-untyped-def]
    """The lean groups and source rows key art off this; a missing one falls
    back to a generic mark, which is honest but should not be the default."""
    missing = [o["slug"] for o in outlets if not o.get("favicon_url")]
    assert not missing, f"outlets with no favicon_url: {missing}"


def test_favicon_urls_are_https(outlets) -> None:  # type: ignore[no-untyped-def]
    """Hotlinked into a page served over TLS; a plain http:// URL would be
    mixed content and silently blocked by the browser."""
    insecure = [o["slug"] for o in outlets if not o["favicon_url"].startswith("https://")]
    assert not insecure, f"non-https favicon_url: {insecure}"


QUALITY_SCALE = "foeg_qualitaetsscore_0_10"

#: Which row of the Jahrbuch table each outlet's score was taken from. The
#: study rates several mastheads twice -- website and print edition -- and the
#: two are different numbers about different products, so the pairing is
#: asserted rather than assumed.
QUALITY_SOURCE_ROWS = {
    "nzz": ("nzz.ch", 8.1),
    "tages-anzeiger": ("tagesanzeiger.ch", 6.6),
    "le-temps": ("letemps.ch", 7.4),
    "blick": ("Blick.ch", 4.9),
    "watson": ("watson.ch", 5.3),
    "corriere-del-ticino": ("cdt.ch", 5.5),
    "woz": ("Wochenzeitung", 7.6),
    "weltwoche": ("Weltwoche", 6.7),
}


def quality_of(outlet: dict[str, Any]) -> dict[str, Any] | None:
    for rating in outlet.get("ratings") or []:
        if rating["dimension"] == "quality":
            return rating
    return None


def test_quality_scores_match_the_published_table(outlets) -> None:  # type: ignore[no-untyped-def]
    """Every score is checked against the raw file it was read from.

    The first attempt at generating these entries mutated the seed file with
    index arithmetic and filed NZZ's 8.1 under Watson. Nothing about the result
    looked wrong -- the numbers were all real numbers from the real table -- so
    this test compares each value against its named source row.
    """
    raw = (seeds_dir() / "sources" / "foeg-jahrbuch-2025-qualitaetsscore.csv").read_text(
        encoding="utf-8"
    )
    published: dict[str, float] = {}
    for line in raw.splitlines()[1:]:
        title, _, scores = line.strip().partition(",")
        values = [v for v in scores.split() if v]
        if title and values:
            published[title.strip()] = float(values[0].replace(",", "."))

    for outlet in outlets:
        rating = quality_of(outlet)
        expected = QUALITY_SOURCE_ROWS.get(outlet["slug"])
        if expected is None:
            assert rating is None, f"{outlet['slug']} has an unexpected quality score"
            continue
        measured_title, value = expected
        assert rating is not None, f"{outlet['slug']} lost its quality score"
        assert published[measured_title] == value, "the source table changed under the test"
        assert rating["value"] == value
        assert rating["citation"]["measured_title"] == measured_title
        assert rating["scale"] == QUALITY_SCALE


def test_the_broadcasters_carry_no_quality_score(outlets) -> None:  # type: ignore[no-untyped-def]
    """The Jahrbuch table covers the press and online press. SRF, RTS and RSI
    are not in it, and a middling invented score would be far worse than a
    blank -- it would read as a measurement nobody made."""
    for slug in ("srf-news", "rts-info", "rsi-news"):
        outlet = next(o for o in outlets if o["slug"] == slug)
        assert quality_of(outlet) is None
