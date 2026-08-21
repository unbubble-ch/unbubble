"""Computing what a story's coverage looks like.

unbubble's front page cannot be a wall of photographs -- we store headlines,
teasers and links, not images. What we have instead, and no newspaper front
page does, is the shape of the coverage: which political positions, which
language regions, public broadcaster or private publisher. That is the visual.

Every number here is derived from ``outlet_rating`` and ``owner``, so anything
displayed is traceable to a citation or to ownership research.
"""

from collections import defaultdict

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.models import Article, Outlet
from unbubble_core.schemas import Coverage, LeanBucket

#: The public broadcaster. Its owner slug is stable reference data.
PUBLIC_OWNER_SLUG = "srg-ssr"


def lean_of(outlet: Outlet) -> float | None:
    """The outlet's measured left-right position, or None if never measured."""
    for rating in outlet.ratings:
        if rating.dimension == RatingDimension.LEFT_RIGHT:
            return rating.value
    return None


def describe(articles: list[Article], settings: Settings) -> Coverage:
    """Summarise coverage by newsroom, not by article.

    Counting articles would let one outlet publishing five follow-ups look like
    five newsrooms, which is the same distortion the story gate exists to
    prevent.
    """
    seen_newsrooms: set[object] = set()
    seen_syndication: set[object] = set()
    buckets: dict[str, list[str]] = defaultdict(list)
    by_language: dict[str, int] = defaultdict(int)
    public = private = 0
    leans: list[float] = []

    for article in articles:
        outlet = article.outlet
        # Syndicated copies are one newsroom's text under several mastheads.
        group = article.syndication_group_id
        if group is not None:
            if group in seen_syndication:
                continue
            seen_syndication.add(group)
        if outlet.newsroom_id in seen_newsrooms:
            continue
        seen_newsrooms.add(outlet.newsroom_id)

        by_language[article.language.value] += 1
        if outlet.newsroom.owner.slug == PUBLIC_OWNER_SLUG:
            public += 1
        else:
            private += 1

        lean = lean_of(outlet)
        if lean is None:
            buckets["unrated"].append(outlet.slug)
            continue
        leans.append(lean)
        if lean <= settings.lean_left_max:
            buckets["left"].append(outlet.slug)
        elif lean >= settings.lean_right_min:
            buckets["right"].append(outlet.slug)
        else:
            buckets["centre"].append(outlet.slug)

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
