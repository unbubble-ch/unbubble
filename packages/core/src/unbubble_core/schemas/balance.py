"""The self-audit: what the front page actually shows, counted.

CLAUDE.md 8.2b already commits the page to printing its own balance counts,
"because that claim is worth more as a number a reader can check than as a
promise here". This is that argument taken to its conclusion: a product whose
thesis is that coverage has measurable bias has no standing to be unmeasured
itself.

Everything here is a **count of what we selected**, never a judgement. The
political buckets come from the fög study through `ratings.bucket_of`, the way
every other lean on the site does, and an unrated title is reported as unrated
rather than folded into the middle (CLAUDE.md 1.3).
"""

from __future__ import annotations

from datetime import datetime

from unbubble_core.schemas.common import DisplaySchema
from unbubble_core.schemas.media import LeanSide


class OutletTally(DisplaySchema):
    """How much of the page one masthead accounts for."""

    slug: str
    name: str
    lean: LeanSide | None = None
    language: str
    #: Articles we link from stories in scope. The headline number for "whose
    #: journalism are we actually sending readers to".
    articles: int = 0
    #: Distinct stories the outlet appears in. Diverges from `articles` when one
    #: newsroom files repeatedly, which is exactly the volume effect the front
    #: page balances against.
    stories: int = 0


class LeanBreakdown(DisplaySchema):
    """Stories by which measured positions are present in their coverage.

    Presence, not counts of newsrooms: the question a reader has is "would I
    have seen this", and one covering newsroom on a side answers it.
    """

    stories: int = 0
    with_left: int = 0
    with_centre: int = 0
    with_right: int = 0
    with_unrated: int = 0
    #: The asymmetry that matters. `left_not_right` is a story a reader of
    #: right-rated media would have missed entirely, and vice versa. If these two
    #: diverge badly, the selection is feeding one bubble more than the other.
    left_not_right: int = 0
    right_not_left: int = 0
    both_sides: int = 0
    #: Neither pole present -- centre and unrated coverage only. Not a failure:
    #: five of eight rated titles sit in the centre, so this is the commonest
    #: shape of Swiss coverage and saying so is part of the picture.
    neither_side: int = 0


class RegionBreakdown(DisplaySchema):
    """The language axis, which is complete where the political one is not.

    fög measured no Italian-language title, so lean has a permanent gap; every
    article has a language. Shares are reported against `newsrooms_tracked`
    because unbubble follows seven German-language newsrooms against two French
    and two Italian -- an absolute count would read our own source list as
    indifference in the Romandie (CLAUDE.md 8.2).
    """

    articles: dict[str, int] = {}
    stories: dict[str, int] = {}
    #: Stories carried in that region and nowhere else -- the language bubble
    #: itself, and the thing the cross-language dimension exists to open.
    only: dict[str, int] = {}
    newsrooms_tracked: dict[str, int] = {}


class BalanceScope(DisplaySchema):
    """One population to count over."""

    stories: int = 0
    articles: int = 0
    newsrooms: int = 0
    #: How much of this population's political labelling is unbubble's own call
    #: rather than a fög measurement.
    #:
    #: This became the most important row on the page the moment we classified
    #: the six titles fög never measured: before, unrated coverage was visible as
    #: unrated and the reader could see the gap. Now every outlet carries a side,
    #: so a dashboard that only reported left/centre/right would silently present
    #: our judgement as measurement -- which is precisely the failure the whole
    #: fög sourcing exists to avoid (CLAUDE.md 1.3). If a quarter of the articles
    #: on the page are labelled by us, the page says so.
    editorial_articles: int = 0
    measured_articles: int = 0
    lean: LeanBreakdown = LeanBreakdown()
    regions: RegionBreakdown = RegionBreakdown()
    outlets: list[OutletTally] = []


class BalanceReport(DisplaySchema):
    """The page against the corpus it was drawn from.

    Two scopes rather than one, because a single set of numbers cannot answer
    the question that matters. "The page is 60% right-covered" means one thing
    if the corpus is 60% right-covered and the opposite if the corpus is 40%:
    the first is a faithful sample, the second is selection amplifying a skew.
    Only the comparison separates what Swiss media published from what unbubble
    chose to show.
    """

    page: BalanceScope = BalanceScope()
    corpus: BalanceScope = BalanceScope()
    #: The four classes the front-page selector balances across, as it saw them.
    balance_classes: dict[str, int] = {}
    generated_at: datetime | None = None
