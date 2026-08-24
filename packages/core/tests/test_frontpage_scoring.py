"""Relevance, balance and fit: the rules that decide what the front page shows."""

import uuid
from datetime import UTC, datetime, timedelta

from unbubble_core.config import Settings
from unbubble_core.frontpage import (
    balance_class,
    balance_shortfall,
    fits,
    prestige,
    reach,
    recency,
    relevance,
    select,
)
from unbubble_core.schemas.media import RatingRead
from unbubble_core.schemas.story import Coverage, LeanBucket, StorySummary

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
NOW = datetime(2026, 8, 23, 12, 0, tzinfo=UTC)


def _story(
    *,
    left: int = 0,
    centre: int = 0,
    right: int = 0,
    very_left: int = 0,
    very_right: int = 0,
    unrated: int = 0,
    languages: dict[str, int] | None = None,
    hours_old: float = 1.0,
    quality: list[tuple[float, str]] | None = None,
    spread: float | None = None,
    public: int = 0,
    private: int = 0,
) -> StorySummary:
    by_language = languages or {"de": max(1, left + centre + right + unrated)}
    # `quality=None` means one outlet that exists but carries no quality
    # rating -- SRF, RTS and RSI. That is a different thing from a story with no
    # outlets at all, which correctly scores zero.
    measured: list[tuple[float, str] | None] = list(quality) if quality else [None]
    outlets = []
    for entry in measured:
        ratings = (
            []
            if entry is None
            else [
                RatingRead(
                    dimension="quality",
                    value=entry[0],
                    scale=entry[1],
                    source_citation={"study": "x", "measured_title": "x", "year": 2024},
                )
            ]
        )
        outlets.append(
            {
                "id": uuid.uuid4(),
                "name": "O",
                "slug": "o",
                "url": "https://example.ch",
                "language": "de",
                "paywall_model": "free",
                "cadence": "daily",
                "newsroom": {
                    "id": uuid.uuid4(),
                    "name": "N",
                    "slug": "n",
                    "owner": {"id": uuid.uuid4(), "name": "P", "slug": "p"},
                },
                "ratings": ratings,
            }
        )
    return StorySummary(
        id=uuid.uuid4(),
        slug="s",
        status="published",
        title="T",
        article_count=left + centre + right + unrated,
        newsroom_count=left + centre + right + unrated,
        language_coverage=sorted(by_language),
        first_published_at=NOW - timedelta(hours=hours_old),
        outlets=outlets,
        coverage=Coverage(
            very_left=LeanBucket(newsrooms=very_left),
            very_right=LeanBucket(newsrooms=very_right),
            left=LeanBucket(newsrooms=left),
            centre=LeanBucket(newsrooms=centre),
            right=LeanBucket(newsrooms=right),
            unrated=LeanBucket(newsrooms=unrated),
            by_language=by_language,
            lean_spread=spread,
            public_newsrooms=public,
            private_newsrooms=private,
        ),
    )


# -- relevance -------------------------------------------------------------


def test_recency_halves_over_the_half_life() -> None:
    assert recency(NOW, now=NOW, half_life_hours=36) == 1.0
    assert abs(recency(NOW - timedelta(hours=36), now=NOW, half_life_hours=36) - 0.5) < 1e-9


def test_prestige_takes_the_best_outlet_not_the_average() -> None:
    """One deeply reported piece is what makes a story worth a click, and
    averaging lets a swarm of commodity coverage drag down a story a quality
    title also carried (CLAUDE.md 1.3)."""
    story = _story(quality=[(79.0, "mqr_0_100"), (50.0, "mqr_0_100")])
    assert abs(prestige(story, SETTINGS) - 0.79) < 1e-9


def test_prestige_normalises_across_the_two_studies() -> None:
    """5.5 of 10 is 55%, which must not rank below 50 of 100."""
    ten = _story(quality=[(5.5, "foeg_qualitaetsscore_0_10")])
    hundred = _story(quality=[(50.0, "mqr_0_100")])
    assert prestige(ten, SETTINGS) > prestige(hundred, SETTINGS)


def test_an_unrated_outlet_is_neutral_not_zero() -> None:
    """SRF, RTS and RSI carry no quality score. Scoring them zero would push the
    public broadcasters off the front page on a number nobody published."""
    assert prestige(_story(quality=None), SETTINGS) == SETTINGS.frontpage_quality_when_unrated


