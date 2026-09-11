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
from unbubble_core.models import Article, Outlet
from unbubble_core.ratings import bucket_of, is_blind_spot, lean_of
from unbubble_core.schemas import Coverage, LeanBucket, OutletRead
from unbubble_core.sources import group_sources

#: The public broadcaster. Its owner slug is stable reference data.
PUBLIC_OWNER_SLUG = "srg-ssr"


#: Fields on the outlet schemas that no ORM attribute can supply.
_DERIVED = frozenset({"lean", "lean_left_max", "lean_right_min", "publisher"})


def outlet_fields(model: type[OutletRead], outlet: Outlet, settings: Settings) -> dict[str, object]:
    """The ORM's own columns, plus the three values only config can supply.

    A dict rather than ``model_validate(outlet).model_copy(update=...)``,
    because the thresholds are required: a copy happens *after* validation, so
    validation would fail on the missing field before the update could fill it.
    That is the whole point of them being required -- the previous default was
    a second copy of the cut, sitting in the one place that must never guess it
    (CLAUDE.md 8.2b).
    """
    fields: dict[str, object] = {
        name: getattr(outlet, name) for name in model.model_fields if name not in _DERIVED
    }
    fields["lean"] = bucket_of(outlet, settings)
    fields["lean_left_max"] = settings.lean_left_max
    fields["lean_right_min"] = settings.lean_right_min
    return fields


def outlet_read(outlet: Outlet, settings: Settings) -> OutletRead:
    """An outlet as served, with its lean bucket filled in."""
    return OutletRead.model_validate(outlet_fields(OutletRead, outlet, settings))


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
    tracked = {language.value: count for language, count in rows}
    if not tracked:
        # The denominator of every region map. Zero tracked newsrooms is an
        # unseeded database, not a fact about Swiss media.
        raise RuntimeError("no active outlets: reference data has not been seeded")
    return tracked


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
