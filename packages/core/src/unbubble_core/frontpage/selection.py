"""Which stories reach the front page at all, before any section is considered.

The first of the two placement decisions (docs/product.md 8.2b), and the
load-bearing one. Nothing here knows about sections: it answers "is this young
enough to compete" and "which side of the spectrum covered it", then fills the
page's budget round-robin across those classes. Where each chosen story then
goes is `fit.py` and `distribution.py`.

Both functions are generic over the story type. The rules read a protocol
(`ranking.RankableStory`), not a response model, so a caller handing in its own
concrete type gets the same type back and does not have to re-look-up what it
just passed in.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime, timedelta

from unbubble_core.config import Settings
from unbubble_core.frontpage.fit import blind_spot_fit, fits
from unbubble_core.frontpage.scoring import daily_jitter, relevance
from unbubble_core.ranking import RankableStory

__all__ = [
    "BALANCE_CLASSES",
    "balance_class",
    "balance_shortfall",
    "floor_shortfall",
    "fresh_pool",
    "reach_cutoff",
    "select",
    "within_reach",
]

#: The classes the front page balances across.
#:
#: Deliberately political only. Standing alone is a different axis: any outlet
#: can publish a piece that lands far from every established story, and a WOZ
#: essay nobody else carried is *both* niche and left-only coverage. Making
#: "unique" a balance class forced a choice between those two facts and emptied
#: the left-only pool, which is the pool that needs filling.
BALANCE_CLASSES: tuple[str, ...] = (
    "all_sides",
    "left_lean",
    "right_lean",
    "left_only",
    "right_only",
    "centre_only",
    "unrated",
)


def balance_class(summary: RankableStory) -> str:
    """Which side of the spectrum covered this, as a class to balance across.

    This exists because publication volume would otherwise become editorial
    weighting, silently. The Weltwoche publishes on all seven weekdays and the
    WOZ on one; ranking stories purely by relevance therefore fills the page
    with right-only stories not because the right-only ones matter more but
    because there are more of them. A media-criticism product cannot let the
    loudest outlet set its agenda by volume -- that is the thing it exists to
    point out.

    Unrated coverage neither establishes nor breaks a side, as at the gate.

    **A single `mixed` class was the bug this replaces, and it hid a 3:1 tilt.**
    The old rule collapsed centre+right, centre+left and centre+left+right into
    one bucket, so the round-robin below balanced `left_only` against `mixed` --
    which is not balancing left against right at all. Measured on 2026-08-25 over
    166 published stories: centre+right 100, centre+left 2, all three sides 13,
    left-only 18, centre-only 33, right-only 0. Every one of those 115 mixed
    stories was interchangeable to the selector, so the generic sections filled
    on relevance, relevance follows volume, and the page came out with **60
    right-bearing stories against 20 left-bearing** -- the exact failure the
    class system exists to prevent, committed inside it.

    Splitting `mixed` by which sides are actually present is what lets the
    selector see the difference. Note the asymmetry it exposes is real and not
    ours: the right almost never appears without the centre (100 centre+right,
    0 right-only), while the left, when it appears at all, is usually alone (18
    left-only, 2 centre+left). Those are different phenomena and a page that
    calls them both "mixed" cannot reason about either.
    """
    left = summary.coverage.left.newsrooms
    right = summary.coverage.right.newsrooms
    centre = summary.coverage.centre.newsrooms
    if left and right:
        return "all_sides"
    if left:
        return "left_lean" if centre else "left_only"
    if right:
        return "right_lean" if centre else "right_only"
    if centre:
        return "centre_only"
    return "unrated"


def _is_scarce(summary: RankableStory) -> bool:
    """Whether this story is one only the thin sections can show.

    A measured blind spot, a single voice nobody else carried, or a debate.
    Asked by the freshness floor, which may not swap one of these out for a
    newer generic story: its row refills on a weekly cadence, and the story
    was put on the page to fill it.
    """
    return bool(
        summary.kind == "debate"
        or summary.unique_perspective
        or blind_spot_fit(summary, "left") > 0.0
        or blind_spot_fit(summary, "right") > 0.0
    )


def _age_hours(summary: RankableStory, now: datetime) -> float:
    """Hours since the story was last being covered; never covered is oldest."""
    if summary.active_at is None:
        return float("inf")
    return (now - summary.active_at).total_seconds() / 3600.0


def _filled_to_floor[S: RankableStory](
    kept: list[S], summaries: Sequence[S], *, now: datetime, settings: Settings
) -> list[S]:
    """`kept`, topped up with the newest of the rest to `frontpage_min_pool`.

    One floor for both age limits: a pipeline outage or a quiet stretch
    degrades to older news, never to an empty page.
    """
    floor = settings.frontpage_min_pool
    if len(kept) >= floor:
        return kept
    have = {s.id for s in kept}
    by_age = sorted(
        (s for s in summaries if s.id not in have),
        key=lambda s: (_age_hours(s, now), str(s.id)),
    )
    return [*kept, *by_age[: floor - len(kept)]]


def reach_cutoff(now: datetime, settings: Settings) -> datetime:
    """The `active_at` before which no story reaches the page.

    Public because the API asks the database for no more than this
    (`unbubble_api.corpus`), and the two must not disagree about where it is.
    """
    return now - timedelta(days=settings.frontpage_scarce_max_age_days)


def within_reach[S: RankableStory](
    summaries: Sequence[S],
    *,
    now: datetime,
    settings: Settings,
) -> list[S]:
    """The stories that may reach the page in any section at all.

    The outer limit, `frontpage_scarce_max_age_days`. A blind spot, a single
    voice or a debate may fill its row past the daily window
    (`floor_shortfall`); this is how far past. Everything that picks stories
    for the page picks from here, so no path around the window can reach
    further back than this (docs/decisions/0036).
    """
    cutoff = reach_cutoff(now, settings)
    kept = [s for s in summaries if s.active_at is not None and s.active_at >= cutoff]
    return _filled_to_floor(kept, summaries, now=now, settings=settings)


def fresh_pool[S: RankableStory](
    summaries: Sequence[S],
    *,
    now: datetime,
    settings: Settings,
) -> list[S]:
    """The stories still young enough to compete for today's page.

    A hard window, applied before selection, because the decay term alone
    cannot retire anything: prestige and breadth outlive recency by design, so
    once a week runs quiet the sections back-fill with two-week-old stories and
    the page reads as abandoned -- which is exactly what it looked like when
    this was written.

    It applies to every story. The scarce sections -- a blind spot, a single
    voice, a debate -- do draw on older stories, because their pools refill on
    weekly cadences at best, but through `floor_shortfall`, which seats an
    older story in its own row when no newer one qualifies. Exempting them
    here instead put them into the selection's round-robin, where a coverage
    class with no news that week filled its whole turn from the archive: on
    2026-12-10 the right-only class had nothing from the last three days and
    took eight of 44 places with stories 13 to 69 days old, while 24
    blind-spot stories from that week went unshown (docs/decisions/0037).

    Measured from `active_at`, not from first publication: a story three
    newsrooms are still writing about is not old, and dating it by its founding
    article took the week's most-covered stories off the page while they were
    growing (docs/decisions/0017).

    If fewer than `frontpage_min_pool` stories survive, the newest stories fill
    the pool back up to that floor regardless of age: a pipeline outage or a
    quiet weekend degrades to slightly older news, never to an empty page.
    """
    general = settings.frontpage_max_age_hours
    kept = [s for s in summaries if _age_hours(s, now) <= general]
    return _filled_to_floor(kept, summaries, now=now, settings=settings)


def floor_shortfall[S: RankableStory](
    seatable: Sequence[S],
    rings: Sequence[Sequence[S]],
    *,
    floors: Mapping[str, int],
    taken: Collection[uuid.UUID],
    now: datetime,
    settings: Settings,
) -> list[S]:
    """The stories to add so that every floored section can reach its floor.

    ``seatable`` is what the page can still place in a section; ``taken`` is
    every story already on the page in any role, which is more: the lead and
    the stories in a subject's row qualify for a section without filling it.
    Counting those towards the floor left a blind-spot row empty with its
    floor "met" by two stories that were both shown in a subject's row.

    ``rings`` are searched in order and a later ring only when the earlier
    ones leave the floor unmet, most relevant first within a ring. Called with
    the fresh candidates and then everything within reach, that is the whole
    rule for old stories: this week's blind spot before last month's, and
    last month's rather than an empty row.

    Nothing is offered on a zero fit. A section's heading is a claim, and a
    floor is a reason to look harder for a true example, never to admit a
    false one.
    """
    scores: dict[uuid.UUID, dict[str, float]] = {}

    def fit(summary: S, section: str) -> float:
        if summary.id not in scores:
            scores[summary.id] = fits(summary, now=now, settings=settings)
        return scores[summary.id].get(section, 0.0)

    def by_relevance(summary: S) -> tuple[float, str]:
        return (-relevance(summary, now=now, settings=settings), str(summary.id))

    out: list[S] = []
    offered = set(taken)
    for section, floor in floors.items():
        have = sum(1 for summary in seatable if fit(summary, section) > 0.0)
        # A story offered for an earlier section may fill this one as well.
        have += sum(1 for summary in out if fit(summary, section) > 0.0)
        for ring in rings:
            if have >= floor:
                break
            missing = sorted(
                (s for s in ring if s.id not in offered and fit(s, section) > 0.0),
                key=by_relevance,
            )
            for extra in missing[: floor - have]:
                out.append(extra)
                offered.add(extra.id)
                have += 1
    return out


def _lean_allowed(taken: Mapping[str, int], name: str, ratio: float) -> bool:
    """Whether one more centre-plus-one-side story keeps the page honest.

    The allowance is the *opposing side's* whole contribution so far, lean and
    only alike, times the configured ratio -- plus one, so a side is never zeroed
    by an empty counterpart. Without that floor a corpus with no left coverage
    would show no centre+right news either, which asserts that one wing has blind
    spots and the other does not on an asymmetry that is really about which
    titles we track.

    Only the two `_lean` classes are gated. A class making no claim about a side
    has no symmetry to preserve.
    """
    if name == "right_lean":
        opposing = taken["left_lean"] + taken["left_only"]
    elif name == "left_lean":
        opposing = taken["right_lean"] + taken["right_only"]
    else:
        return True
    return taken[name] < max(1.0, opposing * ratio)


def _reserve_fresh_share[S: RankableStory](
    chosen: list[S],
    summaries: Sequence[S],
    *,
    limit: int,
    rank: Callable[[S], tuple[float, str]],
    now: datetime,
    settings: Settings,
) -> None:
    """Swap the weakest old generic entries for the strongest recent ones.

    Relevance correctly rewards broad, high-quality coverage, but those two
    durable terms can let yesterday's strong stories fill almost the whole page.
    A news front page also has to show that the corpus is moving. Scarce stories
    are exempt from being displaced: the blind-spot and unique-perspective rows
    refill on weekly publication cadences and are the product's core promise.

    Runs after the round-robin rather than inside it, so the balance the
    round-robin achieved decides *which* entries are weakest and freshness only
    decides how many of them go.
    """
    fresh_cutoff = now - timedelta(hours=settings.frontpage_fresh_max_age_hours)

    def is_fresh(summary: S) -> bool:
        return bool(summary.active_at and summary.active_at >= fresh_cutoff)

    available_fresh = sorted((s for s in summaries if is_fresh(s)), key=rank)
    target = min(limit, settings.frontpage_fresh_min, len(available_fresh))
    have = sum(1 for s in chosen if is_fresh(s))
    if have >= target:
        return
    chosen_ids = {s.id for s in chosen}
    incoming = [s for s in available_fresh if s.id not in chosen_ids]
    replaceable = sorted(
        (s for s in chosen if not is_fresh(s) and not _is_scarce(s)),
        key=rank,
        reverse=True,
    )
    for fresh_story, old_story in zip(incoming[: target - have], replaceable, strict=False):
        chosen[chosen.index(old_story)] = fresh_story


def select[S: RankableStory](
    summaries: Sequence[S],
    *,
    limit: int,
    now: datetime,
    settings: Settings,
) -> list[S]:
    """The stories that reach the front page, balanced across coverage classes.

    Round-robin across the classes, most relevant unpicked story from each in
    turn, so within a class the ranking is pure relevance and publication volume
    decides *which* story appears rather than how many. A class that runs dry
    donates its slots; balance is a target, not a quota enforced against reality.

    **The polarised classes are deliberately not capped against each other.** An
    earlier version limited both to `min(left_only, right_only)`, which sounds
    even-handed and is not: `for_the_left` is fed by stories the centre and right
    both carried, and the centre carries a great deal, while `for_the_right` needs
    left coverage the centre skipped. Capping to the smaller therefore suppressed
    left-hand content because of what *centrist* media chose to cover -- a story
    the left reported alone being withheld for want of a right-only counterpart it
    has nothing to do with.

    Symmetry belongs at the section level instead: comparable numbers of articles
    *for* each side, reached by filling both rather than by trimming one. Both are
    fillable -- 80 stories qualify for `for_the_left` and the WOZ has 37 eligible
    single-source pieces for `for_the_right`.
    """
    pools: dict[str, list[S]] = {name: [] for name in BALANCE_CLASSES}
    for summary in summaries:
        pools[balance_class(summary)].append(summary)

    # The day-seeded jitter is what makes tomorrow's page differ from today's
    # even when the corpus barely moved: among candidates of comparable
    # relevance a different subset wins each day, deterministically within the
    # day. It perturbs *entry* only -- section fit and the hero stay unjittered,
    # so the biggest story of the day is still the biggest story.
    day = now.date()
    jitter = settings.frontpage_daily_jitter

    def rank(summary: S) -> tuple[float, str]:
        score = relevance(summary, now=now, settings=settings)
        if jitter:
            score += jitter * daily_jitter(summary.id, day)
        return (-score, str(summary.id))

    for rows in pools.values():
        rows.sort(key=rank)

    chosen: list[S] = []
    cursors = dict.fromkeys(BALANCE_CLASSES, 0)

    # Round-robin over all seven classes, and deliberately *no* cap of one side
    # against the other. Capping was tried twice and is wrong both times:
    #
    #   * `min(left_only, right_only)` was the first attempt, and it suppressed
    #     left content because of what the *centre* covered -- a story the left
    #     reported alone withheld for want of a right-only counterpart it has
    #     nothing to do with (see the class docstring above).
    #   * Matching all left-bearing against all right-bearing was the second, on
    #     2026-08-25. It reads as strict fairness and does the same damage from
    #     the other end: on a corpus of 9 left-only and 2 right-only it cut the
    #     left to 3. The scarcer side setting the pace means the scarcer side
    #     gets *censored* whenever it is the one in supply.
    #
    # Splitting `mixed` is what actually moved the number, and it needed no cap
    # at all. Giving `all_sides`, `left_lean`, `right_lean` and `centre_only`
    # their own streams stops the largest of them monopolising the early rounds,
    # so a page of 106 draws 13 + 2 + 18 + 33 from the other classes before
    # `right_lean` fills the remainder -- rather than `right_lean` taking a
    # quarter of every round from the start. Nothing is withheld on account of
    # another class's supply; the scarce classes simply get their turn first.
    taken: dict[str, int] = dict.fromkeys(BALANCE_CLASSES, 0)
    ratio = settings.frontpage_lean_ratio

    def draw(*, gated: bool) -> bool:
        """One round-robin round. True if any class gave up a story."""
        progressed = False
        for name in BALANCE_CLASSES:
            if len(chosen) >= limit:
                break
            index = cursors[name]
            if index < len(pools[name]) and (not gated or _lean_allowed(taken, name, ratio)):
                chosen.append(pools[name][index])
                cursors[name] = index + 1
                taken[name] += 1
                progressed = True
        return progressed

    while len(chosen) < limit and draw(gated=True):
        pass

    # The lean gate shapes the page's composition while supply lasts; it must
    # not convert one side's scarcity into an empty page. With the freshness
    # window in front of this (fresh_pool), a quiet day can leave the pool
    # lopsided -- mostly centre+right -- and the gate then stalls the round-robin
    # with most of the page budget unspent, which showed as a ten-story front
    # page. So once the balanced pass has taken everything it may, the rest of
    # the budget fills openly, still in round-robin relevance order. The
    # balance footer prints what resulted, which is the honest form of the
    # constraint: a visible tilt beats an empty page claiming balance.
    while len(chosen) < limit and draw(gated=False):
        pass

    _reserve_fresh_share(chosen, summaries, limit=limit, rank=rank, now=now, settings=settings)
    return chosen


def balance_shortfall(summaries: Sequence[RankableStory]) -> dict[str, int]:
    """How many stories each class had available, before the symmetric cap.

    Logged rather than inferred from the result: "we showed two left-only
    stories" and "two were all there were" are different facts, and only the
    second one tells an operator whether to source another left-of-cut title.
    """
    counts = dict.fromkeys(BALANCE_CLASSES, 0)
    for summary in summaries:
        counts[balance_class(summary)] += 1
    return counts