def test_reach_saturates() -> None:
    assert reach(_story(left=8), SETTINGS) == 1.0
    assert reach(_story(left=20), SETTINGS) == 1.0
    assert reach(_story(left=4), SETTINGS) == 0.5


def test_a_fresh_thin_story_can_outrank_an_older_broad_one_and_then_stop() -> None:
    fresh = _story(left=1, hours_old=0)
    broad = _story(left=8, hours_old=20, quality=[(79.0, "mqr_0_100")])
    assert relevance(fresh, now=NOW, settings=SETTINGS) < relevance(
        broad, now=NOW, settings=SETTINGS
    )


# -- balance ---------------------------------------------------------------


def test_balance_classes() -> None:
    assert balance_class(_story(left=2)) == "left_only"
    assert balance_class(_story(right=2)) == "right_only"
    assert balance_class(_story(left=2, right=1)) == "mixed"
    assert balance_class(_story(left=2, centre=1)) == "mixed"
    assert balance_class(_story(unrated=3)) == "unrated"


def test_volume_does_not_become_editorial_weighting() -> None:
    """The whole reason `select` round-robins. The Weltwoche publishes on all
    seven weekdays and the WOZ on one, so a pure relevance ranking fills the page
    with right-only stories -- not because they matter more but because there are
    more of them. A media-criticism product cannot let the loudest outlet set its
    agenda by volume.
    """
    left = [_story(left=2, hours_old=40) for _ in range(2)]
    right = [_story(right=2, hours_old=1) for _ in range(20)]
    chosen = select([*right, *left], limit=8, now=NOW, settings=SETTINGS)
    classes = [balance_class(s) for s in chosen]
    assert classes.count("left_only") == 2, classes
    # Despite every right story being fresher and there being ten times as many.
    assert classes.count("right_only") <= 6


def test_an_unpolarised_class_donates_its_slots() -> None:
    """Mixed and unrated are not capped against each other: neither makes a claim
    about a side, so there is no symmetry to preserve and a dry one simply gives
    its slots away."""
    chosen = select([_story(centre=2) for _ in range(6)], limit=4, now=NOW, settings=SETTINGS)
    assert len(chosen) == 4


def test_the_polarised_classes_are_not_capped_against_each_other() -> None:
    """A `min(left_only, right_only)` cap sounds even-handed and is not.

    `for_the_left` is fed by stories the centre and right both carried, and the
    centre carries a great deal; `for_the_right` needs left coverage the centre
    skipped. So capping both to the smaller suppressed left-hand content because
    of what *centrist* media chose to cover -- a story the left reported alone
    withheld for want of a right-only counterpart it has nothing to do with.

    Symmetry belongs at the section level, reached by filling both rather than by
    trimming one.
    """
    corpus = [_story(left=2) for _ in range(9)] + [_story(right=2) for _ in range(2)]
    chosen = select(corpus, limit=12, now=NOW, settings=SETTINGS)
    classes = [balance_class(s) for s in chosen]
    assert classes.count("left_only") == 9
    assert classes.count("right_only") == 2


def test_a_dry_class_donates_its_slots() -> None:
    """With nothing left-only, right-only stories are still shown. Withholding
    them would assert that one wing has blind spots and the other does not, on a
    corpus where the asymmetry is an artefact of which titles we track."""
    chosen = select([_story(right=2) for _ in range(6)], limit=4, now=NOW, settings=SETTINGS)
    assert [balance_class(s) for s in chosen].count("right_only") == 4


def test_standing_alone_is_a_separate_axis_from_politics() -> None:
    """A WOZ essay nobody else carried is *both* niche and left-only coverage.

    Making "unique" a balance class forced a choice between those two facts, and
    the choice it made emptied the left-only pool -- the pool that needs filling
    for `for_the_right` to have anything in it. Balance classes are political;
    the `unique_perspective` row is where isolation is expressed.
    """
    woz = _story(left=2).model_copy(update={"unique_perspective": True, "newsroom_count": 1})
    assert balance_class(woz) == "left_only"
    assert fits(woz, now=NOW, settings=SETTINGS)["unique_perspective"] > 0.0


