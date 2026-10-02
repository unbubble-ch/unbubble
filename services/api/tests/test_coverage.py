"""What a story's coverage looks like, and the honesty rules built into it.

These are the numbers printed on every tile and in the story sidebar, so the
failure modes here are not cosmetic: an unmeasured outlet quietly counted as
centrist, or a percentage taken over a denominator that includes outlets fög
never measured, would both turn an honest gap into an assertion unbubble has
no source for.
"""

import uuid

from unbubble_api.coverage import bucket_of, describe
from unbubble_api.mappers import article_teaser, outlet_read
from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, Cadence, Language, PaywallModel, RatingDimension
from unbubble_core.models import Article, Newsroom, Outlet, OutletRating, Owner

SETTINGS = Settings()


def make_outlet(
    slug: str,
    *,
    lean: float | None = None,
    language: Language = Language.DE,
    owner_slug: str = "some-house",
) -> Outlet:
    """An outlet graph complete enough for `describe`, without a database.

    ``newsroom_id`` is set explicitly: assigning the relationship alone leaves
    the foreign key None until a flush, and None is exactly the value the
    newsroom de-duplication keys on.
    """
    owner = Owner(id=uuid.uuid4(), name=owner_slug, slug=owner_slug)
    newsroom = Newsroom(
        id=uuid.uuid4(), name=f"{slug} newsroom", slug=f"{slug}-newsroom", owner=owner
    )
    outlet = Outlet(
        id=uuid.uuid4(),
        newsroom_id=newsroom.id,
        newsroom=newsroom,
        name=slug.upper(),
        slug=slug,
        url=f"https://{slug}.example",
        language=language,
        paywall_model=PaywallModel.FREE,
        cadence=Cadence.DAILY,
    )
    if lean is not None:
        outlet.ratings = [
            OutletRating(
                dimension=RatingDimension.LEFT_RIGHT,
                value=lean,
                scale="foeg_-100_100",
                source_citation={
                    "study": "fög",
                    "measured_title": slug,
                    "year": 2023,
                },
            )
        ]
    return outlet


def make_article(
    outlet: Outlet,
    *,
    language: Language | None = None,
    syndication_group: uuid.UUID | None = None,
    is_opinion: bool | None = None,
) -> Article:
    return Article(
        id=uuid.uuid4(),
        outlet=outlet,
        title="headline",
        url=f"https://{outlet.slug}.example/a/{uuid.uuid4()}",
        language=language or outlet.language,
        syndication_group_id=syndication_group,
        is_opinion=is_opinion,
    )


def test_an_unmeasured_outlet_is_unrated_not_centre() -> None:
    """The single most important rule in this module.

    fög measured no Italian-language title at all. Letting "no measurement"
    fall through to "centre" would invent a position for every Italian outlet
    unbubble covers.
    """
    outlet = make_outlet("rsi", lean=None, language=Language.IT)
    coverage = describe([make_article(outlet)], SETTINGS)

    assert coverage.unrated.newsrooms == 1
    assert coverage.unrated.outlets == ["rsi"]
    assert coverage.centre.newsrooms == 0
    assert coverage.rated_newsrooms == 0


def test_bucket_of_agrees_with_the_buckets_describe_builds() -> None:
    """One implementation of the thresholds, not two.

    ``bucket_of`` is what the API puts on every outlet it serves, and
    ``describe`` is what draws the bar beside it. If they ever disagree, a
    badge contradicts the chart next to it.
    """
    outlets = [
        make_outlet("woz", lean=-79.0),
        make_outlet("blick", lean=-14.0),
        make_outlet("srf", lean=-1.0),
        make_outlet("nzz", lean=17.0),
        make_outlet("weltwoche", lean=59.0),
        make_outlet("cdt", lean=None),
    ]
    coverage = describe([make_article(outlet) for outlet in outlets], SETTINGS)

    for outlet in outlets:
        side = bucket_of(outlet, SETTINGS)
        bucket = getattr(coverage, side or "unrated")
        assert outlet.slug in bucket.outlets, f"{outlet.slug} placed inconsistently"


def test_syndicated_copies_count_as_one_newsroom() -> None:
    """Several mastheads carrying one text is the illusion of plural coverage
    this product exists to expose (docs/product.md 1.2)."""
    group = uuid.uuid4()
    articles = [
        make_article(make_outlet(f"masthead-{i}", lean=5.0), syndication_group=group)
        for i in range(3)
    ]
    coverage = describe(articles, SETTINGS)

    assert coverage.centre.newsrooms == 1
    assert coverage.private_newsrooms == 1


def test_shares_are_taken_over_the_rated_subset_and_sum_to_100() -> None:
    """A percentage whose denominator included unmeasured outlets would
    understate every position; three numbers summing to 99 look like a bug."""
    articles = [
        make_article(make_outlet("left-one", lean=-40.0)),
        make_article(make_outlet("centre-one", lean=0.0)),
        make_article(make_outlet("right-one", lean=40.0)),
        make_article(make_outlet("unmeasured", lean=None)),
    ]
    coverage = describe(articles, SETTINGS)

    assert coverage.rated_newsrooms == 3
    assert coverage.unrated.newsrooms == 1
    assert coverage.left_share + coverage.centre_share + coverage.right_share == 100


