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


def test_italian_outlets_carry_no_foeg_rating(outlets) -> None:  # type: ignore[no-untyped-def]
    """fög scored no Italian-language titles. Borrowing a sibling's number
    would be the quietest way to destroy the product's credibility."""
    for row in outlets:
        if row["language"] != Language.IT.value:
            continue
        foeg = [r for r in row.get("ratings", []) if str(r.get("scale", "")).startswith("foeg")]
        assert not foeg, f"{row['slug']} has a fög rating but fög measured no Italian outlets"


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


def test_embeddable_is_explicit_per_outlet(outlets) -> None:  # type: ignore[no-untyped-def]
    """Not a default. Every outlet's embeddability was checked by hand against
    its own response headers (seeds/outlets.yaml, 2026-08-21) -- an outlet
    silently defaulting to False is fine, but silently defaulting to True would
    offer an iframe a publisher's own headers refuse to render."""
    missing = [o["slug"] for o in outlets if "embeddable" not in o]
    assert not missing, f"outlets with no explicit embeddable flag: {missing}"
    assert all(isinstance(o["embeddable"], bool) for o in outlets)
