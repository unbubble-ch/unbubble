"""The self-audit: what the front page actually shows, counted.

docs/product.md 8.2b already commits the page to printing its own balance counts,
"because that claim is worth more as a number a reader can check than as a
promise here". This is that argument taken to its conclusion: a product whose
thesis is that coverage has measurable bias has no standing to be unmeasured
itself.

Everything here is a **count of what we selected**, never a judgement. The
political buckets come from the fög study through `ratings.bucket_of`, the way
every other lean on the site does, and an unrated title is reported as unrated
rather than folded into the middle (docs/product.md 1.3).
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
    indifference in the Romandie (docs/product.md 8.2).
    """

    articles: dict[str, int] = {}
    stories: dict[str, int] = {}
    #: Stories carried in that region and nowhere else -- the language bubble
    #: itself, and the thing the cross-language dimension exists to open.
    only: dict[str, int] = {}
    newsrooms_tracked: dict[str, int] = {}


class AnalysisBreakdown(DisplaySchema):
    """How much source material supports the within-article bias checks.

    These are coverage counts, not scores for how biased an article is. Textual
    omissions and framing observations are contextual findings and cannot be
    added together as though unlike claims were one quantity.
    """

    #: Extraction based on retrieved article text that was not truncated by the
    #: analysis input limit. Retrieval does not prove the publisher served every
    #: part of the article.
    retrieved_text_articles: int = 0
    #: Extraction based on a teaser/title, or on input truncated at our limit.
    limited_input_articles: int = 0
    #: Linked articles without a structured extraction.
    unanalysed_articles: int = 0
    #: Articles carrying paragraph-referenced framing evidence.
    framing_evidence_articles: int = 0
    #: Articles with a basic extraction but no usable paragraph-grounded
    #: framing evidence.
    basic_framing_articles: int = 0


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
    #: fög sourcing exists to avoid (docs/product.md 1.3). If a quarter of the articles
    #: on the page are labelled by us, the page says so.
    editorial_articles: int = 0
    measured_articles: int = 0
    analysis: AnalysisBreakdown = AnalysisBreakdown()
    #: A story with one reporting newsroom and no confirmed commentary.
    unique_perspective_stories: int = 0
    multiple_perspective_stories: int = 0
    lean: LeanBreakdown = LeanBreakdown()
    regions: RegionBreakdown = RegionBreakdown()
    outlets: list[OutletTally] = []


class BalanceReport(DisplaySchema):
    """What the front page shows, counted.

    One scope, not two. This used to carry a `corpus` scope beside `page` on the
    argument that "the page is 60% right-covered" means something different
    against a corpus that is 60% right-covered than against one that is 40% --
    a faithful sample versus selection amplifying a skew.

    That argument is sound and the field still lost its place. The dashboard's
    job is to let a reader audit what we put in front of them, and a second set
    of numbers describing stories no reader ever saw invites precisely the
    confusion the audit exists to remove -- including from us: the first reading
    of "balance got worse" in this project came from quoting corpus composition
    at a question about page selection. Removed here rather than merely hidden
    in the template, so it cannot quietly come back as a chart.

    The pool a story was drawn from is still reported, where it belongs: as
    `balance_classes`, which is what the selector actually had to choose from.
    """

    page: BalanceScope = BalanceScope()
    #: The classes the front-page selector balances across, as it saw them --
    #: the "we showed two left-only stories" against "two was all there was"
    #: distinction that a page count alone cannot make.
    balance_classes: dict[str, int] = {}
    generated_at: datetime | None = None
