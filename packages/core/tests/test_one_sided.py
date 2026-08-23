"""The lower gate for one-sided coverage, and what must not open it."""

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.models import Outlet, OutletRating
from unbubble_core.ratings import (
    one_sided,
    one_sided_floor,
    rated_on_side,
    sole_voice_sides,
    title_head,
)

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]


def _outlet(value: float | None) -> Outlet:
    outlet = Outlet(slug="x", name="X")
    outlet.ratings = (
        []
        if value is None
        else [
            OutletRating(
                dimension=RatingDimension.LEFT_RIGHT,
                value=value,
                scale="foeg_-100_100",
                source_citation={"study": "fög"},
            )
        ]
    )
    return outlet


def test_two_left_outlets_are_one_sided() -> None:
    """The case the whole feature exists for: two left-rated titles and nobody
    else. Under the standard three-newsroom gate this never publishes, which
    suppresses precisely the blind spots the product is for."""
    assert one_sided([_outlet(-79), _outlet(-20)], SETTINGS) == "left"


def test_two_right_outlets_are_one_sided() -> None:
    """Weltwoche +59 and nzz.ch +17, which is the one pair the tracked corpus
    can actually produce under the current cut."""
    assert one_sided([_outlet(59), _outlet(17)], SETTINGS) == "right"


def test_the_cut_decides_who_counts_as_a_side() -> None:
    """The thresholds are a presentation choice, and moving them moves this.

    At +/-15, blick.ch at -14 is centre, so a story carried by Blick and the WOZ
    is no longer one-sided -- it is a left title and a centre one. Pinned because
    it is the whole practical consequence of the cut: of the titles we track only
    the WOZ is left of it, so no left-only story can exist until a second is
    tracked, and the section that shows them stays honestly empty.
    """
    assert one_sided([_outlet(-79), _outlet(-14)], SETTINGS) is None


def test_the_centre_breaks_it() -> None:
    """A story the centre carried is not a story one wing carried alone,
    whatever the count. Otherwise the lower gate becomes a general-purpose
    relaxation of the story gate, which is not what was agreed."""
    assert one_sided([_outlet(-79), _outlet(-14), _outlet(-1)], SETTINGS) is None


def test_both_sides_break_it() -> None:
    assert one_sided([_outlet(-79), _outlet(59)], SETTINGS) is None


def test_unrated_outlets_neither_break_nor_establish_it() -> None:
    """fög measured no Italian-language title, so treating RSI as an opposing
    side would assert something the study never said. But an unrated outlet
    cannot establish a side either -- a cluster with nothing rated in it has no
    measured position, and the lower gate must not open on an absence of data.
    """
    assert one_sided([_outlet(-79), _outlet(None)], SETTINGS) == "left"
    assert one_sided([_outlet(None), _outlet(None)], SETTINGS) is None


def test_an_empty_cluster_has_no_side() -> None:
    assert one_sided([], SETTINGS) is None


def test_how_many_are_on_the_side_is_a_separate_question() -> None:
    """`one_sided` answers "do all rated outlets agree", and nothing more.

    It used to also enforce "and there are at least two of them", which made it
    impossible to express the case that matters here: WOZ is the only tracked
    title left of the cut, so an unconditional two is not a quality bar but a
    standing exclusion of the whole left of the spectrum. Splitting the two
    questions is what lets the floor adapt to how many titles a side actually
    has.
    """
    woz_and_rsi = [_outlet(-79), _outlet(None)]
    assert one_sided(woz_and_rsi, SETTINGS) == "left"
    assert rated_on_side(woz_and_rsi, "left", SETTINGS) == 1


def test_the_floor_falls_to_what_a_side_actually_has() -> None:
    """Two where two exist, one where only one does -- and self-correcting: track
    a second left-of-cut title and the floor returns to two on its own."""
    assert one_sided_floor(2, SETTINGS) == 2
    assert one_sided_floor(5, SETTINGS) == 2
    assert one_sided_floor(1, SETTINGS) == 1


