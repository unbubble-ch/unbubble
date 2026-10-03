"""The self-audit's arithmetic.

An audit tool that miscounts is worse than no audit tool: it launders a guess as
a measurement. These fix the two distinctions that are easy to get wrong and
invisible when they are.
"""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from test_coverage import SETTINGS, make_article, make_outlet

from unbubble_api.mappers import story_card, story_summary
from unbubble_api.queries import released_sources
from unbubble_api.routers.balance import _scope
from unbubble_core.enums import ArticleKind, Language, StoryKind


class _Story:
    """The attributes `_scope` reads, without a database.

    `commentary` is a real member here rather than an afterthought: the
    dashboard counts commentary as coverage, because the story page and the
    front-page ranking both do, and a self-audit reading a different set of
    articles from the pages it audits is worse than no audit.
    """

    def __init__(self, articles: list[object], commentary: list[object] | None = None) -> None:
        self.id = uuid.uuid4()
        # Read by `story_summary` for the sitemap's `lastmod`. Here rather than set
        # per-test, because a story always has the attribute even when empty.
        self.last_activity_at = None
        # Every story has a kind; the balance audit counts event stories.
        self.kind = StoryKind.EVENT
        sources = [
            SimpleNamespace(
                article=article,
                is_commentary=False,
                topic_similarity=None,
                event_score=None,
            )
            for article in articles
        ]
        sources += [
            SimpleNamespace(
                article=article,
                is_commentary=True,
                topic_similarity=0.8,
                event_score=0.1,
            )
            for article in (commentary or [])
            if article.is_opinion is True or article.kind is not None
        ]
        # The snapshot admits only confirmed commentary, which since decision
        # 0023 means a classified piece; an opinion piece here stands for one.
        for source in sources:
            if source.is_commentary and source.article.kind is None:
                source.article.kind = ArticleKind.PERSPECTIVE
        self.published_release = SimpleNamespace(
            sources=sources,
            language_coverage=sorted({article.language.value for article in articles}),
            topic_tags=[],
        )


def test_commentary_counts_towards_coverage() -> None:
    """A commentary is a perspective, so the audit must see it.

    Left out, the dashboard contradicted the very pages it describes: a story
    rendering Watson and SRF cards under "Mitte" was reported as having no
    centre coverage at all, and an Italian commentary left the region row
    reading zero.
    """
    story = _Story(
        [make_article(make_outlet("nzz", lean=20.0))],
        commentary=[make_article(make_outlet("srf", lean=-1.0), is_opinion=True)],
    )

    scope = _scope([story], SETTINGS, {"de": 10})

    assert scope.lean.with_right == 1
    assert scope.lean.with_centre == 1, "the commentary supplies the centre"
    assert scope.lean.right_not_left == 1
    assert scope.articles == 2, "both the report and the commentary are articles"


def test_articles_count_per_article_and_newsrooms_collapse_syndication() -> None:
    """The same distinction every story page prints as "7 Artikel, 3 Redaktionen".

    Counting newsrooms per article would report syndicated copies as plural
    coverage, which is the illusion this product exists to expose (docs/product.md 1.2).
    """
    group = uuid.uuid4()
    story = _Story(
        [
            make_article(make_outlet("a", lean=-80.0)),
            make_article(make_outlet("b", lean=20.0), syndication_group=group),
            make_article(make_outlet("c", lean=20.0), syndication_group=group),
        ]
    )
    scope = _scope([story], SETTINGS, {"de": 3})

    assert scope.articles == 3
    assert scope.newsrooms == 2, "the two syndicated copies are one voice"
    assert scope.stories == 1


def test_the_asymmetry_counts_presence_not_volume() -> None:
    """ "Would I have missed this" is answered by one covering newsroom.

    A story is left-not-right whether the left carried it once or five times --
    weighting by volume would let the loudest outlet decide what counts as a
    blind spot, which is the effect the front page balances against.
    """
    left_only = _Story([make_article(make_outlet(f"l{i}", lean=-80.0)) for i in range(3)])
    right_only = _Story([make_article(make_outlet("r", lean=20.0))])
    both = _Story(
        [make_article(make_outlet("l", lean=-80.0)), make_article(make_outlet("r", lean=56.0))]
    )
    centre_only = _Story([make_article(make_outlet("c", lean=0.0))])

    scope = _scope([left_only, right_only, both, centre_only], SETTINGS, {})

    assert scope.lean.left_not_right == 1
    assert scope.lean.right_not_left == 1
    assert scope.lean.both_sides == 1
    assert scope.lean.neither_side == 1
    assert scope.lean.stories == 4


