"""Relevance, and why the front page cannot simply take the top N.

These are the primitives every other part of the package reads a story with:
how fresh it is, how well it was reported, how broadly it was carried, and the
one number that combines the three. Deliberately free of any notion of a
section -- `selection.py` uses them to decide *which* stories reach the page and
`fit.py` to decide where each one goes, and keeping those two questions on one
shared set of primitives is what makes a one-sided story with modest reach able
to hold its blind-spot slot: it competes for entry against other one-sided
stories, not against the day's biggest event.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.ranking import RankableStory

__all__ = [
    "QUALITY_SCALE_MAX",
    "daily_jitter",
    "prestige",
    "reach",
    "recency",
    "relevance",
]

#: Top of each quality study's own scale, so an outlet measured out of 10 is
#: comparable with one measured out of 100. The studies are never blended into a
#: single published number (docs/sources.md 3.2); this is display normalisation, used
#: only for ranking.
QUALITY_SCALE_MAX: dict[str, float] = {"mqr_0_100": 100.0, "foeg_qualitaetsscore_0_10": 10.0}


def recency(published: datetime | None, *, now: datetime, half_life_hours: float) -> float:
    """Exponential decay, 1.0 for something published this instant.

    Decay rather than a cut-off so the page can change every hour without
    discarding a strong story the moment a weaker newer one arrives: at a 36-hour
    half-life yesterday's news is still worth half of today's, and something
    genuinely broad can outrank a fresh thin story for a day or two.
    """
    if published is None:
        return 0.0
    hours = max(0.0, (now - published).total_seconds() / 3600.0)
    return float(0.5 ** (hours / half_life_hours))


def prestige(summary: RankableStory, settings: Settings) -> float:
    """The best quality score among the outlets that covered this, 0-1.

    The *maximum*, not the mean, and that is deliberate: one deeply reported
    piece is what makes a story worth a reader's click, and averaging lets a
    swarm of commodity coverage drag down a story the NZZ and Le Temps also
    carried. It reads "was this taken seriously by anyone good", which is the
    question docs/product.md 1.3 says to reward.

    Normalised by each study's own scale, so an outlet measured out of 10 is
    comparable with one measured out of 100 -- and an outlet no study rated
    contributes a neutral value rather than a zero.
    """
    best = 0.0
    for outlet in summary.outlets:
        share = None
        for rating in outlet.ratings:
            # `value` is optional now that a rating may be a classification with
            # no number. Quality ratings always carry one -- both studies are
            # numeric -- so this guard is about the type, not a real case.
            if rating.dimension == RatingDimension.QUALITY and rating.value is not None:
                if rating.scale not in QUALITY_SCALE_MAX:
                    # 79/100 normalised by a guessed 10 is "maximum prestige"; a
                    # renamed scale must fail, not promote.
                    raise ValueError(f"unknown quality scale {rating.scale!r}")
                top = QUALITY_SCALE_MAX[rating.scale]
                share = min(1.0, max(0.0, rating.value / top))
        best = max(best, settings.frontpage_quality_when_unrated if share is None else share)
    return best


def reach(summary: RankableStory, settings: Settings) -> float:
    """How broadly this was covered, 0-1, saturating at `frontpage_reach_full`.

    Saturating rather than linear: the difference between one newsroom and four
    is the difference between a niche item and a national story, while the
    difference between eight and eleven is noise.
    """
    full = max(1, settings.frontpage_reach_full)
    return min(1.0, summary.newsroom_count / full)


def relevance(summary: RankableStory, *, now: datetime, settings: Settings) -> float:
    """Recency, prestige and breadth in one number.

    Used to decide *which* stories reach the front page, never where they go --
    section placement is the fit scores' job. Keeping the two apart is what lets
    a one-sided story with modest reach still hold its blind-spot slot: it
    competes for entry against other one-sided stories, not against the day's
    biggest event.
    """
    return (
        settings.frontpage_weight_recency
        * recency(
            summary.first_published_at,
            now=now,
            half_life_hours=settings.frontpage_recency_half_life_hours,
        )
        + settings.frontpage_weight_quality * prestige(summary, settings)
        + settings.frontpage_weight_reach * reach(summary, settings)
    )


def daily_jitter(story_id: uuid.UUID, day: date) -> float:
    """Deterministic pseudo-random value in [0, 1) for one story on one day.

    Hashed rather than drawn, so the page is reproducible: the same request on
    the same day ranks identically, and the next day every story gets a fresh
    draw. This is what rotates comparable candidates through the page without
    the server remembering what it showed yesterday.
    """
    digest = hashlib.sha256(f"{story_id}:{day.isoformat()}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64