def test_any_outlet_can_stand_alone() -> None:
    """Niche is a property of the article, not of the masthead. A centrist or
    public broadcaster piece that lands far from every story is eligible for the
    same row."""
    srf = _story(centre=1).model_copy(update={"unique_perspective": True, "newsroom_count": 1})
    unrated = _story(unrated=1).model_copy(update={"unique_perspective": True, "newsroom_count": 1})
    assert fits(srf, now=NOW, settings=SETTINGS)["unique_perspective"] > 0.0
    assert fits(unrated, now=NOW, settings=SETTINGS)["unique_perspective"] > 0.0
    assert balance_class(srf) == "mixed"
    assert balance_class(unrated) == "unrated"


def test_the_shortfall_reports_what_was_available() -> None:
    """ "We showed two left-only stories" and "two were all there were" are
    different facts, and only the second tells an operator whether to source
    another left-of-cut title."""
    corpus = [_story(left=2) for _ in range(9)] + [_story(right=2) for _ in range(2)]
    assert balance_shortfall(corpus)["left_only"] == 9
    assert balance_shortfall(corpus)["right_only"] == 2


# -- fit -------------------------------------------------------------------


def test_a_covered_side_can_never_be_a_blind_spot() -> None:
    """Zero is an exclusion, not a low score: a story the left did cover
    appearing under "the left is not covering this" makes the heading false."""
    assert fits(_story(left=2, right=2), now=NOW, settings=SETTINGS)["for_the_left"] == 0.0


def test_one_measured_outlet_is_not_a_blind_spot_claim() -> None:
    assert fits(_story(right=1), now=NOW, settings=SETTINGS)["for_the_left"] == 0.0


def test_two_right_outlets_alone_are_the_strongest_blind_spot() -> None:
    """The case this whole change exists for. A story two right-rated titles
    carried and nobody else is the sharpest form of "the left is not covering
    this", and it must outrank the same volume diluted by centre coverage."""
    pure = fits(_story(right=2), now=NOW, settings=SETTINGS)["for_the_left"]
    diluted = fits(_story(right=1, centre=1), now=NOW, settings=SETTINGS)["for_the_left"]
    assert pure > diluted > 0.0


def test_latest_always_scores_so_nothing_is_unplaceable() -> None:
    assert fits(_story(unrated=1, hours_old=500), now=NOW, settings=SETTINGS)["latest"] > 0.0


def test_regions_score_by_share_not_presence() -> None:
    """Presence alone made all three regional columns identical, because a big
    Swiss story is carried everywhere."""
    romandie = fits(_story(left=4, languages={"de": 1, "fr": 3}), now=NOW, settings=SETTINGS)
    assert romandie["region_fr"] > romandie["region_de"]


def test_trilingual_on_a_technicality_scores_below_a_real_spread() -> None:
    even = fits(_story(left=6, languages={"de": 2, "fr": 2, "it": 2}), now=NOW, settings=SETTINGS)
    token = fits(_story(left=6, languages={"de": 8, "fr": 1, "it": 1}), now=NOW, settings=SETTINGS)
    assert even["all_three_languages"] > token["all_three_languages"] > 0.0


def test_two_languages_is_not_all_three() -> None:
    two = fits(_story(left=4, languages={"de": 2, "fr": 2}), now=NOW, settings=SETTINGS)
    assert two["all_three_languages"] == 0.0


def test_centre_only_coverage_is_not_a_blind_spot_on_either_side() -> None:
    """Exposed by moving the lean cut to +/-15.

    Six of the eight rated titles are now centre, so most stories are
    centre-only -- and centre-only used to satisfy "the left is not covering
    this" *and* "the right is not covering this" simultaneously. Both sections
    filled with the same stories under opposite captions, when the honest
    description was "only centrist outlets covered this".
    """
    scores = fits(_story(centre=4), now=NOW, settings=SETTINGS)
    assert scores["for_the_left"] == 0.0
    assert scores["for_the_right"] == 0.0


