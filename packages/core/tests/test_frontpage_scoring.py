"""Relevance, balance and fit: the rules that decide what the front page shows."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from unbubble_core.config import Settings
from unbubble_core.frontpage import (
    active_at,
    balance_class,
    balance_shortfall,
    commentary_lift,
    fits,
    prestige,
    reach,
    recency,
    relevance,
    select,
)
from unbubble_core.schemas.story import Coverage, LeanBucket, StorySummary
from unbubble_core.testing import outlet_payload, rating_payload

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
NOW = datetime(2026, 8, 23, 12, 0, tzinfo=UTC)


def _story(
    *,
    left: int = 0,
    centre: int = 0,
    right: int = 0,
    unrated: int = 0,
    languages: dict[str, int] | None = None,
    hours_old: float = 1.0,
    active_hours_old: float | None = None,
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
    # Unless a test says otherwise, the coverage is as old as the story.
    active_hours = hours_old if active_hours_old is None else active_hours_old
    outlets = []
    for entry in measured:
        ratings = [] if entry is None else [rating_payload("quality", entry[0], entry[1])]
        outlets.append(outlet_payload(SETTINGS, ratings=ratings))
    return StorySummary(
        id=uuid.uuid4(),
        slug="s",
        status="published",
        title="T",
        article_count=left + centre + right + unrated,
        newsroom_count=left + centre + right + unrated,
        language_coverage=sorted(by_language),
        first_published_at=NOW - timedelta(hours=hours_old),
        active_at=NOW - timedelta(hours=active_hours),
        outlets=outlets,
        coverage=Coverage(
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
    title also carried (docs/product.md 1.3)."""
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
    """Six classes, because `mixed` hid the tilt it was meant to prevent.

    Collapsing centre+right, centre+left and all-three into one bucket made them
    interchangeable to the selector. Measured over 166 published stories on
    2026-08-25 that bucket held 115 of them -- 100 of which were centre+right --
    so "balance across classes" balanced 18 left-only against a pool that was
    overwhelmingly right-bearing, and the page came out 60 to 20.
    """
    assert balance_class(_story(left=2)) == "left_only"
    assert balance_class(_story(right=2)) == "right_only"
    assert balance_class(_story(centre=2)) == "centre_only"
    assert balance_class(_story()) == "unrated"
    # Both sides present is neutral however the centre falls, so it is one class.
    assert balance_class(_story(left=2, right=1)) == "all_sides"
    assert balance_class(_story(left=2, right=1, centre=3)) == "all_sides"
    # The two that used to be indistinguishable, and are the whole point.
    assert balance_class(_story(left=2, centre=1)) == "left_lean"
    assert balance_class(_story(right=2, centre=1)) == "right_lean"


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
    assert balance_class(srf) == "centre_only"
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


def test_the_other_side_must_be_at_least_as_present_as_the_centre() -> None:
    """A centre-dominated story is not a blind spot on either wing.

    This used to pass at right=1, centre=2, and that shape is what filled the
    section with broadly-covered international stories captioned "the left is
    not covering this" above a byline list naming eight rated newsrooms. At the
    +/-15 cut, five of eight rated titles are centre, so 77 stories qualified and
    41 published on a claim a reader falsifies in one glance.

    The rule is the weakest one that still states something true: the side making
    the claim has to be at least as present as the centre.
    """
    outnumbered = fits(_story(right=1, centre=2), now=NOW, settings=SETTINGS)
    assert outnumbered["for_the_left"] == 0.0, "centre-dominated is not a blind spot"

    level = fits(_story(right=2, centre=2), now=NOW, settings=SETTINGS)
    assert level["for_the_left"] > 0.0, "as present as the centre is enough"

    dominant = fits(_story(right=3, centre=1), now=NOW, settings=SETTINGS)
    assert dominant["for_the_left"] > level["for_the_left"], (
        "and louder one-sided coverage still ranks higher"
    )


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


# -- freshness and the daily seed --------------------------------------------
#
# Owner's decision 2026-09-02: the page holds ~25-30 stories instead of 133,
# and stories compete only while young (72h, 7 days for the scarce sections).
# A day-seeded jitter rotates comparable candidates between days.
#
# The one-facet-per-day rotation from that same decision was reverted on
# 2026-09-10: a section that only appeared one day in three hid stories that
# fit it perfectly (a French- or Italian-only story landed in `latest` on any
# day the language facet was not picked), and the owner wants the page's own
# structure to never change. Every facet is active every day now, which is
# why the page grew to ~42 stories (`FRONTPAGE_STORY_CAP`), after `public_only`
# was dropped on 2026-09-10: four candidates existed corpus-wide for a cap of
# four, so the row could never fill.