def test_a_blind_spot_claim_needs_two_rated_newsrooms_on_the_other_side() -> None:
    """ "The left is ignoring this" inferred from one measured outlet would be an
    unsourced assertion, which is the one thing unbubble must not make."""
    one_side = describe([make_article(make_outlet("nzz", lean=17.0))], SETTINGS)
    assert "for_the_left" not in one_side.flags

    two_sides = describe(
        [
            make_article(make_outlet("nzz", lean=17.0)),
            make_article(make_outlet("weltwoche", lean=59.0)),
        ],
        SETTINGS,
    )
    assert "for_the_left" in two_sides.flags


def test_an_absent_side_is_marked_even_below_the_blind_spot_claim_floor() -> None:
    """Yellow answers the direct question "did this side report?" everywhere.

    Homepage placement makes a stronger inference and still needs two rated
    newsrooms; the visual absence marker does not.  Keeping separate flags
    prevents the display rule from weakening the editorial gate.
    """
    one_right = describe([make_article(make_outlet("nzz", lean=17.0))], SETTINGS)
    assert "left_absent" in one_right.flags
    assert "for_the_left" not in one_right.flags

    centre_only = describe([make_article(make_outlet("srf", lean=0.0))], SETTINGS)
    assert {"left_absent", "right_absent"} <= set(centre_only.flags)


def test_all_languages_flag_needs_all_three_regions() -> None:
    articles = [
        make_article(make_outlet("srf", lean=-1.0, language=Language.DE)),
        make_article(make_outlet("rts", lean=-3.0, language=Language.FR)),
    ]
    assert "all_languages" not in describe(articles, SETTINGS).flags

    articles.append(make_article(make_outlet("rsi", language=Language.IT)))
    assert "all_languages" in describe(articles, SETTINGS).flags


def test_public_only_flag_tracks_the_owner_not_the_outlet_count() -> None:
    """The three SRG portals are separate newsrooms sharing one owner."""
    srg = [make_article(make_outlet(slug, owner_slug="srg-ssr")) for slug in ("srf", "rts", "rsi")]
    coverage = describe(srg, SETTINGS)
    assert coverage.public_newsrooms == 3
    assert coverage.private_newsrooms == 0
    assert "public_only" in coverage.flags

    coverage = describe([*srg, make_article(make_outlet("nzz", lean=17.0))], SETTINGS)
    assert "public_only" not in coverage.flags


def test_outlet_read_carries_the_lean_bucket() -> None:
    """The frontend must never hold a copy of the thresholds."""
    assert outlet_read(make_outlet("woz", lean=-79.0), SETTINGS).lean == "left"
    assert outlet_read(make_outlet("srf", lean=-1.0), SETTINGS).lean == "centre"
    assert outlet_read(make_outlet("weltwoche", lean=59.0), SETTINGS).lean == "right"
    assert outlet_read(make_outlet("rsi", lean=None), SETTINGS).lean is None


def test_the_teaser_marks_opinion_only_on_a_perspective() -> None:
    """«Meinung» is the shown mark, not the stored label: a Weltwoche Daily
    bundle the opinion label called opinion is a report and goes unmarked."""
    outlet = make_outlet("weltwoche", lean=59.0)
    column = make_article(outlet, is_opinion=True)
    column.kind = ArticleKind.PERSPECTIVE
    bundle = make_article(outlet, is_opinion=True)
    bundle.kind = ArticleKind.REPORT
    for article in (column, bundle):
        # Column defaults apply at flush; there is no flush without a database.
        article.paywalled = False
        article.is_syndication_primary = True

    assert article_teaser(column, Language.DE, SETTINGS).is_opinion is True
    assert article_teaser(bundle, Language.DE, SETTINGS).is_opinion is False


def test_commentary_is_a_separate_field_from_the_counted_sources() -> None:
    """A commentary must not move either number the story page prints.

    The gate counts newsrooms through `sources` and the page shows "X Artikel,
    Y Redaktionen" as its syndication-transparency feature (docs/sources.md 3.3), so
    folding commentary into that list would quietly inflate both. It is a
    separate field for that reason, and the schema is the place to assert it --
    the browser renders the two lists together, marked, and only the structure
    keeps the counts honest.
    """
    from unbubble_core.schemas import StoryCommentaryRead, StoryDetail

    detail = StoryDetail.model_fields
    assert "commentary" in detail
    assert detail["commentary"].annotation == list[StoryCommentaryRead]

    # And it carries no field that could be mistaken for coverage: no follow-ups,
    # no syndication group, nothing that implies a second voice.
    forbidden = {"more_from_newsroom", "syndicated_copies", "republished_as"}
    assert not forbidden & set(StoryCommentaryRead.model_fields)
