"""The seed files' own shape.

Adding a source is the likeliest contribution this project receives from
outside, and a seed file is edited by hand. These tests are about what happens
when that edit is slightly wrong: the failure has to name the row and the
field, because the alternative is a database that quietly disagrees with the
file someone thought they had changed.
"""

import datetime

import pytest
import yaml
from pydantic import ValidationError

from unbubble_core.enums import Cadence, FeedKind, Language, PaywallModel, RatingDimension
from unbubble_core.seed.loader import _load_rows, seeds_dir
from unbubble_core.seed.schema import (
    FeedSeed,
    NewsroomSeed,
    OutletSeed,
    OwnerSeed,
    RatingSeed,
)


def _outlet(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "slug": "example",
        "name": "Example",
        "url": "https://example.ch",
        "language": "de",
        "paywall_model": "free",
        "cadence": "daily",
        "newsroom": "example-newsroom",
    }
    return base | overrides


def _rating(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "dimension": "left_right",
        "scale": "foeg_-100_100",
        "valid_from": "2023-01-01",
        "value": -12.0,
        "citation": {"study": "fög", "measured_title": "example.ch", "year": 2023},
    }
    return base | overrides


# --- the committed files themselves -----------------------------------------


@pytest.mark.parametrize(
    ("filename", "model"),
    [
        ("owners.yaml", OwnerSeed),
        ("newsrooms.yaml", NewsroomSeed),
        ("outlets.yaml", OutletSeed),
    ],
)
def test_every_committed_seed_row_parses(filename: str, model: type) -> None:
    """The schema describes the files we actually ship, not an ideal of them."""
    rows = _load_rows(filename, model)
    assert rows, f"{filename} is empty"


def test_referenced_slugs_resolve() -> None:
    """An outlet names a newsroom and a newsroom names an owner, by slug.

    A dangling reference is a KeyError deep inside the loader with no mention
    of which row, and it is the second most likely mistake after a typo.
    """
    owners = {row.slug for row in _load_rows("owners.yaml", OwnerSeed)}
    newsrooms = _load_rows("newsrooms.yaml", NewsroomSeed)
    outlets = _load_rows("outlets.yaml", OutletSeed)
    assert {row.owner for row in newsrooms} <= owners
    assert {row.newsroom for row in outlets} <= {row.slug for row in newsrooms}


def test_the_files_are_lists_of_mappings() -> None:
    for name in ("owners.yaml", "newsrooms.yaml", "outlets.yaml"):
        data = yaml.safe_load((seeds_dir() / name).read_text(encoding="utf-8"))
        assert isinstance(data, list)
        assert all(isinstance(row, dict) for row in data)


# --- what a wrong edit does --------------------------------------------------


def test_an_unknown_key_is_refused_rather_than_dropped() -> None:
    """The whole reason this module exists.

    Pydantic's default is to ignore a key it does not declare, so a misspelled
    `paywall_model` seeded a free outlet and nothing said otherwise.
    """
    misspelled = _outlet(paywal_model="hard")
    with pytest.raises(ValidationError) as caught:
        OutletSeed.model_validate(misspelled)
    messages = str(caught.value)
    assert "paywal_model" in messages
    assert "Extra inputs are not permitted" in messages


def test_the_error_names_the_row_and_the_field() -> None:
    """An error that does not say which of sixteen outlets is wrong is a hunt."""
    romansh = _outlet(language="rm")
    with pytest.raises(ValidationError) as caught:
        OutletSeed.model_validate(romansh)
    assert "language" in str(caught.value)


def test_enums_are_coerced_and_bad_values_refused() -> None:
    outlet = OutletSeed.model_validate(_outlet(language="fr", cadence="weekly"))
    assert outlet.language is Language.FR
    assert outlet.cadence is Cadence.WEEKLY
    assert outlet.paywall_model is PaywallModel.FREE
    unknown_model = _outlet(paywall_model="sometimes")
    with pytest.raises(ValidationError):
        OutletSeed.model_validate(unknown_model)