def test_page_blocks_cover_every_section_exactly_once() -> None:
    """The methodology page tells the reader how many blocks the front page
    has, and that number is `len(PAGE_BLOCKS)`. A section added to `SECTIONS`
    without a home here would be rendered but uncounted -- or counted and
    never rendered, which is how the figure came to say seven blocks over a
    six-block page."""
    from unbubble_core.frontpage import PAGE_BLOCKS, SECTIONS

    flat = [section for block in PAGE_BLOCKS for section in block]
    assert len(flat) == len(set(flat)), "a section appears in two blocks"
    assert sorted(flat) == sorted(SECTIONS)


def test_active_sections_always_carry_the_skeleton() -> None:
    from unbubble_core.frontpage import SKELETON, active_sections

    assert set(SKELETON) <= set(active_sections())


def test_active_sections_include_every_facet_every_day() -> None:
    """No more rotation: every facet section is active at once, always."""
    from unbubble_core.frontpage import FACETS, active_sections

    active = set(active_sections())
    for facet in FACETS:
        assert set(facet) <= active


def test_active_sections_keep_reading_order() -> None:
    from unbubble_core.frontpage import SECTIONS, active_sections

    active = active_sections()
    assert list(active) == [name for name in SECTIONS if name in set(active)]
    # Nothing is left out: with no rotation, "active" is simply everything.
    assert set(active) == set(SECTIONS)


def test_daily_jitter_is_deterministic_within_a_day_and_moves_between_days() -> None:
    from datetime import date

    from unbubble_core.frontpage import daily_jitter

    story = uuid.UUID("00000000-0000-0000-0000-000000000001")
    today = date(2026, 9, 2)
    tomorrow = date(2026, 9, 3)
    # Pinned rather than compared with itself. Calling a pure function twice and
    # asserting the results match proves nothing about the property that
    # actually matters, which is that the value is the same in every *process*:
    # `hash()` is salted per interpreter, so a switch to it would reshuffle the
    # front page on every API restart instead of once a day, and a
    # self-comparison would still pass.
    assert daily_jitter(story, today) == pytest.approx(0.061413965552504855)
    assert daily_jitter(story, tomorrow) == pytest.approx(0.7139845334886905)
    assert 0.0 <= daily_jitter(story, today) < 1.0


def test_select_is_reproducible_within_a_day() -> None:
    """The jitter is a rotation, not randomness: two identical requests on the
    same day must produce the identical page."""
    from unbubble_core.frontpage import select as _select

    stories = [_story(centre=3, hours_old=float(h)) for h in range(1, 20)]
    first = _select(stories, limit=8, now=NOW, settings=SETTINGS)
    second = _select(stories, limit=8, now=NOW, settings=SETTINGS)
    assert [s.id for s in first] == [s.id for s in second]


def test_the_daily_seed_changes_the_page_between_days() -> None:
    """Among many near-equal candidates, a different subset must win on a
    different day -- that is the whole point of the seed."""
    from unbubble_core.frontpage import select as _select

    stories = [_story(centre=3, hours_old=5.0) for _ in range(40)]
    today = _select(stories, limit=8, now=NOW, settings=SETTINGS)
    tomorrow = _select(stories, limit=8, now=NOW + timedelta(days=1), settings=SETTINGS)
    # Ages differ by a day between the calls, but all candidates age equally,
    # so any change in the chosen set is the seed's doing.
    assert {s.id for s in today} != {s.id for s in tomorrow}


def test_fresh_pool_drops_the_old_whatever_section_they_would_fill() -> None:
    """Taken from production, 2026-12-10.

    Old blind spots used to pass the window, which put them into the
    round-robin. The right-only class had no story from the last three days
    and filled its whole turn from the archive: eight of 44 places, 13 to 69
    days old, three of them seated in the regional rows. An old story reaches
    the page through `floor_shortfall` or not at all (docs/decisions/0037).
    """
    from unbubble_core.frontpage import fresh_pool

    fresh = [_story(centre=3, hours_old=float(h + 1)) for h in range(SETTINGS.frontpage_min_pool)]
    stale = _story(centre=3, hours_old=200.0)
    old_blind_spot = _story(right=2, hours_old=100.0)
    old_voice = _story(unrated=1, hours_old=120.0).model_copy(update={"unique_perspective": True})
    old_debate = _story(left=1, right=1, centre=1, hours_old=240.0).model_copy(
        update={"kind": "debate"}
    )
    kept = fresh_pool(
        [*fresh, stale, old_blind_spot, old_voice, old_debate], now=NOW, settings=SETTINGS
    )
    assert {s.id for s in kept} == {s.id for s in fresh}


