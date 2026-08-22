"""Reading an outlet's measured ratings.

Shared rather than living in the API, because the synthesis pipeline needs the
same answer: the Stage 2 prompt is asked to write "rechts eingestufte Medien wie
die Weltwoche", and it can only do that if each extract block states which side
of the scale that outlet was measured on. Deriving the bucket in two places
would eventually let the prompt group an outlet one way while the coverage bar
beside it says another.
"""

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.models import Outlet
from unbubble_core.schemas.media import LeanSide


def lean_of(outlet: Outlet) -> float | None:
    """The outlet's measured left-right position, or None if never measured."""
    for rating in outlet.ratings:
        if rating.dimension == RatingDimension.LEFT_RIGHT:
            return rating.value
    return None


def quality_of(outlet: Outlet) -> float | None:
    """The outlet's measured quality score, or None if never measured."""
    for rating in outlet.ratings:
        if rating.dimension == RatingDimension.QUALITY:
            return rating.value
    return None


def bucket_of(outlet: Outlet, settings: Settings) -> LeanSide | None:
    """Which side of the scale an outlet sits on, or None if never measured.

    The one place the thresholds are applied.
    """
    lean = lean_of(outlet)
    if lean is None:
        return None
    if lean <= settings.lean_left_max:
        return "left"
    if lean >= settings.lean_right_min:
        return "right"
    return "centre"
