"""The story gate: which clusters become stories, and which must not.

Every case here is one the live pipeline got wrong. The three edges of the
one-sided floor (docs/sources.md 3.3) turned 53 promoted stories into 2 on the run
that found them, and all three failed silently -- a football transfer carried
by Blick and watson looks exactly like a measured blind spot if you count
articles instead of newsrooms.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, FulltextStatus, Language, RatingDimension
from unbubble_core.models import Article, Outlet, OutletRating
from unbubble_pipeline.clustering.gate import by_kind, decide, founding_members, is_sport

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]

#: Enough tracked newsrooms on either side and in every region that no
#: relaxation fires unless a test asks for it, so a passing case is passing on
#: the rule under test rather than on a floor that happened to drop.
TRACKED_SIDE = {"left": 3, "right": 3}
TRACKED_REGION = {"de": 7, "fr": 4, "it": 2}


def _outlet(lean: float | None = None, *, slug: str = "x") -> Outlet:
    outlet = Outlet(slug=slug, name=slug.upper())
    outlet.ratings = (
        []
        if lean is None
        else [
            OutletRating(
                dimension=RatingDimension.LEFT_RIGHT,
                value=lean,
                scale="foeg_-100_100",
                source_citation={"study": "fög"},
            )
        ]
    )
    # Each stub is its own newsroom unless a test deliberately shares one.
    outlet.newsroom_id = uuid.uuid4()
    return outlet


def _article(
    outlet: Outlet,
    *,
    title: str = "Eine Meldung",
    language: Language = Language.DE,
    status: FulltextStatus = FulltextStatus.FETCHED,
    url: str = "https://example.ch/politik/eine-meldung",
    minutes_ago: int = 0,
) -> Article:
    article = Article(
        url=url,
        title=title,
        language=language,
        published_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
        fulltext_status=status,
    )
    article.id = uuid.uuid4()
    article.outlet = outlet
    article.outlet_id = outlet.newsroom_id
    article.syndication_group_id = None
    return article


def _decide(articles: list[Article], **overrides: object):  # type: ignore[no-untyped-def]
    recurring: dict[tuple[uuid.UUID, str], int] = {}
    kwargs: dict[str, object] = {
        "tracked_on_side": TRACKED_SIDE,
        "tracked_in_region": TRACKED_REGION,
        "recurring_heads": recurring,
        "settings": SETTINGS,
    }
    kwargs.update(overrides)
    return decide(articles, **kwargs)  # type: ignore[arg-type]


# -- the ordinary bar -------------------------------------------------------


def test_three_newsrooms_are_a_comparison() -> None:
    verdict = _decide([_article(_outlet()) for _ in range(3)])
    assert verdict.promote
    assert verdict.floor == 3
    assert len(verdict.newsrooms) == 3


def test_two_unrated_newsrooms_are_thin_coverage() -> None:
    """Nothing rated means no measured side, so no lower gate applies."""
    verdict = _decide([_article(_outlet()) for _ in range(2)])
    assert not verdict.promote
    assert verdict.reason == "below_floor"


def test_one_newsroom_under_many_mastheads_counts_once() -> None:
    """A syndicated wire story under three mastheads is one newsroom's work.

    Presenting it as three is the illusion of plural coverage this product
    exists to expose (docs/product.md 1.2), so committing it ourselves in the gate
    would be the worst place of all.
    """
    newsroom = uuid.uuid4()
    text = uuid.uuid4()
    articles = []
    for i in range(3):
        outlet = _outlet(slug=f"masthead-{i}")
        outlet.newsroom_id = newsroom
        article = _article(outlet, minutes_ago=i)
        article.syndication_group_id = text
        articles.append(article)

    verdict = _decide(articles)
    assert len(verdict.newsrooms) == 1
    assert not verdict.promote


# -- the one-sided floor, and its three edges -------------------------------


def test_two_right_rated_newsrooms_promote() -> None:
    """The case the lower gate exists for: nzz.ch (+17) and Weltwoche (+59)
    carried it and nobody else did. That is not thin coverage, it is a measured
    blind spot on one side of the spectrum."""
    verdict = _decide([_article(_outlet(17)), _article(_outlet(59))])
    assert verdict.promote
    assert verdict.side == "right"
    assert verdict.floor == 2


def test_centre_coverage_breaks_a_one_sided_claim() -> None:
    """A story the centre also carried is not a story one wing carried alone,
    whatever the count. Without this the exception is a general relaxation of
    the gate: the same two newsrooms promote when both are right-rated and must
    not when one of them is the centre."""
    verdict = _decide([_article(_outlet(59)), _article(_outlet(-1))])
    assert verdict.side is None
    assert not verdict.promote
    assert verdict.floor == 3


def test_centre_coverage_does_not_block_the_ordinary_gate() -> None:
    """Losing the lower gate must not lose the higher one: the same coverage
    with a third newsroom is an ordinary story."""
    verdict = _decide([_article(_outlet(17)), _article(_outlet(59)), _article(_outlet(-1))])
    assert verdict.side is None
    assert verdict.promote
    assert verdict.floor == 3


def test_unrated_coverage_does_not_break_a_one_sided_claim() -> None:
    """fög measured no Italian-language title, so counting RSI as an opposing
    side would assert something the study never said."""
    verdict = _decide(
        [_article(_outlet(17)), _article(_outlet(59)), _article(_outlet(), language=Language.IT)]
    )
    assert verdict.side == "right"
    assert verdict.promote


def test_unrated_coverage_does_not_establish_one_either() -> None:
    """A cluster with nothing rated in it has no measured side, so the lower
    gate cannot open on an absence of data. The first live run promoted 53
    stories -- almost all football transfers -- on exactly this."""
    verdict = _decide([_article(_outlet()), _article(_outlet())])
    assert verdict.side is None
    assert not verdict.promote


def test_one_newsroom_filing_repeatedly_is_still_one_newsroom() -> None:
    """The gate is handed an outlet per *article*, so Blick publishing three
    pieces arrived as three left-rated outlets and cleared the two-rated bar by
    itself -- which is how "only the left covered this" got asserted from a
    single masthead."""
    blick = _outlet(-79, slug="blick")
    verdict = _decide([_article(blick, title=f"Meldung {i}", minutes_ago=i) for i in range(3)])
    assert verdict.side == "left"
    assert not verdict.promote
    assert verdict.reason == "one_sided_unsupported"


def test_a_thinly_rated_one_sided_cluster_is_rejected_outright() -> None:
    """One measured title behind a blind-spot claim is not enough even when
    other newsrooms are present: the claim is about the spectrum, and unrated
    coverage cannot support it."""
    verdict = _decide(
        [_article(_outlet(59)), _article(_outlet()), _article(_outlet()), _article(_outlet())]
    )
    assert verdict.reason == "one_sided_unsupported"
    assert not verdict.promote, "four newsrooms, but the side it claims rests on one"


def test_the_side_floor_never_exceeds_what_is_tracked() -> None:
    """Under the +/-15 cut exactly one tracked title is left of centre, so an
    unconditional two would be a standing exclusion of the entire left rather
    than a quality bar."""
    verdict = _decide([_article(_outlet(-79))], tracked_on_side={"left": 1, "right": 3})
    assert verdict.promote
    assert verdict.floor == 1


# -- the language-region floor ----------------------------------------------


def test_an_italian_only_story_faces_the_reachable_bar() -> None:
    """We track two Italian-language newsrooms, so a three-newsroom bar is not
    a standard there but an exclusion: every single-region story that promoted
    before this existed was German (docs/sources.md 3.3)."""
    verdict = _decide(
        [
            _article(_outlet(), language=Language.IT),
            _article(_outlet(), language=Language.IT),
        ]
    )
    assert verdict.region == "it"
    assert verdict.promote
    assert verdict.floor == 2


def test_a_german_only_story_is_unaffected() -> None:
    """German can reach three, so the region floor changes nothing for it --
    which is what keeps the relaxation from becoming a general one."""
    verdict = _decide([_article(_outlet()), _article(_outlet())])
    assert verdict.region == "de"
    assert not verdict.promote
    assert verdict.floor == 3


def test_a_region_we_now_track_fully_loses_its_relaxation() -> None:
    """Self-correcting by design: the Romandie reached four newsrooms, so
    French-only stories face the ordinary gate again."""
    verdict = _decide(
        [
            _article(_outlet(), language=Language.FR),
            _article(_outlet(), language=Language.FR),
        ]
    )
    assert verdict.floor == 3
    assert not verdict.promote


def test_cross_language_coverage_has_no_region() -> None:
    """Two regions is not one, so neither region floor applies."""
    verdict = _decide(
        [_article(_outlet()), _article(_outlet(), language=Language.FR)],
    )
    assert verdict.region is None


# -- single-article stories -------------------------------------------------


def test_a_deliberate_singleton_is_not_re_tested_against_a_newsroom_count() -> None:
    """`group()` never emits a one-member cluster, so anything this size was
    already through the column, readability and connectedness filters. Republik
    has no fög rating, so re-testing it here would reject every one of its
    stories -- the outcome keying eligibility on clustering behaviour rather
    than on a rating was meant to avoid."""
    verdict = _decide([_article(_outlet(), title="Ein Essay")])
    assert verdict.promote
    assert verdict.floor == 1


def test_a_standing_column_is_not_an_event() -> None:
    """Half the WOZ's output is a recurring format, and promoting those fills
    the left of the spectrum with listings and letters pages."""
    woz = _outlet(-79, slug="woz")
    article = _article(woz, title="Politour: Diese Woche")
    verdict = _decide(
        [article],
        recurring_heads={(article.outlet_id, "politour"): 9},
    )
    assert not verdict.promote
    assert verdict.reason == "standing_column"


def test_a_single_source_story_has_to_be_readable() -> None:
    """With one article there is nothing else to write the story from, so a
    teaser or a purged body leaves a page that can never say more than its own
    headline."""
    verdict = _decide([_article(_outlet(), status=FulltextStatus.TEASER_ONLY)])
    assert not verdict.promote
    assert verdict.reason == "unreadable"


def test_a_multi_newsroom_story_needs_neither_check() -> None:
    """An event two newsrooms independently covered is news whatever either of
    them called it, and the others carry the text."""
    first = _article(_outlet(), title="Kommentar: Zur Lage", status=FulltextStatus.TEASER_ONLY)
    second = _article(_outlet(), title="Zur Lage", status=FulltextStatus.TEASER_ONLY)
    third = _article(_outlet(), title="Die Lage")
    verdict = _decide(
        [first, second, third],
        recurring_heads={(first.outlet_id, "kommentar"): 40},
    )
    assert verdict.promote


# -- the one excluded topic -------------------------------------------------


@pytest.mark.parametrize(
    ("urls", "expected"),
    [
        (["https://www.blick.ch/sport/fussball/transfer-123.html"], True),
        (["https://www.blick.ch/politik/abstimmung.html"], False),
        # Half is the threshold, and half is enough.
        (
            [
                "https://www.blick.ch/sport/a.html",
                "https://www.watson.ch/politik/b.html",
            ],
            True,
        ),
    ],
)
def test_sport_is_read_off_the_publishers_own_section(urls: list[str], expected: bool) -> None:
    assert is_sport(urls, SETTINGS) is expected


def test_the_sport_filter_can_be_switched_off_without_touching_the_gate() -> None:
    off = Settings(_env_file=None, topic_filter_sport=False)  # type: ignore[call-arg]
    assert is_sport(["https://www.blick.ch/sport/fussball/transfer-123.html"], off) is False


def _kinded(kind: ArticleKind | None) -> Article:
    article = _article(_outlet())
    article.kind = kind
    return article


def test_articles_are_sorted_by_where_they_may_go() -> None:
    report, view, junk, unread = (
        _kinded(k) for k in (ArticleKind.REPORT, ArticleKind.PERSPECTIVE, ArticleKind.DISCARD, None)
    )
    kinds = by_kind([report, view, junk, unread])
    assert kinds.reports == (report,)
    assert kinds.perspectives == (view,)
    assert kinds.discards == (junk,)
    assert kinds.unclassified == (unread,), "held, never guessed to be a report"


def test_commentary_alone_founds_nothing() -> None:
    """`armeechef-suessli-verbreitete-fixpreis-luege` was founded as an event
    story on two opinion pieces. Without a report there is no occurrence,
    whatever the model says about the perspectives (decision 0023)."""
    views = [_kinded(ArticleKind.PERSPECTIVE) for _ in range(3)]
    relations = {v.id: "commentary" for v in views}
    assert founding_members([], views, relations) == []


def test_a_perspective_counts_only_where_check_b_placed_it_on_the_occurrence() -> None:
    """The owner's rule of 2026-09-30: commentary on this occurrence counts
    towards the three newsrooms; a piece on the general subject does not."""
    reports = [_kinded(ArticleKind.REPORT), _kinded(ArticleKind.REPORT)]
    on_it, same, general, unasked = (_kinded(ArticleKind.PERSPECTIVE) for _ in range(4))
    relations = {on_it.id: "commentary", same.id: "same_event", general.id: "different_event"}

    founders = founding_members(reports, [on_it, same, general, unasked], relations)

    assert founders == [*reports, on_it, same]
    assert _decide(founders).promote
    assert not _decide(founding_members(reports, [general, unasked], relations)).promote


def test_without_the_check_only_reports_count() -> None:
    reports = [_kinded(ArticleKind.REPORT)]
    view = _kinded(ArticleKind.PERSPECTIVE)
    assert founding_members(reports, [view], None) == reports