def test_a_floor_takes_this_week_s_blind_spot_before_an_older_one() -> None:
    """The newer example of a heading is the better one, when there is one."""
    from unbubble_core.frontpage import floor_shortfall

    fresh = _story(right=2, centre=1, hours_old=20.0)
    old = _story(right=2, hours_old=400.0)

    extras = floor_shortfall(
        [],
        ([fresh], [fresh, old]),
        floors={"for_the_left": 1},
        taken=set(),
        now=NOW,
        settings=SETTINGS,
    )

    assert [s.id for s in extras] == [fresh.id]


def test_a_floor_falls_back_to_an_older_story_rather_than_an_empty_row() -> None:
    """A WOZ essay from five days ago is still the only voice on its subject,
    and a blind spot does not stop being one after a week. What keeps the
    scarce rows alive between Thursdays is the second ring."""
    from unbubble_core.frontpage import floor_shortfall

    fresh = _story(right=2, centre=1, hours_old=20.0)
    old = _story(right=2, hours_old=400.0)
    voice = _story(unrated=1, hours_old=120.0).model_copy(update={"unique_perspective": True})
    debate = _story(left=1, right=1, centre=1, hours_old=240.0).model_copy(
        update={"kind": "debate"}
    )
    within_reach = [fresh, old, voice, debate]

    extras = floor_shortfall(
        [],
        ([fresh], within_reach),
        floors={"for_the_left": 2, "unique_perspective": 1, "opinions": 1},
        taken=set(),
        now=NOW,
        settings=SETTINGS,
    )

    assert [s.id for s in extras] == [fresh.id, old.id, voice.id, debate.id]


def test_a_floor_counts_only_what_can_still_be_seated() -> None:
    """Taken from the production copy, 2026-12-10.

    Two stories on the page qualified for «the left is not covering this», so
    the floor of two read as met. Both were shown in a subject's row, which
    takes them out of the sections, and the blind-spot row rendered empty
    while 22 more candidates from that week waited.
    """
    from unbubble_core.frontpage import floor_shortfall

    in_subject_row = [_story(right=2, centre=1, hours_old=10.0) for _ in range(2)]
    waiting = [_story(right=2, centre=1, hours_old=30.0) for _ in range(3)]

    extras = floor_shortfall(
        [],
        ([*in_subject_row, *waiting],),
        floors={"for_the_left": 2},
        taken={s.id for s in in_subject_row},
        now=NOW,
        settings=SETTINGS,
    )

    assert len(extras) == 2
    assert {s.id for s in extras} <= {s.id for s in waiting}


def test_a_met_floor_adds_nothing_and_a_floor_never_admits_a_false_example() -> None:
    from unbubble_core.frontpage import floor_shortfall

    seated = [_story(right=2, centre=1, hours_old=10.0) for _ in range(2)]
    not_a_blind_spot = _story(left=1, right=2, centre=1, hours_old=5.0)

    assert not floor_shortfall(
        seated,
        ([*seated, not_a_blind_spot],),
        floors={"for_the_left": 2},
        taken={s.id for s in seated},
        now=NOW,
        settings=SETTINGS,
    )
    assert not floor_shortfall(
        [],
        ([not_a_blind_spot],),
        floors={"for_the_left": 2},
        taken=set(),
        now=NOW,
        settings=SETTINGS,
    )


def test_fresh_pool_falls_back_to_the_newest_rather_than_empty() -> None:
    """A pipeline outage degrades to slightly older news, never to a blank
    page. The newest stale stories fill up to the floor, newest first."""
    from unbubble_core.frontpage import fresh_pool

    stale = [_story(centre=3, hours_old=100.0 + 10 * h) for h in range(40)]
    kept = fresh_pool(stale, now=NOW, settings=SETTINGS)
    assert len(kept) == SETTINGS.frontpage_min_pool
    ages = [(NOW - s.first_published_at).total_seconds() for s in kept if s.first_published_at]
    assert ages == sorted(ages)


