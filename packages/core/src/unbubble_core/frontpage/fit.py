"""Fit: how good an example of each section a story is.

One scorer per section, registered against the same `Section` table the layout
is derived from, so a section can never exist without a rule that decides what
belongs in it -- the import fails instead. The scorers all answer the same
question on the same 0-1 scale, and **zero means "not an example at all"**: a
section's heading is a claim about its contents, and an empty section is a far
smaller failure than a false one. `distribution.admits` is where that boundary
is enforced for every pass at once.

`latest` scores every story above zero, which is what guarantees the
distribution can always place everything -- and is why `unplaced()` returning
anything is a bug worth asserting on rather than a state to handle.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from unbubble_core.config import Settings
from unbubble_core.frontpage.scoring import prestige, reach, recency
from unbubble_core.frontpage.sections import LANGUAGES, Section
from unbubble_core.ranking import RankableStory
from unbubble_core.ratings import is_blind_spot

__all__ = ["FitContext", "blind_spot_fit", "fits"]


@dataclass(frozen=True, slots=True)
class FitContext:
    """Everything a section scorer is allowed to read.

    Passed as one object so the scorers share a signature and can live in a
    table. A scorer that needed something outside this would be reaching past
    the story's own coverage into the corpus, which is `selection.py`'s job --
    fit is a property of one story alone, which is what makes a section's
    contents explainable one row at a time.
    """

    summary: RankableStory
    now: datetime
    settings: Settings
    languages: tuple[str, ...]


Scorer = Callable[[FitContext], float]


def blind_spot_fit(summary: RankableStory, side: str) -> float:
    """Score for "the `side` of the spectrum is not covering this".

    Zero unless that side has *no* covering newsroom and the other side has at
    least two rated ones -- a hard exclusion, because a story the left did cover
    appearing under "the left is not covering this" would make the section's own
    heading false.

    Above that floor the score rises with how loudly the other side covered it,
    and one-sided coverage scores highest of all. That ordering is the point: a
    story two right-rated titles carried and nobody else is the strongest form
    of the claim this section makes, and it is exactly what the ordinary
    three-newsroom gate used to suppress.
    """
    coverage = summary.coverage
    other = "right" if side == "left" else "left"
    opposite = getattr(coverage, other).newsrooms
    centre = coverage.centre.newsrooms
    # One rule, one place. The API's card badge derived this independently and
    # drifted -- see `ratings.is_blind_spot`.
    if not is_blind_spot(
        side=getattr(coverage, side).newsrooms,
        opposite=opposite,
        centre=centre,
        unique_perspective=bool(summary.unique_perspective),
    ):
        return 0.0
    # Loudness counts the other *side* only. Centre newsrooms make the claim
    # sayable -- they are rated coverage -- but they are not what makes it
    # interesting, and counting them let a story with one right-rated title and
    # three centrist ones outrank one carried by two right-rated titles.
    loudness = min(1.0, opposite / 3.0)
    # One-sided coverage is the sharpest version of this section's claim, so it
    # outranks a story the centre also carried at equal volume.
    purity = 1.0 if not centre else 0.6
    return float(round(0.4 + 0.6 * loudness * purity, 4))


def _top(context: FitContext) -> float:
    """Mainstream and well-reported: prestige and breadth, no recency.

    Recency is left out because `latest` already answers that question.
    """
    summary, settings = context.summary, context.settings
    return round(0.5 * prestige(summary, settings) + 0.5 * reach(summary, settings), 4)


def _unique_perspective(context: FitContext) -> float:
    """Nobody else we track covered this.

    Scored as a *moderate* fit on purpose, below what a blind-spot section pays
    a rated single-source story: a WOZ piece belongs under "the right is not
    covering this", which says more, while an unrated one -- Republik has no fög
    position -- scores zero there and lands here instead. At 1.0 every
    single-source story would pile in here and leave the blind-spot row empty.

    It also exists because without it these stories cannot win any section at
    all. Every other row weights reach, and a single-source story has one
    newsroom: measured, it scores about 0.31 for `top` against 0.6-0.9 for
    multi-newsroom stories. It would be produced, synthesised, reviewed and then
    never displayed.
    """
    return 0.45 if context.summary.unique_perspective else 0.0


def _opinions(context: FitContext) -> float:
    """Debate stories, and only those.

    Full fit rather than a graded one: the section's claim is the kind of
    story, not a degree of anything, so every debate is a perfect example and
    every event story is none. Debates in turn score zero in every other
    section but `latest` -- see `fits` -- because "the left is not covering
    this" or "in all three languages" are claims about event coverage.
    """
    return 1.0 if context.summary.kind == "debate" else 0.0


def _all_three_languages(context: FitContext) -> float:
    """The cross-language dimension, weighted by how evenly the languages share it.

    A story with one token French article is trilingual on a technicality, and
    the section is about coverage crossing the border.
    """
    summary, languages = context.summary, context.languages
    if len(summary.language_coverage) != len(languages):
        return 0.0
    by_language = summary.coverage.by_language
    thinnest = min(by_language.get(code, 0) for code in languages)
    widest = max(1, max(by_language.values() or [1]))
    return round(min(1.0, thinnest / widest) * 0.5 + 0.5, 4)


def _region(code: str) -> Scorer:
    """Scorer for one language region, by the *share* of covering newsrooms.

    Share rather than presence: presence alone made all three regional columns
    identical, because a big Swiss story is carried everywhere -- which answers
    "what is Romandie reading" with "the same as everyone else".
    """

    def score(context: FitContext) -> float:
        by_language = context.summary.coverage.by_language
        here = by_language.get(code, 0)
        if not here:
            return 0.0
        return round(here / (sum(by_language.values()) or 1), 4)

    return score


def _latest(context: FitContext) -> float:
    """The catch-all, and the reason nothing is ever unplaceable."""
    return round(
        max(
            0.01,
            recency(
                context.summary.first_published_at,
                now=context.now,
                half_life_hours=context.settings.frontpage_recency_half_life_hours,
            ),
        ),
        4,
    )


#: One scorer per section, and the check below is what makes that true rather
#: than aspirational. A section with no rule here would score zero everywhere,
#: which is a hard exclusion -- so it would be rendered, empty, for ever, with
#: nothing anywhere saying why.
_SCORERS: dict[Section, Scorer] = {
    Section.TOP: _top,
    Section.FOR_THE_LEFT: lambda c: blind_spot_fit(c.summary, "left"),
    Section.FOR_THE_RIGHT: lambda c: blind_spot_fit(c.summary, "right"),
    Section.UNIQUE_PERSPECTIVE: _unique_perspective,
    Section.OPINIONS: _opinions,
    Section.ALL_THREE_LANGUAGES: _all_three_languages,
    Section.REGION_DE: _region("de"),
    Section.REGION_FR: _region("fr"),
    Section.REGION_IT: _region("it"),
    Section.LATEST: _latest,
}

_unscored = [section for section in Section if section not in _SCORERS]
if _unscored:
    raise RuntimeError(f"sections with no fit rule: {_unscored}")


def fits(
    summary: RankableStory,
    *,
    now: datetime,
    settings: Settings,
    languages: Sequence[str] = LANGUAGES,
) -> dict[str, float]:
    """How good an example of each section this story is, 0 meaning "not one".

    Zero is a hard exclusion everywhere, never a low score: a section's heading
    is a claim about its contents, and an empty section is a smaller failure
    than a false one.

    Every declared section gets an entry, including the zeros. A section missing
    from the mapping and a section scoring zero mean the same thing to the
    distribution, and spelling both out is what lets a caller tell "excluded" from
    "never asked".
    """
    context = FitContext(summary=summary, now=now, settings=settings, languages=tuple(languages))
    #: A debate has one home and the catch-all. Its members are opinion pieces,
    #: so every other heading -- broad coverage, a blind spot, a single voice,
    #: a language region -- would be a claim about event coverage it does not
    #: have (docs/decisions/0012).
    allowed = {Section.OPINIONS, Section.LATEST} if summary.kind == "debate" else set(_SCORERS)
    scores: dict[str, float] = {}
    for section, score in _SCORERS.items():
        scores[section] = score(context) if section in allowed else 0.0
    return scores
