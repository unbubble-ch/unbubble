"""The self-audit's arithmetic.

An audit tool that miscounts is worse than no audit tool: it launders a guess as
a measurement. These fix the two distinctions that are easy to get wrong and
invisible when they are.
"""

import uuid

from test_coverage import SETTINGS, make_article, make_outlet

from unbubble_api.routers.balance import _scope


class _Story:
    """The two attributes `_scope` reads, without a database."""

    def __init__(self, articles: list[object]) -> None:
        self.id = uuid.uuid4()
        self.story_articles = [type("M", (), {"article": a})() for a in articles]


def test_articles_count_per_article_and_newsrooms_collapse_syndication() -> None:
    """The same distinction every story page prints as "7 Artikel, 3 Redaktionen".

    Counting newsrooms per article would report syndicated copies as plural
    coverage, which is the illusion this product exists to expose (CLAUDE.md 1.2).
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
    (CLAUDE.md 1.3)."""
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