def test_a_scarce_story_leaves_the_page_after_the_outer_limit() -> None:
    """Taken from production, 2026-12-10.

    With no limit the page showed blind spots 38 to 52 days old and a debate of
    74 days under that morning's date. Past `frontpage_scarce_max_age_days`
    nothing reaches the page, whatever section it would have filled
    (docs/decisions/0036).
    """
    from unbubble_core.frontpage import within_reach

    limit_hours = SETTINGS.frontpage_scarce_max_age_days * 24.0
    fresh = [_story(centre=3, hours_old=float(h + 1)) for h in range(SETTINGS.frontpage_min_pool)]
    inside = _story(right=2, hours_old=limit_hours - 1.0)
    outside = _story(right=2, hours_old=limit_hours + 1.0)

    reachable = {s.id for s in within_reach([*fresh, inside, outside], now=NOW, settings=SETTINGS)}

    assert inside.id in reachable
    assert outside.id not in reachable


def test_the_outer_limit_never_empties_the_page() -> None:
    """An outage longer than the limit degrades to old news, not to no news."""
    from unbubble_core.frontpage import within_reach

    limit_hours = SETTINGS.frontpage_scarce_max_age_days * 24.0
    stale = [_story(centre=3, hours_old=limit_hours + float(h + 1)) for h in range(40)]

    reachable = within_reach(stale, now=NOW, settings=SETTINGS)

    assert len(reachable) == SETTINGS.frontpage_min_pool
    assert {s.id for s in reachable} == {s.id for s in stale[: SETTINGS.frontpage_min_pool]}


def test_the_general_window_still_retires_an_ordinary_story() -> None:
    """The exemption is for scarce stories only. Without this the page fills
    with month-old centre coverage and reads as abandoned, which is the
    failure `fresh_pool` was written against."""
    from unbubble_core.frontpage import fresh_pool

    fresh = [_story(centre=3, hours_old=float(h + 1)) for h in range(SETTINGS.frontpage_min_pool)]
    ancient = _story(centre=3, hours_old=SETTINGS.frontpage_max_age_hours + 24.0)
    kept = fresh_pool([*fresh, ancient], now=NOW, settings=SETTINGS)
    assert ancient.id not in {s.id for s in kept}


def test_a_stalled_lean_gate_fills_the_page_rather_than_starving_it() -> None:
    """The lean ratio shapes composition while supply lasts. On a lopsided
    fresh pool it used to stall the round-robin with most of the budget
    unspent -- a ten-story front page enforcing balance by emptiness. Once the
    balanced pass has taken all it may, the rest fills openly and the balance
    footer reports the tilt."""
    corpus = [_story(right=2, centre=1) for _ in range(10)] + [_story(left=2)]
    chosen = select(corpus, limit=8, now=NOW, settings=SETTINGS)
    assert len(chosen) == 8
    # The balanced pass still leads: the scarce side's story is always shown.
    assert any(balance_class(s) == "left_only" for s in chosen)


def test_selection_guarantees_a_fresh_share_without_displacing_scarce_stories() -> None:
    """Durable reach and quality must not make a healthy page look abandoned.

    Old broad stories deliberately outrank fresh narrow ones on raw relevance.
    The freshness floor replaces generic old entries while retaining the old
    blind spots whose longer cadence is intentional.
    """
    old_broad = [_story(centre=8, hours_old=48, quality=[(79.0, "mqr_0_100")]) for _ in range(20)]
    old_blind_spots = [_story(right=2, hours_old=72) for _ in range(2)]
    fresh = [_story(centre=1, hours_old=float(hour)) for hour in range(1, 11)]

    chosen = select(
        [*old_broad, *old_blind_spots, *fresh],
        limit=16,
        now=NOW,
        settings=SETTINGS,
    )

    cutoff = NOW - timedelta(hours=SETTINGS.frontpage_fresh_max_age_hours)
    assert sum(bool(s.first_published_at and s.first_published_at >= cutoff) for s in chosen) >= 10
    assert {s.id for s in old_blind_spots} <= {s.id for s in chosen}


def test_a_debate_has_one_home_and_the_catch_all() -> None:
    """«Meinungen im Vergleich» holds debate stories only, and a debate lands
    nowhere else: every other heading is a claim about event coverage that a
    set of opinion pieces does not have (docs/decisions/0012)."""
    debate = _story(left=1, right=1, centre=1).model_copy(update={"kind": "debate"})
    scores = fits(debate, now=NOW, settings=SETTINGS)
    assert scores["opinions"] == 1.0
    assert scores["latest"] > 0.0
    assert all(
        score == 0.0 for key, score in scores.items() if key not in ("opinions", "latest")
    ), scores

    event = _story(left=1, right=1, centre=1)
    assert fits(event, now=NOW, settings=SETTINGS)["opinions"] == 0.0


