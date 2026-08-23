"""The lower gate for one-sided coverage, and what must not open it."""

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.models import Outlet, OutletRating
from unbubble_core.ratings import one_sided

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

    This test used to assert that one rated outlet plus one unrated one *was*
    one-sided. That was wrong, and the live run showed how wrong: it promoted 53
    football-transfer stories carried by Blick and watson as left-only findings.
    The half worth keeping -- unrated coverage does not veto a real finding -- is
    asserted below with two rated outlets, which is what the claim needs.
    """
    assert one_sided([_outlet(-79), _outlet(None)], SETTINGS) is None
    assert one_sided([_outlet(None), _outlet(None)], SETTINGS) is None


def test_an_empty_cluster_has_no_side() -> None:
    assert one_sided([], SETTINGS) is None


def test_one_rated_outlet_plus_an_unrated_one_is_not_one_sided() -> None:
    """The failure the live run exposed.

    Blick is rated left and watson is rated by nobody, so a story those two
    carried satisfied "every rated outlet agrees" on a sample of one. The gate
    promoted 53 such stories, almost all football transfers, each labelled a
    left-only story. Two mainstream free outlets covering a transfer rumour is
    not a blind spot on the left.
    """
    assert one_sided([_outlet(-14), _outlet(None)], SETTINGS) is None


def test_two_rated_on_one_side_plus_an_unrated_one_still_counts() -> None:
    """The rule tightens what establishes a side, not what breaks it: fög
    measured no Italian title, so RSI must still not veto a real finding."""
    assert one_sided([_outlet(-79), _outlet(-20), _outlet(None)], SETTINGS) == "left"


def test_one_newsroom_publishing_repeatedly_is_still_one_newsroom() -> None:
    """The bug the live run actually had, which the tests above all missed
    because they pass distinct outlets.

    The gate hands this function one outlet per *article*, so Blick publishing
    three pieces arrived as three left-rated outlets and cleared the two-rated
    bar on its own. Fourteen football-transfer stories were promoted as left-only
    findings on the strength of one masthead filing repeatedly.
    """
    blick = _outlet(-14)
    assert one_sided([blick, blick, blick, _outlet(None)], SETTINGS) is None


def test_two_distinct_newsrooms_on_a_side_still_pass() -> None:
    assert one_sided([_outlet(-79), _outlet(-20), _outlet(-20)], SETTINGS) == "left"
