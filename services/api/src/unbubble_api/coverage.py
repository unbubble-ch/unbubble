"""Computing what a story's coverage looks like.

unbubble's front page cannot be a wall of photographs -- we store headlines,
teasers and links, not images. What we have instead, and no newspaper front
page does, is the shape of the coverage: which political positions, which
language regions, public broadcaster or private publisher. That is the visual.

Every number here is derived from ``outlet_rating`` and ``owner``, so anything
displayed is traceable to a citation or to ownership research.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.models import Article, Outlet
from unbubble_core.ratings import band_of, is_blind_spot, lean_of
from unbubble_core.schemas import Coverage, LeanBucket, OutletRead
from unbubble_core.sources import group_sources

#: The public broadcaster. Its owner slug is stable reference data.
PUBLIC_OWNER_SLUG = "srg-ssr"


def outlet_read(outlet: Outlet, settings: Settings) -> OutletRead:
    """An outlet as served, with its lean bucket filled in."""
    return OutletRead.model_validate(outlet).model_copy(
        update={
            "lean": band_of(outlet, settings),
            "lean_left_max": settings.lean_left_max,
            "lean_moderate_left_max": settings.lean_moderate_left_max,
            "lean_moderate_right_min": settings.lean_moderate_right_min,
            "lean_right_min": settings.lean_right_min,
        }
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
    *,
    unique_perspective: bool = False,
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

        side = band_of(outlet, settings)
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

    band_order = ("very_left", "left", "centre", "right", "very_right")
    shares = _shares([len(buckets.get(name, [])) for name in band_order])
    spread = (max(leans) - min(leans)) if len(leans) >= 2 else None

    flags: list[str] = []
    # The same predicate the front page places sections with. It was reimplemented
    # here and drifted: this copy checked only the two-rated floor, so the badge
    # fired whenever the left was absent, which on the live page meant "Für
    # Linksleser" on all nine cards of the big-stories row -- several of them
    # carried by five centrist newsrooms and one right-rated one. The heading was
    # disproved by the byline list printed directly beneath it.
    left_n = len(buckets.get("very_left", [])) + len(buckets.get("left", []))
    centre_n = len(buckets.get("centre", []))
    right_n = len(buckets.get("right", [])) + len(buckets.get("very_right", []))
    if is_blind_spot(
        side=left_n, opposite=right_n, centre=centre_n, unique_perspective=unique_perspective
    ):
        flags.append("for_the_left")
    if is_blind_spot(
        side=right_n, opposite=left_n, centre=centre_n, unique_perspective=unique_perspective
    ):
        flags.append("for_the_right")
    if spread is not None and spread >= settings.lean_contested_spread:
        flags.append("contested")
    if len(by_language) == 3:
        flags.append("all_languages")
    if public and not private:
        flags.append("public_only")

    return Coverage(
        very_left=bucket("very_left"),
        left=bucket("left"),
        centre=bucket("centre"),
        right=bucket("right"),
        very_right=bucket("very_right"),
        unrated=bucket("unrated"),
        by_language=dict(sorted(by_language.items())),
        newsrooms_tracked=dict(sorted((tracked or {}).items())),
        public_newsrooms=public,
        private_newsrooms=private,
        # None rather than 0.0 when only one outlet is rated: a spread needs two
        # points, and 0.0 would read as "no disagreement".
        very_left_share=shares[0],
        left_share=shares[1],
        centre_share=shares[2],
        right_share=shares[3],
        very_right_share=shares[4],
        lean_spread=spread,
        lean_mean=(sum(leans) / len(leans)) if leans else None,
        flags=flags,
    )


def _shares(counts: Sequence[int]) -> list[int]:
    """Whole percents of the rated newsrooms, summing to exactly 100.

    Rounding is corrected on the largest bucket so the printed numbers always
    add up; numbers on a bar that sum to 99 look like a bug. Five buckets now
    rather than three, which makes the correction matter more, not less.
    """
    total = sum(counts)
    if not total:
        return [0] * len(counts)
    raw = [value / total * 100 for value in counts]
    rounded = [round(value) for value in raw]
    drift = 100 - sum(rounded)
    if drift:
        rounded[raw.index(max(raw))] += drift
    return rounded