def test_the_floor_never_reaches_zero() -> None:
    """A side we track nothing on must not admit stories on an empty set."""
    assert one_sided_floor(0, SETTINGS) == 1


def test_one_rated_outlet_is_still_short_where_a_side_has_two() -> None:
    """The blick+watson failure, restated against the functions that now decide
    it. Blick rated left and watson rated by nobody satisfied "every rated outlet
    agrees" on a sample of one, and 53 football-transfer stories were promoted as
    left-only findings. Where a side has two tracked titles, one is not enough.
    """
    pair = [_outlet(-20), _outlet(None)]
    assert one_sided(pair, SETTINGS) == "left"
    assert rated_on_side(pair, "left", SETTINGS) < one_sided_floor(2, SETTINGS)


def test_one_newsroom_publishing_repeatedly_is_still_one_newsroom() -> None:
    """The bug the live run actually had, which every test above missed because
    they all pass distinct outlets.

    The gate hands these functions one outlet per *article*, so Blick publishing
    three pieces arrived as three left-rated outlets and cleared a two-newsroom
    bar on its own. Fourteen football-transfer stories were promoted as left-only
    findings on the strength of one masthead filing repeatedly.
    """
    blick = _outlet(-20)
    assert rated_on_side([blick, blick, blick], "left", SETTINGS) == 1


def test_two_distinct_newsrooms_on_a_side_count_as_two() -> None:
    assert rated_on_side([_outlet(-79), _outlet(-20)], "left", SETTINGS) == 2


# -- recurring columns -----------------------------------------------------


def test_a_standing_column_is_recognised_by_its_head() -> None:
    """Swiss papers name standing columns before the colon, so the head repeats
    while the tail changes. Detectable without a per-outlet list of column names,
    which would rot the moment a paper renamed one."""
    assert title_head("Auf allen Kanälen: Was heisst «liberal»?") == "auf allen kanälen"
    assert title_head("Politour") == "politour"
    assert title_head("Kommentar: Ära der Einigkeit") == "kommentar"


def test_two_pieces_of_one_column_share_a_head() -> None:
    assert title_head("Interessante Welt: Die Taube der Tauben") == title_head(
        "Interessante Welt: Auf dem Trockenen"
    )


def test_two_real_articles_do_not() -> None:
    assert title_head("Motorradunfall in Ramsen") != title_head("Tesla bringt Elektro-LKW")


def test_the_head_is_normalised() -> None:
    """Whitespace and case cannot be trusted from a scraped headline, and a head
    that differs only in spacing would read as two different columns."""
    assert title_head("  Diese   Woche : x") == title_head("diese woche: y")


# -- sides carried by a single newsroom ------------------------------------


def test_a_side_with_one_tracked_newsroom_is_a_sole_voice() -> None:
    """The current corpus: the WOZ is alone left of the cut, nzz.ch and the
    Weltwoche share the right. So the left gets the singleton-cluster and
    lowered-floor treatment and the right does not."""
    tracked = [_outlet(-80), _outlet(20), _outlet(56), _outlet(-12), _outlet(None)]
    assert sole_voice_sides(tracked, SETTINGS) == {"left"}


def test_adding_a_second_title_cancels_it() -> None:
    """The exception has to switch itself off, or it becomes permanent special
    treatment for one masthead rather than a consequence of how thin a side is."""
    tracked = [_outlet(-80), _outlet(-33), _outlet(20), _outlet(56)]
    assert sole_voice_sides(tracked, SETTINGS) == set()


def test_a_side_with_nothing_tracked_is_not_a_sole_voice() -> None:
    """Zero is not one. A side we track nothing on must not admit singletons on
    an empty set."""
    assert sole_voice_sides([_outlet(20), _outlet(56)], SETTINGS) == set()


def test_one_newsroom_with_several_titles_counts_once() -> None:
    """Counted by newsroom, like everything else in the gate: two mastheads off
    one desk are not two voices."""
    shared = _outlet(-80)
    assert sole_voice_sides([shared, shared, _outlet(20), _outlet(56)], SETTINGS) == {"left"}
