"""The card the front page and the feed serve: lean, but never less than a card draws.

Cut from a `StorySummary`, so these tests build one and check what survives
the cut. What must survive is decided by the components in apps/web: the tally
(one dot per newsroom, placed by the left-right study), the region map, the
gap marks, the age, the picture with its credit, and the newsroom count.
"""

import uuid
from datetime import UTC, datetime

from unbubble_api.mappers import card_outlets, story_card
from unbubble_api.schemas import HomePage, Section
from unbubble_core.config import Settings
from unbubble_core.schemas import Coverage, LeanBucket, OutletRead, PreviewImage, StorySummary
from unbubble_core.testing import newsroom_payload, outlet_payload, rating_payload

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
NOW = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)


def _outlet(slug: str, *, newsroom: dict[str, object] | None = None) -> OutletRead:
    return OutletRead.model_validate(
        outlet_payload(
            SETTINGS,
            slug=slug,
            name=slug.upper(),
            newsroom=newsroom or newsroom_payload(slug=slug),
            ratings=[
                rating_payload("left_right", 20.0, "foeg_-100_100"),
                rating_payload("quality", 7.1, "foeg_qualitaetsscore_0_10"),
            ],
            lean="right",
            favicon_url=f"https://{slug}.ch/favicon.ico",
            summary={"de": {"text": "Ein langer Wikipedia-Absatz."}},
            logo={"url": "https://commons.example/logo.svg"},
        )
    )


def _summary(*outlets: OutletRead) -> StorySummary:
    return StorySummary(
        id=uuid.uuid4(),
        slug="ein-ereignis",
        status="published",
        title="Ein Ereignis",
        summary="Was alle berichten.",
        article_count=4,
        newsroom_count=3,
        first_published_at=NOW,
        last_activity_at=NOW,
        active_at=NOW,
        outlets=list(outlets),
        coverage=Coverage(
            right=LeanBucket(newsrooms=1, outlets=["nzz"]),
            by_language={"de": 2},
            newsrooms_tracked={"de": 9, "fr": 5, "it": 2},
            flags=["for_the_left"],
            lean_spread=40.0,
        ),
        preview_image=PreviewImage(
            url="https://nzz.ch/bild.jpg",
            credit="Keystone",
            outlet_name="NZZ",
            outlet_slug="nzz",
            article_url="https://nzz.ch/artikel",
        ),
    )


def test_a_card_keeps_what_the_tiles_render_and_the_links_need() -> None:
    summary = _summary(_outlet("nzz"), _outlet("blick"))

    card = story_card(summary)

    assert card.slug == summary.slug
    assert card.title == summary.title
    assert card.summary == summary.summary
    assert card.newsroom_count == summary.newsroom_count
    assert card.active_at == summary.active_at
    assert card.last_activity_at == summary.last_activity_at
    assert card.outlet_slugs == ["nzz", "blick"]
    assert card.coverage.flags == ["for_the_left"]
    assert card.coverage.by_language == {"de": 2}
    assert card.coverage.newsrooms_tracked == {"de": 9, "fr": 5, "it": 2}
    # The picture keeps its credit and the article it links out to.
    assert card.preview_image == summary.preview_image


def test_a_card_outlet_keeps_the_lean_study_with_its_citation_and_drops_the_rest() -> None:
    (outlet,) = card_outlets([_summary(_outlet("nzz"))])

    assert [r.dimension for r in outlet.ratings] == ["left_right"]
    assert outlet.ratings[0].value == 20.0
    # Never a bare number: the study that measured the position travels with it.
    assert outlet.ratings[0].citation.study == "test study"
    assert outlet.lean == "right"
    assert (outlet.lean_left_max, outlet.lean_right_min) == (
        SETTINGS.lean_left_max,
        SETTINGS.lean_right_min,
    )
    assert outlet.favicon_url == "https://nzz.ch/favicon.ico"
    dumped = outlet.model_dump()
    for heavy in ("summary", "logo", "quality_detail", "url", "wikidata_qid"):
        assert heavy not in dumped


def test_mastheads_of_one_newsroom_keep_the_key_that_collapses_them() -> None:
    """Blick and Blick Romandie are one dot; the tally needs the newsroom id for that."""
    desk = newsroom_payload(slug="blick")
    outlets = card_outlets(
        [_summary(_outlet("blick", newsroom=desk), _outlet("blick-romandie", newsroom=desk))]
    )

    assert len({outlet.newsroom.id for outlet in outlets}) == 1


def test_the_page_serves_each_outlet_once_and_every_card_slug_resolves() -> None:
    nzz, blick, rts = _outlet("nzz"), _outlet("blick"), _outlet("rts-info")
    first, second = _summary(nzz, blick), _summary(blick, rts)

    page = HomePage(
        lead=story_card(first),
        sections=[Section(key="top", stories=[story_card(second)])],
        outlets=card_outlets([first, second]),
    )

    served = [outlet.slug for outlet in page.outlets]
    assert served == ["nzz", "blick", "rts-info"]
    named = set(page.lead.outlet_slugs if page.lead else []) | {
        slug for section in page.sections for card in section.stories for slug in card.outlet_slugs
    }
    assert named <= set(served)
