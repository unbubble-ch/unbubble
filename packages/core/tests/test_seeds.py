"""The seed files carry the product's credibility. Check them mechanically."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from unbubble_core.enums import (
    FeedKind,
    Language,
    OwnershipType,
    PaywallModel,
    RatingDimension,
)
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
        borrowed = [
            rating
            for rating in row.get("ratings", [])
            if rating["dimension"] == RatingDimension.LEFT_RIGHT.value
            and str(rating["scale"]).startswith("foeg")
        ]
        assert not borrowed, (
            f"{row['slug']} carries a fög-scaled left-right rating, but fög's "
            f"positioning study measured no Italian-language titles"
        )

        # An unbubble classification is allowed and is a different claim: it
        # states a side, carries no number, and names us as the source. The
        # thing this test forbids is a *fög* position on a title fög never
        # positioned -- narrowed to the scale for the same reason it was once
        # narrowed to the dimension, because the shorthand "fög measured no
        # Italian outlets" keeps being truer than the code that encodes it.
        own = [
            rating
            for rating in row.get("ratings", [])
            if rating["dimension"] == RatingDimension.LEFT_RIGHT.value
            and rating["scale"] == "unbubble_editorial"
        ]
        for rating in own:
            assert "value" not in rating, f"{row['slug']}: a classification carries no number"
            assert rating["side"] in ("left", "centre", "right"), row["slug"]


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


def test_every_outlet_declares_a_favicon(outlets) -> None:  # type: ignore[no-untyped-def]
    """The lean groups and source rows key art off this; a missing one falls
    back to a monogram, which is honest but should not be the default.

    An explicit ``favicon_url: null`` is allowed and means "checked, and the
    publisher refuses the hotlink": watson serves its icon with
    Cross-Origin-Resource-Policy: same-origin, so the browser blocks it and
    logs an error on every page. Omitting the key entirely still fails."""
    missing = [o["slug"] for o in outlets if "favicon_url" not in o]
    assert not missing, f"outlets with no favicon_url key: {missing}"


def test_favicon_urls_are_https(outlets) -> None:  # type: ignore[no-untyped-def]
    """Hotlinked into a page served over TLS; a plain http:// URL would be
    mixed content and silently blocked by the browser."""
    insecure = [
        o["slug"]
        for o in outlets
        if o.get("favicon_url") and not o["favicon_url"].startswith("https://")
    ]
    assert not insecure, f"non-https favicon_url: {insecure}"


#: MQR is primary: it is the study CLAUDE.md 3.1 names for quality and it rates
#: the broadcasters, which the Jahrbuch table does not. The Jahrbuch is used
#: only where MQR has no row at all.
MQR_SOURCE_ROWS = {
    "srf-news": ("srf.ch/news", 70.0),
    "rts-info": ("rts.ch/info", 68.0),
    "woz": ("WOZ - Die Wochenzeitung", 78.0),
    "weltwoche": ("Weltwoche", 74.0),
}
# 2026-09-09: nzz, tages-anzeiger, le-temps, watson and blick moved here from
# MQR_SOURCE_ROWS above. MQR rates each as a print+online brand; the Jahrbuch
# separately rates the exact website unbubble ingests, which is the more
# precise claim -- the same "don't transfer between measured titles" rule
# CLAUDE.md 3.1 already states for left_right. republik and blick-romandie are
# new rows, not moves: both were previously unrated (see
# test_only_rsi_lacks_a_quality_score below, updated the same day).
JAHRBUCH_SOURCE_ROWS = {
    "corriere-del-ticino": ("cdt.ch", 5.5),
    "nzz": ("nzz.ch", 8.1),
    "tages-anzeiger": ("tagesanzeiger.ch", 6.6),
    "le-temps": ("letemps.ch", 7.4),
    "watson": ("watson.ch", 5.3),
    "blick": ("Blick.ch", 4.9),
    "blick-romandie": ("blick.ch/fr", 4.9),
    "republik": ("republik.ch", 7.2),
}


def quality_of(outlet: dict[str, Any]) -> dict[str, Any] | None:
    for rating in outlet.get("ratings") or []:
        if rating["dimension"] == "quality":
            return rating
    return None


def test_quality_scores_match_the_published_tables(outlets) -> None:  # type: ignore[no-untyped-def]
    """Every score is checked against the raw file it was read from.

    An earlier pass mutated the seed file with index arithmetic and filed NZZ's
    score under Watson. Nothing about the result looked wrong -- every value was
    a real value from a real table -- so each one is compared against its named
    source row. A second pass then skipped the broadcasters entirely, because
    its "already present?" guard searched for "srf.ch/news" and found it in the
    outlet's own `url:`.
    """
    mqr: dict[str, float] = {}
    for line in (
        (seeds_dir() / "sources" / "mqr-gesamtscores-nach-medienmarken.tsv")
        .read_text(encoding="utf-8")
        .splitlines()[1:]
    ):
        fields = line.split("\t")
        if len(fields) > 3 and fields[3].strip():
            mqr[fields[0].strip()] = float(fields[3].replace(",", "."))

    jahrbuch: dict[str, float] = {}
    for line in (
        (seeds_dir() / "sources" / "foeg-jahrbuch-2025-qualitaetsscore.csv")
        .read_text(encoding="utf-8")
        .splitlines()[1:]
    ):
        title, _, scores = line.strip().partition(",")
        values = [v for v in scores.split() if v]
        if title and values:
            jahrbuch[title.strip()] = float(values[0].replace(",", "."))

    expected = {
        **{slug: (t, v, "mqr_0_100", mqr) for slug, (t, v) in MQR_SOURCE_ROWS.items()},
        **{
            slug: (t, v, "foeg_qualitaetsscore_0_10", jahrbuch)
            for slug, (t, v) in JAHRBUCH_SOURCE_ROWS.items()
        },
    }
    for outlet in outlets:
        rating = quality_of(outlet)
        if outlet["slug"] not in expected:
            assert rating is None, f"{outlet['slug']} has an unexpected quality score"
            continue
        measured_title, value, scale, published = expected[outlet["slug"]]
        assert rating is not None, f"{outlet['slug']} lost its quality score"
        assert published[measured_title] == value, "the source table changed under the test"
        assert float(rating["value"]) == value
        assert rating["citation"]["measured_title"] == measured_title
        assert rating["scale"] == scale


def test_only_rsi_lacks_a_quality_score(outlets) -> None:  # type: ignore[no-untyped-def]
    """MQR and the fög Jahrbuch between them rate every launch outlet except
    four small/regional/structural cases -- and each carries nothing rather
    than an invented middling number."""
    unrated = [o["slug"] for o in outlets if quality_of(o) is None]
    # Distinct reasons, worth keeping apart rather than collapsing into
    # "unrated". RSI: neither study covers Italian-language broadcasters.
    # Schaffhauser AZ, P.S. and Le Courrier: small or regional titles below the
    # size threshold either study samples at all.
    #
    # watson-romandie is unrated for a *structural* reason rather than a
    # sampling one: MQR rates `watson.ch` (the German masthead of the same
    # newsroom), and attaching it here would be the transfer 3.1 forbids --
    # same argument that used to apply to blick-romandie and republik too,
    # until 2026-09-09, when the fög Jahrbuch's own website-specific rows for
    # `blick.ch/fr` and `republik.ch` were found and seeded (there is no
    # equivalent Jahrbuch or MQR row for a French-language Watson site, so it
    # stays unrated). See the `left_right` comment on watson-romandie in the
    # seeds for the fuller argument, and the `quality` comments on
    # blick-romandie/republik for what changed.
    #
    # Note this is the *quality* dimension only. watson-romandie does carry a
    # `left_right` classification, because there a blank is not neutral: per
    # 3.3 unrated coverage neither breaks nor establishes a one-sided story, so
    # leaving it blank would let a story a centre newsroom demonstrably covered
    # qualify as one the centre ignored.
    assert unrated == [
        "rsi-news",
        "watson-romandie",
        "schaffhauser-az",
        "ps-zeitung",
        "le-courrier",
    ], unrated


def test_a_quality_rating_states_which_scale_it_is_on(outlets) -> None:  # type: ignore[no-untyped-def]
    """Two studies on two scales back this dimension. Without the scale on the
    row, 70 and 7.0 are indistinguishable and the stars would be wrong by a
    factor of ten."""
    for outlet in outlets:
        rating = quality_of(outlet)
        if rating is not None:
            assert rating["scale"] in {"mqr_0_100", "foeg_qualitaetsscore_0_10"}


@pytest.fixture(scope="module")
def owner_rows() -> list[dict[str, Any]]:
    return load("owners.yaml")


def test_every_owner_has_a_structured_ownership_type(owner_rows) -> None:  # type: ignore[no-untyped-def]
    """The filters readers get are built on this, so a missing value is a
    publisher that silently disappears from every filtered view."""
    for row in owner_rows:
        assert row.get("ownership_type"), f"{row['slug']}: no ownership_type"
        OwnershipType(row["ownership_type"])
        assert isinstance(row.get("for_profit"), bool), f"{row['slug']}: for_profit"
        assert isinstance(row.get("publicly_traded"), bool), f"{row['slug']}: publicly_traded"


def test_the_bucket_agrees_with_the_legal_form(owner_rows) -> None:  # type: ignore[no-untyped-def]
    """`legal_form` is the researched fact and `ownership_type` is its bucket, so
    the two must not drift apart. Checked on the words that actually decide it,
    rather than on the whole string, which is prose."""
    expected = {
        "Genossenschaft": OwnershipType.COOPERATIVE,
        "Stiftung": OwnershipType.FOUNDATION,
        "Fondazione": OwnershipType.FOUNDATION,
    }
    for row in owner_rows:
        form = row.get("legal_form") or ""
        for word, bucket in expected.items():
            if word in form:
                assert row["ownership_type"] == bucket.value, f"{row['slug']}: {form}"


def test_only_a_listed_company_is_publicly_traded(owner_rows) -> None:  # type: ignore[no-untyped-def]
    for row in owner_rows:
        if row["publicly_traded"]:
            assert row["ownership_type"] == OwnershipType.LISTED_COMPANY.value, row["slug"]


def test_a_public_broadcaster_and_a_foundation_are_not_for_profit(owner_rows) -> None:  # type: ignore[no-untyped-def]
    """A reader filtering for non-profit ownership is making a judgement about
    who the publisher answers to; getting this backwards would invert it."""
    for row in owner_rows:
        if row["ownership_type"] in {
            OwnershipType.PUBLIC_BROADCASTER.value,
            OwnershipType.FOUNDATION.value,
            OwnershipType.COOPERATIVE.value,
        }:
            assert row["for_profit"] is False, row["slug"]


def test_a_named_controller_is_a_person_or_house_not_a_platitude(owner_rows) -> None:  # type: ignore[no-untyped-def]
    """`controlled_by` exists to name someone. "die Aktionäre" is not a name, and
    padding the field would make the profile page look informative while saying
    nothing."""
    empty = {"aktionäre", "shareholders", "public", "diverse", "n/a"}
    for row in owner_rows:
        controller = (row.get("controlled_by") or "").strip()
        if controller:
            assert controller.lower() not in empty, row["slug"]
            assert len(controller) > 3, row["slug"]


def test_every_outlet_carries_a_left_right_position(outlets) -> None:  # type: ignore[no-untyped-def]
    """No outlet is unclassified, and that is now a rule rather than a fact.

    The balance dashboard and the story page both dropped their "unrated"
    category once all fourteen titles carried a side -- eight measured by fög,
    six classified by unbubble. A permanently empty bar reads as a category
    instead of the zero it is, so it was removed; this is what stops it coming
    back silently when the fifteenth outlet is seeded without a position.

    It does not require a *measurement*: a classification with a side and no
    number satisfies it, which is the whole point of that distinction.
    """
    missing = [
        row["slug"]
        for row in outlets
        if not any(
            rating["dimension"] == RatingDimension.LEFT_RIGHT.value
            for rating in row.get("ratings", [])
        )
    ]
    assert not missing, (
        f"outlets with no left-right position: {missing}. Either cite a study or "
        f"add an `unbubble_editorial` classification with a `side` and no value."
    )