# --- the two rules a schema alone cannot state -------------------------------


def test_a_rating_is_a_measurement_or_a_classification_never_both() -> None:
    """Value and side are mutually exclusive by construction.

    A study measures a position and the side follows from it; unbubble's own
    classification states a side and no number, because a number would be
    invented precision that reads as a measurement in every query.
    """
    assert RatingSeed.model_validate(_rating()).side is None
    classified = RatingSeed.model_validate(
        _rating(value=None, side="left", scale="unbubble_editorial")
    )
    assert classified.value is None

    both = _rating(side="left")
    with pytest.raises(ValidationError, match="never both and never neither"):
        RatingSeed.model_validate(both)
    neither = _rating(value=None)
    with pytest.raises(ValidationError, match="never both and never neither"):
        RatingSeed.model_validate(neither)


def test_a_rating_cannot_exist_without_its_citation() -> None:
    """An unsourced badge is the one claim this product must never make."""
    row = _rating()
    del row["citation"]
    with pytest.raises(ValidationError, match="citation"):
        RatingSeed.model_validate(row)


def test_an_unverified_feed_is_not_polled() -> None:
    """`verified` and `active` answer different questions.

    `verified` is whether robots.txt and a real response permit us to poll at
    all; `active` is whether we want to. An unattended run must never depend on
    a guessed feed URL, so the default is not to poll.
    """
    assert FeedSeed.model_validate({"url": "https://example.ch/rss"}).should_poll is False
    assert (
        FeedSeed.model_validate({"url": "https://example.ch/rss", "verified": True}).should_poll
        is True
    )
    assert (
        FeedSeed.model_validate(
            {"url": "https://example.ch/rss", "verified": True, "active": False}
        ).should_poll
        is False
    )


def test_a_feed_defaults_to_rss_with_a_crawl_delay() -> None:
    feed = FeedSeed.model_validate({"url": "https://example.ch/rss"})
    assert feed.kind is FeedKind.RSS
    assert feed.crawl_delay_seconds == 2.0
    with pytest.raises(ValidationError):
        FeedSeed.model_validate({"url": "https://example.ch/rss", "crawl_delay_seconds": -1})


def test_a_probe_records_when_the_feed_was_last_checked_by_hand() -> None:
    feed = FeedSeed.model_validate(
        {
            "url": "https://example.ch/rss",
            "verified": True,
            "probe": {"date": "2026-08-18", "status": 200, "entries": 83},
        }
    )
    assert feed.probe is not None
    assert feed.probe.date == datetime.date(2026, 8, 18)
    assert feed.probe.entries == 83


def test_an_undisclosed_share_is_expressible() -> None:
    """Swiss companies need not publish a share register.

    "Not disclosed" is the commonest honest answer, so a holder with no
    percentage still has to be representable; the chart hatches it rather than
    leaving the holder out.
    """
    owner = OwnerSeed.model_validate(
        {
            "slug": "example-ag",
            "name": "Example AG",
            "ownership_type": "private_company",
            "shareholders": [{"name": "A family", "note": "not disclosed"}],
        }
    )
    assert owner.shareholders is not None
    assert owner.shareholders[0].percent is None
    with pytest.raises(ValidationError):
        OwnerSeed.model_validate(
            {
                "slug": "example-ag",
                "name": "Example AG",
                "ownership_type": "private_company",
                "shareholders": [{"name": "A family", "percent": 140}],
            }
        )


def test_an_italian_outlet_may_carry_no_ratings_at_all() -> None:
    """fög measured no Italian-language title, and an empty list says so."""
    outlet = OutletSeed.model_validate(_outlet(language="it"))
    assert outlet.ratings == []
    assert outlet.feeds == []


def test_quality_ratings_keep_their_dimension() -> None:
    rating = RatingSeed.model_validate(_rating(dimension="quality", scale="mqr_0_100", value=79.0))
    assert rating.dimension is RatingDimension.QUALITY