def test_a_blind_spot_asks_about_a_whole_side_not_only_its_extreme() -> None:
    """Both bands of a side count, and that is what keeps the heading honest.

    The rule used to be "the other side must be at least as present as the
    centre", which existed to stop the section filling with broadly-covered
    international stories. The five display bands buy the same honesty more
    directly and less bluntly (CLAUDE.md 1.4): Blick sits in the `left` band
    rather than the centre, so a story Blick carried can no longer be captioned
    "the left is not covering this" at all -- which is the objection a reader
    actually raises, and they raise it from the byline list.

    Measured over 234 stories, the candidate rules gave 77 / 36 / 19 qualifying
    stories. This is the middle one.
    """
    # Centre-dominated with one very-right title: a blind spot again, because
    # nothing on the left covered it and the reader genuinely would not have seen it.
    centre_heavy = fits(_story(very_right=1, centre=4), now=NOW, settings=SETTINGS)
    assert centre_heavy["for_the_left"] > 0.0

    # But one moderate-left newsroom kills the claim outright, whatever else is there.
    with_blick = fits(_story(very_right=1, centre=4, left=1), now=NOW, settings=SETTINGS)
    assert with_blick["for_the_left"] == 0.0, "Blick in the byline list disproves the heading"

    # And the extreme band does too, which was always the case.
    with_woz = fits(_story(very_right=1, centre=4, very_left=1), now=NOW, settings=SETTINGS)
    assert with_woz["for_the_left"] == 0.0


def test_loudness_still_counts_the_other_side_over_both_its_bands() -> None:
    two_sided = fits(_story(right=1, very_right=1), now=NOW, settings=SETTINGS)
    one_sided = fits(_story(very_right=1), now=NOW, settings=SETTINGS)
    assert two_sided["for_the_left"] > one_sided["for_the_left"]


def test_loudness_counts_the_other_side_not_the_centre() -> None:
    """Otherwise one right-rated title beside three centrist ones outranks a
    story two right-rated titles carried between them -- which inverts what the
    section is about."""
    two_right = fits(_story(right=2), now=NOW, settings=SETTINGS)["for_the_left"]
    one_right_plus_centre = fits(_story(right=1, centre=3), now=NOW, settings=SETTINGS)[
        "for_the_left"
    ]
    assert two_right > one_right_plus_centre


def test_a_single_source_story_is_a_blind_spot_on_the_other_side() -> None:
    """The contradiction this fixes, stated directly.

    Single-source stories exist to surface what one side reported alone. They have
    one covering newsroom by definition, so a floor of two rated newsrooms
    excluded every one of them from `for_the_right` -- the only section built to
    show them. The floor guards against *inferring* a blind spot from one data
    point; here nothing is inferred, because the pipeline promoted the story
    precisely on the observation that exactly one newsroom covered it.
    """
    lone = _story(left=2)  # one newsroom, left-rated
    lone = lone.model_copy(update={"unique_perspective": True, "newsroom_count": 1})
    assert fits(lone, now=NOW, settings=SETTINGS)["for_the_right"] > 0.0


def test_the_floor_still_applies_to_ordinary_stories() -> None:
    """The exception is for observed single-source coverage, not a general
    relaxation: one left newsroom beside no one else, on a story the pipeline did
    not mark as single-source, is still too thin to claim a blind spot from."""
    thin = _story(left=1)
    assert fits(thin, now=NOW, settings=SETTINGS)["for_the_right"] == 0.0


def test_a_rated_single_source_story_prefers_the_blind_spot_row() -> None:
    """`unique_perspective` is scored moderately on purpose. At 1.0 every
    single-source story would pile into it and leave the blind-spot row empty,
    when "the right is not covering this" says considerably more about a WOZ piece
    than "nobody else covered it" does."""
    woz = _story(left=2).model_copy(update={"unique_perspective": True, "newsroom_count": 1})
    scores = fits(woz, now=NOW, settings=SETTINGS)
    assert scores["for_the_right"] > scores["unique_perspective"] > 0.0


def test_an_unrated_single_source_story_lands_in_the_unique_row() -> None:
    """Republik has no fög position, so it scores zero for every blind spot. Without
    this row it wins no section at all: every other one weights reach, and a
    single-source story has one newsroom."""
    republik = _story(unrated=1).model_copy(
        update={"unique_perspective": True, "newsroom_count": 1}
    )
    scores = fits(republik, now=NOW, settings=SETTINGS)
    assert scores["for_the_left"] == 0.0
    assert scores["for_the_right"] == 0.0
    assert scores["unique_perspective"] > scores["top"]
