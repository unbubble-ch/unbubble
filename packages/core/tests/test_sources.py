"""The story gate's counting rule.

"7 Redaktionen" appears in the feed, in the page header and as the number of
rows in the source list. These tests exist because those three disagreed: the
count was computed in three places, and one of them depended on the order rows
came back from the database.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from unbubble_core.enums import ArticleKind, Cadence, Language, PaywallModel
from unbubble_core.models import Article, Newsroom, Outlet, Owner
from unbubble_core.sources import (
    count_articles,
    distinct_newsrooms,
    group_sources,
    newsrooms_by_language,
    shows_opinion_mark,
)

BASE = datetime(2026, 8, 21, 6, 0, tzinfo=UTC)


#: Newsrooms are shared by name, so two mastheads of one publisher really do
#: carry the same ``newsroom_id`` -- which is the thing being tested.
_NEWSROOMS: dict[str, Newsroom] = {}


def make_newsroom(name: str) -> Newsroom:
    if name not in _NEWSROOMS:
        owner = Owner(id=uuid.uuid4(), name=f"{name} AG", slug=f"{name}-ag")
        _NEWSROOMS[name] = Newsroom(id=uuid.uuid4(), name=name, slug=name, owner=owner)
    return _NEWSROOMS[name]


def make_outlet(slug: str, *, newsroom: str | None = None) -> Outlet:
    """An outlet graph complete enough for grouping, without a database.

    ``newsroom_id`` is set explicitly: assigning the relationship alone leaves
    the foreign key None until a flush, and None is the value the grouping keys
    on.
    """
    desk = make_newsroom(newsroom or slug)
    return Outlet(
        id=uuid.uuid4(),
        newsroom_id=desk.id,
        newsroom=desk,
        name=slug,
        slug=slug,
        url=f"https://{slug}.example",
        language=Language.DE,
        paywall_model=PaywallModel.FREE,
        cadence=Cadence.DAILY,
    )


def make_article(
    outlet: Outlet, minutes: int, *, group: uuid.UUID | None = None, primary: bool = True
) -> Article:
    return Article(
        id=uuid.uuid4(),
        outlet=outlet,
        title=f"{outlet.slug} at +{minutes}",
        url=f"https://{outlet.slug}.example/{minutes}",
        language=outlet.language,
        published_at=BASE + timedelta(minutes=minutes),
        syndication_group_id=group,
        is_syndication_primary=primary,
    )


def test_a_wire_story_counts_as_one_newsroom() -> None:
    """Watson and Blick both ran the same agency text.

    Counting that as two newsrooms is exactly the illusion of plural coverage
    this product exists to expose (docs/product.md 1.2).
    """
    wire = uuid.uuid4()
    watson = make_outlet("watson")
    blick = make_outlet("blick")
    groups = group_sources(
        [
            make_article(watson, 0, group=wire),
            make_article(blick, 85, group=wire, primary=False),
        ]
    )

    assert len(groups) == 1
    assert groups[0].outlet.slug == "watson"
    assert [a.outlet.slug for a in groups[0].syndicated] == ["blick"]


def test_grouping_does_not_depend_on_input_order() -> None:
    """The bug this module was extracted to fix.

    The old pipeline version skipped an article whose group it had seen, but a
    later article could still add that newsroom -- so the same story counted 7
    or 8 newsrooms depending on which row came back first.
    """
    wire = uuid.uuid4()
    watson = make_outlet("watson")
    blick = make_outlet("blick")
    nzz = make_outlet("nzz")
    articles = [
        make_article(watson, 0, group=wire),
        make_article(nzz, 5),
        make_article(watson, 80),
        make_article(blick, 85, group=wire, primary=False),
    ]

    expected = {g.outlet.slug for g in group_sources(articles)}
    for rotation in range(len(articles)):
        rotated = articles[rotation:] + articles[:rotation]
        assert {g.outlet.slug for g in group_sources(rotated)} == expected
        assert len(distinct_newsrooms(rotated)) == len(expected)


def test_a_newsroom_republishing_its_own_text_is_not_a_second_article() -> None:
    """SRF ran one piece under two headlines at two URLs.

    This used to land in `more`, which the story page renders as its own card,
    so SRF appeared twice over a single article -- the inflated coverage this
    product exists to expose, committed by us. Being in a syndication group
    means "the same text", so a member from the same newsroom is a
    republication, not a follow-up.
    """
    same = uuid.uuid4()
    srf = make_outlet("srf-news", newsroom="srf")
    groups = group_sources(
        [make_article(srf, 0, group=same), make_article(srf, 47, group=same, primary=False)]
    )

    assert len(groups) == 1
    assert groups[0].more == [], "a republication must not earn a second card"
    # Keyed by the article it duplicates, not a flat list on the newsroom.
    original = groups[0].article
    assert list(groups[0].republished) == [original.id]
    assert len(groups[0].republished[original.id]) == 1


def test_a_newsroom_writing_twice_still_gets_two_cards() -> None:
    """The distinction that matters is same *text*, not same newsroom. Two
    genuinely different pieces from one newsroom are two pieces of reporting,
    and the story page was deliberately changed to show them as such."""
    srf = make_outlet("srf-news", newsroom="srf")
    groups = group_sources([make_article(srf, 0), make_article(srf, 47)])

    assert len(groups) == 1
    assert len(groups[0].more) == 1
    assert groups[0].republished == {}
    assert groups[0].syndicated == []


def test_two_mastheads_of_one_newsroom_count_once() -> None:
    """The masthead-versus-newsroom distinction, without any syndication."""
    first = make_outlet("20min", newsroom="tamedia")
    second = make_outlet("tages-anzeiger", newsroom="tamedia")
    groups = group_sources([make_article(first, 0), make_article(second, 10)])

    assert len(groups) == 1
    assert len(groups[0].more) == 1


def test_every_article_appears_exactly_once() -> None:
    """Collapsing must not hide anything: the counts shrink, the links do not."""
    wire = uuid.uuid4()
    outlets = [make_outlet(slug) for slug in ("watson", "blick", "nzz", "rts")]
    articles = [
        make_article(outlets[0], 0, group=wire),
        make_article(outlets[1], 5, group=wire, primary=False),
        make_article(outlets[2], 10),
        make_article(outlets[2], 20),
        make_article(outlets[3], 30),
    ]

    groups = group_sources(articles)
    placed = [
        article.id
        for group in groups
        for article in [group.article, *group.more, *group.syndicated]
    ]
    assert sorted(map(str, placed)) == sorted(str(a.id) for a in articles)
    assert len(placed) == len(set(placed))


def test_the_representative_is_the_earliest_article() -> None:
    """Which makes "broke the news first" fall out of the grouping."""
    outlet = make_outlet("srf-news", newsroom="srf")
    late = make_article(outlet, 120)
    early = make_article(outlet, 3)
    groups = group_sources([late, early])

    assert groups[0].article.id == early.id


def test_articles_without_a_publication_date_sort_last() -> None:
    """A missing date must not blow up the comparison or win the row."""
    outlet = make_outlet("woz")
    dated = make_article(outlet, 10)
    undated = make_article(outlet, 0)
    undated.published_at = None

    groups = group_sources([undated, dated])
    assert groups[0].article.id == dated.id


def test_a_newsrooms_own_update_is_not_counted_but_a_syndicated_copy_is() -> None:
    """ "27 Artikel" for SRF's seven versions of one ticker overstates coverage
    in our own voice; a Tamedia text under four mastheads is four articles,
    because that inflation is the point the number makes."""
    ticker = uuid.uuid4()
    wire = uuid.uuid4()
    srf = make_outlet("srf")
    watson = make_outlet("watson")
    blick = make_outlet("blick")
    articles = [
        make_article(srf, 0, group=ticker),
        make_article(srf, 60, group=ticker, primary=False),
        make_article(srf, 120, group=ticker, primary=False),
        make_article(srf, 200),
        make_article(watson, 10, group=wire),
        make_article(blick, 15, group=wire, primary=False),
    ]

    assert count_articles(articles) == 4
    assert len(distinct_newsrooms(articles)) == 2


def test_a_newsroom_counts_in_every_language_it_published_in() -> None:
    """Watson and watson Romandie are one newsroom. Grouped, the French masthead
    disappeared behind the German representative, and the coverage list said
    «Romandie: keine Redaktion» beside a watson Romandie card."""
    watson = make_outlet("watson", newsroom="watson")
    romandie = make_outlet("watson-romandie", newsroom="watson")
    romandie.language = Language.FR
    nzz = make_outlet("nzz")
    articles = [make_article(watson, 0), make_article(nzz, 5), make_article(romandie, 10)]
    articles[2].language = Language.FR

    regions = newsrooms_by_language(articles)

    assert {code: len(ids) for code, ids in regions.items()} == {"de": 2, "fr": 1}
    assert len(distinct_newsrooms(articles)) == 2


@pytest.mark.parametrize(
    ("kind", "is_opinion", "shown"),
    [
        # The one case readers see: an argued position, filed as a perspective.
        (ArticleKind.PERSPECTIVE, True, True),
        # A perspective that explains or interviews without taking a side.
        (ArticleKind.PERSPECTIVE, False, False),
        (ArticleKind.PERSPECTIVE, None, False),
        # A Weltwoche Daily bundle, a quiz or a poll the opinion label called
        # opinion: it reports, or it compares with nothing, so it is unmarked.
        (ArticleKind.REPORT, True, False),
        (ArticleKind.DISCARD, True, False),
        (ArticleKind.REPORT, False, False),
        # Not yet read by the kind call: nothing is claimed about it.
        (None, True, False),
        (None, None, False),
    ],
)
def test_the_opinion_mark_needs_a_perspective_and_the_opinion_label(
    kind: ArticleKind | None, is_opinion: bool | None, shown: bool
) -> None:
    article = make_article(make_outlet("weltwoche"), 0)
    article.kind = kind
    article.is_opinion = is_opinion

    assert shows_opinion_mark(article) is shown
