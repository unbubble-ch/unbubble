"""Computing what a story's coverage looks like.

unbubble's front page cannot be a wall of photographs -- we store headlines,
teasers and links, not images. What we have instead, and no newspaper front
page does, is the shape of the coverage: which political positions, which
language regions, public broadcaster or private publisher. That is the visual.

Every number here is derived from ``outlet_rating`` and ``owner``, so anything
displayed is traceable to a citation or to ownership research.
"""

from collections import defaultdict
from collections.abc import Mapping

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.models import Article, Outlet
from unbubble_core.schemas import Coverage, LeanBucket, OutletRead
from unbubble_core.schemas.media import LeanSide
from unbubble_core.sources import group_sources

#: The public broadcaster. Its owner slug is stable reference data.
PUBLIC_OWNER_SLUG = "srg-ssr"


def lean_of(outlet: Outlet) -> float | None:
    """The outlet's measured left-right position, or None if never measured."""
    for rating in outlet.ratings:
        if rating.dimension == RatingDimension.LEFT_RIGHT:
            return rating.value
    return None


def bucket_of(outlet: Outlet, settings: Settings) -> LeanSide | None:
    """Which side of the scale an outlet sits on, or None if never measured.

    The one place the thresholds are applied. A second copy in the frontend
    would eventually disagree with the coverage bar rendered beside it.
    """
    lean = lean_of(outlet)
    if lean is None:
        return None
    if lean <= settings.lean_left_max:
        return "left"
    if lean >= settings.lean_right_min:
        return "right"
    return "centre"


def outlet_read(outlet: Outlet, settings: Settings) -> OutletRead:
    """An outlet as served, with its lean bucket filled in."""
    return OutletRead.model_validate(outlet).model_copy(
        update={"lean": bucket_of(outlet, settings)}
    )


def tracked_newsrooms(db: Session) -> dict[str, int]:
    """How many newsrooms unbubble follows per language region.

    Reference data, queried once per request rather than cached, because it
    changes only when the seed set does and the read API is not hot.
    """
    rows = db.execute(
        select(Outlet.language, func.count(func.distinct(Outlet.newsroom_id)))
        .where(Outlet.active.is_(True))
        .group_by(Outlet.language)
    ).all()
    return {language.value: count for language, count in rows}


def describe(
    articles: list[Article],
    settings: Settings,
    tracked: Mapping[str, int] | None = None,
) -> Coverage:
    """Summarise coverage by newsroom, not by article.

    Counting articles would let one outlet publishing five follow-ups look like
    five newsrooms, which is the same distortion the story gate exists to
    prevent.
    """
    buckets: dict[str, list[str]] = defaultdict(list)
    by_language: dict[str, int] = defaultdict(int)
    public = private = 0
    leans: list[float] = []

    for group in group_sources(articles):
        outlet = group.outlet
        by_language[group.article.language.value] += 1
        if outlet.newsroom.owner.slug == PUBLIC_OWNER_SLUG:
            public += 1
        else:
            private += 1

        side = bucket_of(outlet, settings)
        if side is None:
            buckets["unrated"].append(outlet.slug)
            continue
        lean = lean_of(outlet)
        if lean is not None:
            leans.append(lean)
        buckets[side].append(outlet.slug)

    def bucket(name: str) -> LeanBucket:
        slugs = sorted(buckets.get(name, []))
        return LeanBucket(newsrooms=len(slugs), outlets=slugs)

    rated = sum(len(buckets.get(name, [])) for name in ("left", "centre", "right"))
    shares = _shares(
        len(buckets.get("left", [])),
        len(buckets.get("centre", [])),
        len(buckets.get("right", [])),
    )
    spread = (max(leans) - min(leans)) if len(leans) >= 2 else None

    flags: list[str] = []
    # A blind-spot claim needs at least two rated newsrooms on the other side;
    # inferring "the left is ignoring this" from one measured outlet would be
    # an unsourced assertion, which is the one thing this product must not make.
    if (
        rated >= 2
        and not buckets.get("left")
        and (len(buckets.get("right", [])) + len(buckets.get("centre", [])) >= 2)
    ):
        flags.append("for_the_left")
    if (
        rated >= 2
        and not buckets.get("right")
        and (len(buckets.get("left", [])) + len(buckets.get("centre", [])) >= 2)
    ):
        flags.append("for_the_right")
    if spread is not None and spread >= settings.lean_contested_spread:
        flags.append("contested")
    if len(by_language) == 3:
        flags.append("all_languages")
    if public and not private:
        flags.append("public_only")

    return Coverage(
        left=bucket("left"),
        centre=bucket("centre"),
        right=bucket("right"),
        unrated=bucket("unrated"),
        by_language=dict(sorted(by_language.items())),
        newsrooms_tracked=dict(sorted((tracked or {}).items())),
        public_newsrooms=public,
        private_newsrooms=private,
        # None rather than 0.0 when only one outlet is rated: a spread needs two
        # points, and 0.0 would read as "no disagreement".
        left_share=shares[0],
        centre_share=shares[1],
        right_share=shares[2],
        lean_spread=spread,
        lean_mean=(sum(leans) / len(leans)) if leans else None,
        flags=flags,
    )


def _shares(left: int, centre: int, right: int) -> tuple[int, int, int]:
    """Whole percents of the rated newsrooms, summing to exactly 100.

    Rounding is corrected on the largest bucket so the printed numbers always
    add up; three numbers on a bar that sum to 99 look like a bug.
    """
    total = left + centre + right
    if not total:
        return (0, 0, 0)
    raw = [left / total * 100, centre / total * 100, right / total * 100]
    rounded = [round(value) for value in raw]
    drift = 100 - sum(rounded)
    if drift:
        rounded[raw.index(max(raw))] += drift
    return (rounded[0], rounded[1], rounded[2])