def _members(*hours_and_newsrooms: tuple[float, uuid.UUID]) -> list[tuple[datetime, uuid.UUID]]:
    return [(NOW - timedelta(hours=hours), newsroom) for hours, newsroom in hours_and_newsrooms]


def test_a_story_is_as_fresh_as_its_third_newest_newsroom() -> None:
    """Three newsrooms writing today make a four-day-old story today's news."""
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    born = NOW - timedelta(hours=100)
    members = _members((100, a), (99, b), (98, c), (97, d), (5, a), (4, b), (3, c))
    assert active_at(born, members, newsrooms=3) == NOW - timedelta(hours=5)


def test_one_straggler_does_not_revive_a_story() -> None:
    """A single late follow-up is not renewed coverage."""
    a, b, c = (uuid.uuid4() for _ in range(3))
    born = NOW - timedelta(hours=100)
    members = _members((100, a), (99, b), (98, c), (1, a))
    # a now counts at 1h, so the third-newest newsroom is b, still at 99h.
    assert active_at(born, members, newsrooms=3) == NOW - timedelta(hours=99)


def test_a_newsroom_counts_once_however_much_it_publishes() -> None:
    """Blick filing six updates is one newsroom, not six."""
    a, b = uuid.uuid4(), uuid.uuid4()
    born = NOW - timedelta(hours=100)
    members = _members((100, a), (99, b), *((float(h), a) for h in range(1, 7)))
    assert active_at(born, members, newsrooms=3) == born


def test_activity_never_predates_first_publication() -> None:
    """A back-issue that joined late cannot make the story older than it is."""
    a, b, c = (uuid.uuid4() for _ in range(3))
    born = NOW - timedelta(hours=10)
    members = _members((200, a), (190, b), (180, c))
    assert active_at(born, members, newsrooms=3) == born


def test_an_undated_article_is_ignored() -> None:
    a, b, c = (uuid.uuid4() for _ in range(3))
    born = NOW - timedelta(hours=50)
    members = [*_members((5, a), (4, b)), (None, c)]
    assert active_at(born, members, newsrooms=3) == born


def test_fresh_pool_keeps_an_old_story_that_is_still_being_covered() -> None:
    """The White House press ban aged off at 72 hours while two thirds of its
    coverage was still to come (docs/decisions/0017)."""
    from unbubble_core.frontpage import fresh_pool

    fresh = [_story(centre=3, hours_old=float(h + 1)) for h in range(SETTINGS.frontpage_min_pool)]
    growing = _story(centre=8, hours_old=110.0, active_hours_old=6.0)
    finished = _story(centre=8, hours_old=110.0)
    kept = {s.id for s in fresh_pool([*fresh, growing, finished], now=NOW, settings=SETTINGS)}
    assert growing.id in kept
    assert finished.id not in kept


def test_recency_follows_the_coverage_not_the_founding_article() -> None:
    growing = _story(centre=5, hours_old=96.0, active_hours_old=4.0)
    finished = _story(centre=5, hours_old=96.0)
    assert relevance(growing, now=NOW, settings=SETTINGS) > relevance(
        finished, now=NOW, settings=SETTINGS
    )


# -- commentary lift (docs/decisions/0029) ----------------------------------


def test_commentary_lifts_by_presence_not_by_count() -> None:
    """One piece labelled «Einordnung» earns the lift, and ten earn no more.

    The count grows with the story's size, which `reach` already pays for.
    """
    settings = Settings(_env_file=None, frontpage_commentary_lift=0.15)  # type: ignore[call-arg]
    bare = _story(centre=4)
    one = _story(centre=4).model_copy(update={"commentary_count": 1})
    many = _story(centre=4).model_copy(update={"commentary_count": 10})

    assert commentary_lift(bare, settings) == 1.0
    assert commentary_lift(one, settings) == pytest.approx(1.15)
    assert commentary_lift(many, settings) == commentary_lift(one, settings)


def test_a_negative_lift_fails_at_startup() -> None:
    """A negative weight would push the stories unbubble most wants read down."""
    with pytest.raises(ValueError, match="frontpage_commentary_lift"):
        Settings(_env_file=None, frontpage_commentary_lift=-0.1)  # type: ignore[call-arg]
