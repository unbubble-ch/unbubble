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
from collections.abc import Iterable
from datetime import date, datetime

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.ranking import RankableStory

__all__ = [
    "QUALITY_SCALE_MAX",
    "active_at",
    "commentary_lift",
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


def active_at(
    first_published_at: datetime | None,
    members: Iterable[tuple[datetime | None, uuid.UUID]],
    *,
    newsrooms: int,
) -> datetime | None:
    """Since when at least `newsrooms` newsrooms have been writing about this.

    `members` are (published_at, newsroom) pairs. Each newsroom counts once, at
    its newest article, and the answer is the `newsrooms`-th most recent of
    those -- so the story is as fresh as its coverage, not as its founding
    article. Measuring from the founding article retired the White House press
    ban at 72 hours while two thirds of its coverage was still to come.

    The count of newsrooms, rather than the newest article, is what keeps one
    straggler from reviving a story: a single late follow-up moves nothing, and
    the story only reads as live again once as many newsrooms return as it
    took to publish it. Fewer newsrooms than that in total -- a single voice, a
    two-sided debate -- and the story is dated by its first publication, as
    before; those reach the page through their sections' floors
    (`selection.floor_shortfall`).

    Never earlier than first publication: an article dated before the story
    existed (a back-issue that joined late) cannot make it older than it is.
    """
    latest: dict[uuid.UUID, datetime] = {}
    for published, newsroom in members:
        if published is not None and (newsroom not in latest or published > latest[newsroom]):
            latest[newsroom] = published
    if len(latest) < newsrooms or newsrooms < 1:
        return first_published_at
    since = sorted(latest.values(), reverse=True)[newsrooms - 1]
    if first_published_at is None:
        return since
    return max(first_published_at, since)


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
            summary.active_at,
            now=now,
            half_life_hours=settings.frontpage_recency_half_life_hours,
        )
        + settings.frontpage_weight_quality * prestige(summary, settings)
        + settings.frontpage_weight_reach * reach(summary, settings)
    )


def commentary_lift(summary: RankableStory, settings: Settings) -> float:
    """The factor a story's fit is multiplied by to order its row, 1.0 for none.

    A story the story page lists commentary for (`commentary_count`, the
    pieces labelled «Einordnung») is the one unbubble most wants read: the
    commentary, analysis and interviews are where newsrooms argue, which is
    the comparison the product exists for (owner, 2026-10-03).

    Present or absent, never graded by how many. The count grows with how big
    the story is, and breadth is already in `reach` and in `top`'s fit; a
    graded lift would pay for it twice. A factor rather than an addend because
    the rows score on different scales (a region's share, a blind spot's
    loudness), and a fixed addend would weigh more in the narrow ones.

    Used only to order stories within a section (`distribution.lift`), never
    for entry or placement: relevance decides merit, balance decides entry and
    fit decides placement (docs/decisions/0009), and this changes none of the
    three.
    """
    if summary.commentary_count > 0:
        return 1.0 + settings.frontpage_commentary_lift
    return 1.0


def daily_jitter(story_id: uuid.UUID, day: date) -> float:
    """Deterministic pseudo-random value in [0, 1) for one story on one day.

    Hashed rather than drawn, so the page is reproducible: the same request on
    the same day ranks identically, and the next day every story gets a fresh
    draw. This is what rotates comparable candidates through the page without
    the server remembering what it showed yesterday.
    """
    digest = hashlib.sha256(f"{story_id}:{day.isoformat()}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64
