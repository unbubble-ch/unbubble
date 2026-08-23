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


def one_sided(outlets: list[Outlet], settings: Settings) -> LeanSide | None:
    """The single measured side that covered this, or None if more than one did.

    The premise of the story gate is that three newsrooms make a comparison
    worth publishing (CLAUDE.md 3.3). That is right for the ordinary case and
    backwards for the interesting one: a story carried by two left-rated titles
    and nobody else is not weak coverage, it is a **measured blind spot on one
    side of the spectrum** -- exactly what this product exists to surface. The
    standard gate suppresses precisely those, because a bubble is by definition
    where fewer newsrooms went.

    "One-sided" requires every *rated* covering outlet to sit on the same side.
    Unrated outlets do not break it -- fög measured no Italian title, so counting
    RSI as an opposing side would be an assertion the study never made -- but
    they do not establish it either: a cluster with no rated outlet at all has no
    measured side and returns None.

    Centre coverage does break it. A story the centre carried is not a story one
    wing carried alone, whatever the count.
    """
    sides = {bucket_of(outlet, settings) for outlet in outlets}
    sides.discard(None)
    if len(sides) != 1:
        return None
    side = sides.pop()
    return side if side in ("left", "right") else None