def test_an_unrated_outlet_is_never_folded_into_the_centre() -> None:
    """fög measured no Italian-language title, so this is a permanent gap and
    not a rounding case. Reporting it as centre would invent a measurement
    (docs/product.md 1.3)."""
    story = _Story([make_article(make_outlet("rsi", lean=None))])
    scope = _scope([story], SETTINGS, {})

    assert scope.lean.with_unrated == 1
    assert scope.lean.with_centre == 0
    assert scope.lean.neither_side == 1


def test_single_region_stories_are_the_language_bubble() -> None:
    from unbubble_core.enums import Language

    de_only = _Story([make_article(make_outlet("a", lean=None))])
    cross = _Story(
        [
            make_article(make_outlet("b", lean=None)),
            make_article(make_outlet("c", lean=None, language=Language.FR)),
        ]
    )
    scope = _scope([de_only, cross], SETTINGS, {"de": 8, "fr": 2})

    assert scope.regions.only == {"de": 1}, "only the story nobody else carried"
    assert scope.regions.stories["de"] == 2
    assert scope.regions.stories["fr"] == 1


def test_a_commented_story_is_not_a_unique_perspective() -> None:
    """The badge claims nobody else went near the subject.

    Once commentary renders as coverage that claim is checkable by eye, and it
    was wrong: a story with one Republik article and one NZZ commentary carried
    "Einzigartige Perspektive" with the NZZ card directly beneath it. The gate's
    own `newsroom_count` stays members-only -- it answers how many newsrooms
    reported the *event* -- but "is this a lone voice" is a different question
    and has to count everything the reader can see.
    """

    republik = make_outlet("republik", lean=None)
    nzz = make_outlet("nzz", lean=20.0)
    story = _Story([make_article(republik)], commentary=[make_article(nzz, is_opinion=True)])
    story.slug = "commented"  # type: ignore[attr-defined]
    story.status = "published"  # type: ignore[attr-defined]
    story.newsroom_count = 1  # type: ignore[attr-defined]
    story.article_count = 1  # type: ignore[attr-defined]
    story.language_coverage = ["de"]  # type: ignore[attr-defined]
    story.topic_tags = []  # type: ignore[attr-defined]
    story.first_published_at = None  # type: ignore[attr-defined]

    summary = story_summary(story, None, Language.DE, SETTINGS, {"de": 10})  # type: ignore[arg-type]

    assert summary.newsroom_count == 1, "the gate figure is deliberately untouched"
    assert not summary.unique_perspective, "an NZZ commentary means it is not a lone voice"


def test_an_unconfirmed_commentary_is_not_reader_facing_coverage() -> None:
    """A topical candidate is provisional until Stage 1 calls it opinion.

    The live linker labelled hundreds of ordinary event reports as commentary;
    those rows must affect neither the homepage summary nor its balance audit.
    """

    republik = make_outlet("republik", lean=None)
    event_report = make_article(make_outlet("rts", lean=0.0), is_opinion=False)
    story = _Story([make_article(republik)], commentary=[event_report])
    story.slug = "unconfirmed"  # type: ignore[attr-defined]
    story.status = "published"  # type: ignore[attr-defined]
    story.newsroom_count = 1  # type: ignore[attr-defined]
    story.article_count = 1  # type: ignore[attr-defined]
    story.language_coverage = ["de"]  # type: ignore[attr-defined]
    story.topic_tags = []  # type: ignore[attr-defined]
    story.first_published_at = None  # type: ignore[attr-defined]

    summary = story_summary(story, None, Language.DE, SETTINGS, {"de": 10})  # type: ignore[arg-type]
    scope = _scope([story], SETTINGS, {"de": 10})  # type: ignore[list-item]

    assert summary.unique_perspective
    assert len(summary.outlets) == 1
    assert summary.outlets[0].slug == "republik"
    assert scope.articles == 1


def test_working_membership_does_not_change_the_released_summary() -> None:
    """Ingestion may build the next revision while readers keep the old one."""

    released = make_article(make_outlet("released", lean=-20.0))
    working = make_article(make_outlet("working", lean=20.0))
    story = _Story([released])
    story.slug = "stable-release"  # type: ignore[attr-defined]
    story.status = "published"  # type: ignore[attr-defined]
    story.first_published_at = None  # type: ignore[attr-defined]
    story.story_articles = [SimpleNamespace(article=working)]  # type: ignore[attr-defined]

    summary = story_summary(story, None, Language.DE, SETTINGS, {"de": 10})  # type: ignore[arg-type]

    assert [outlet.slug for outlet in summary.outlets] == ["released"]
    assert summary.coverage.left.outlets == ["released"]
    assert summary.coverage.right.outlets == []


