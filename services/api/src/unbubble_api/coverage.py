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
        lean_spread=(max(leans) - min(leans)) if len(leans) >= 2 else None,
        lean_mean=(sum(leans) / len(leans)) if leans else None,
    )
