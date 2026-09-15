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

from unbubble_core.config import Settings
from unbubble_core.models import Article
from unbubble_core.ratings import bucket_of, is_blind_spot, lean_of
from unbubble_core.schemas import Coverage, LeanBucket
from unbubble_core.sources import group_sources, newsrooms_by_language, tracked_newsrooms

#: Re-exported: the API's callers ask `coverage` for it, and the rule
#: itself belongs beside the grouping it shares a denominator with.
__all__ = ["describe", "tracked_newsrooms"]

#: The public broadcaster. Its owner slug is stable reference data.
PUBLIC_OWNER_SLUG = "srg-ssr"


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

    # A newsroom counts in every language it published in; see
    # `newsrooms_by_language` for why the group representative alone hid
    # second mastheads such as watson Romandie.
    for code, newsroom_ids in newsrooms_by_language(articles).items():
        by_language[code] = len(newsroom_ids)
    for group in group_sources(articles):
        outlet = group.outlet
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

    shares = _shares(
        len(buckets.get("left", [])),
        len(buckets.get("centre", [])),
        len(buckets.get("right", [])),
    )
    spread = (max(leans) - min(leans)) if len(leans) >= 2 else None

    flags: list[str] = []
    # Absence is a direct observation and is useful on every story page, even
    # where the stronger front-page blind-spot claim is not justified.  Keep
    # separate flags for the two meanings: ``left_absent`` can mark the empty
    # end of the spectrum in yellow, while ``for_the_left`` still requires the
    # opposing-side and sample-size safeguards below.
    left_n = len(buckets.get("left", []))
    centre_n = len(buckets.get("centre", []))
    right_n = len(buckets.get("right", []))
    if not left_n:
        flags.append("left_absent")
    if not right_n:
        flags.append("right_absent")
    # The same predicate the front page places sections with. It was reimplemented
    # here and drifted: this copy checked only the two-rated floor, so the badge
    # fired whenever the left was absent, which on the live page meant "Für
    # Linksleser" on all nine cards of the big-stories row -- several of them
    # carried by five centrist newsrooms and one right-rated one. The heading was
    # disproved by the byline list printed directly beneath it.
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