def test_analysis_counts_name_the_article_input_without_scoring_bias() -> None:
    """The audit reports available evidence, never a made-up bias score."""
    retrieved = make_article(make_outlet("retrieved", lean=0.0))
    retrieved.extraction = {
        "input": {"scope": "retrieved_text", "truncated": False},
        "framing_status": "ready",
    }
    limited = make_article(make_outlet("limited", lean=0.0))
    limited.extraction = {
        "input": {"scope": "teaser_or_title", "truncated": False},
        "framing_status": "unusable_or_partial_source",
    }
    truncated = make_article(make_outlet("truncated", lean=0.0))
    truncated.extraction = {
        "input": {"scope": "retrieved_text", "truncated": True},
        "framing_status": "failed",
    }
    missing = make_article(make_outlet("missing", lean=0.0))

    scope = _scope([_Story([retrieved, limited, truncated, missing])], SETTINGS, {})

    assert scope.analysis.retrieved_text_articles == 1
    assert scope.analysis.limited_input_articles == 2
    assert scope.analysis.unanalysed_articles == 1
    assert scope.analysis.framing_evidence_articles == 1
    assert scope.analysis.basic_framing_articles == 2


def test_unique_perspective_count_uses_reporting_newsrooms_and_commentary() -> None:
    single = _Story([make_article(make_outlet("single", lean=0.0))])
    commented = _Story(
        [make_article(make_outlet("reported", lean=0.0))],
        [make_article(make_outlet("commented", lean=20.0), is_opinion=True)],
    )
    broad = _Story(
        [
            make_article(make_outlet("first", lean=0.0)),
            make_article(make_outlet("second", lean=20.0)),
        ]
    )

    scope = _scope([single, commented, broad], SETTINGS, {})

    assert scope.unique_perspective_stories == 1
    assert scope.multiple_perspective_stories == 2


def test_activity_is_read_from_the_release() -> None:
    """`active_at` is the third-newest newsroom among what readers can see.

    Articles in the working membership but not yet released must not move it:
    the front page would rank a story on coverage its own page does not show.
    """
    now = datetime(2026, 9, 23, 12, tzinfo=UTC)
    released = []
    for slug, hours in (("a", 100), ("b", 30), ("c", 20), ("d", 10)):
        article = make_article(make_outlet(slug, lean=0.0))
        article.published_at = now - timedelta(hours=hours)
        released.append(article)
    unreleased = make_article(make_outlet("e", lean=0.0))
    unreleased.published_at = now - timedelta(hours=1)
    story = _Story(released)
    story.slug = "growing"  # type: ignore[attr-defined]
    story.status = "published"  # type: ignore[attr-defined]
    story.first_published_at = now - timedelta(hours=100)  # type: ignore[attr-defined]
    story.story_articles = [SimpleNamespace(article=unreleased)]  # type: ignore[attr-defined]

    summary = story_summary(story, None, Language.DE, SETTINGS, {"de": 10})  # type: ignore[arg-type]

    assert summary.first_published_at == now - timedelta(hours=100)
    assert summary.active_at == now - timedelta(hours=30)


def _commented(*commentary: object) -> _Story:
    story = _Story([make_article(make_outlet("republik", lean=None))], commentary=list(commentary))
    story.slug = "commented"  # type: ignore[attr-defined]
    story.status = "published"  # type: ignore[attr-defined]
    story.first_published_at = None  # type: ignore[attr-defined]
    return story


def test_the_card_counts_the_commentary_the_story_page_lists() -> None:
    """«3 Einordnungen» on the card is the number of pieces labelled «Einordnung» on the page.

    Both read `queries.released_sources`, so a perspective and a report check
    B placed as commentary count, and the reporting members do not: they are
    `newsroom_count`'s.
    """
    analysis = make_article(make_outlet("nzz", lean=20.0))
    analysis.kind = ArticleKind.PERSPECTIVE
    portrait = make_article(make_outlet("srf", lean=-1.0))
    portrait.kind = ArticleKind.REPORT
    story = _commented(analysis, portrait)

    summary = story_summary(story, None, Language.DE, SETTINGS, {"de": 10})  # type: ignore[arg-type]

    assert summary.commentary_count == 2
    assert story_card(summary).commentary_count == 2
    assert summary.newsroom_count == 1


def test_a_piece_reclassified_as_discard_leaves_the_page_and_the_count() -> None:
    """The snapshot froze the link while the piece was a perspective.

    A kind read again later can make it a discard. Read through the same rule
    as the snapshot, it drops from the page, from the card's count and from
    the coverage picture at once, instead of waiting for the next release.
    """
    bundle = make_article(make_outlet("weltwoche", lean=60.0))
    bundle.kind = ArticleKind.DISCARD
    story = _commented(bundle)

    reporting, commentary = released_sources(story)  # type: ignore[arg-type]
    summary = story_summary(story, None, Language.DE, SETTINGS, {"de": 10})  # type: ignore[arg-type]

    assert len(reporting) == 1
    assert commentary == []
    assert summary.commentary_count == 0
    assert [outlet.slug for outlet in summary.outlets] == ["republik"]
