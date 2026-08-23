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
    """The case the whole feature exists for: WOZ at -79 and Blick at -14, and
    nobody else. Under the standard three-newsroom gate this never publishes,
    which suppresses precisely the blind spots the product is for."""
    assert one_sided([_outlet(-79), _outlet(-14)], SETTINGS) == "left"


def test_two_right_outlets_are_one_sided() -> None:
    assert one_sided([_outlet(59), _outlet(17)], SETTINGS) == "right"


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
