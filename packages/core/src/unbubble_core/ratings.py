"""Reading an outlet's measured ratings.

Shared rather than living in the API, because the synthesis pipeline needs the
same answer: the Stage 2 prompt is asked to write "rechts eingestufte Medien wie
die Weltwoche", and it can only do that if each extract block states which side
of the scale that outlet was measured on. Deriving the bucket in two places
would eventually let the prompt group an outlet one way while the coverage bar
beside it says another.
"""

from collections.abc import Iterable

from unbubble_core.config import Settings
from unbubble_core.enums import RatingDimension
from unbubble_core.models import Outlet, OutletRating
from unbubble_core.schemas.media import LeanSide

__all__ = [
    "bucket_of",
    "is_blind_spot",
    "is_editorial",
    "lean_of",
    "lean_rating_of",
    "one_sided",
    "one_sided_floor",
    "rated_on_side",
    "reachable_floor",
    "single_region",
    "title_head",
]


def lean_of(outlet: Outlet) -> float | None:
    """The outlet's measured left-right position, or None if never measured."""
    for rating in outlet.ratings:
        if rating.dimension == RatingDimension.LEFT_RIGHT:
            return rating.value
    return None


def lean_rating_of(outlet: Outlet) -> OutletRating | None:
    """The left-right rating row itself, so callers can read its provenance.

    `lean_of` gives the number and `bucket_of` gives the side; neither can say
    *who says so*, and that is the difference between a fög measurement and
    unbubble's own classification. Anything that puts a lean in front of a
    reader needs the third answer (docs/product.md 1.3).
    """
    for rating in outlet.ratings:
        if rating.dimension == RatingDimension.LEFT_RIGHT:
            return rating
    return None


def is_editorial(rating: OutletRating | None) -> bool:
    """Whether this classification is unbubble's own rather than a study's."""
    return rating is not None and rating.value is None and rating.side is not None


def bucket_of(outlet: Outlet, settings: Settings) -> LeanSide | None:
    """Which side of the scale an outlet sits on, or None if unclassified.

    The one place the thresholds are applied -- and the one place a rating
    without a number is read.

    A fög rating carries a position on a -100..+100 axis and the side is derived
    from it. unbubble's own classification carries a side and no number, because
    a number would be invented precision and would be indistinguishable from a
    measured one in every query that reads this table. Both answer "which side",
    which is what this function is for; `is_editorial` answers "who says so",
    which is what the display needs.
    """
    rating = lean_rating_of(outlet)
    if rating is None:
        return None
    if rating.value is None:
        side = rating.side
        return side if side in ("left", "centre", "right") else None  # type: ignore[return-value]
    if rating.value <= settings.lean_left_max:
        return "left"
    if rating.value >= settings.lean_right_min:
        return "right"
    return "centre"


def one_sided(outlets: list[Outlet], settings: Settings) -> LeanSide | None:
    """The single measured side that covered this, or None if more than one did.

    The premise of the story gate is that three newsrooms make a comparison
    worth publishing (docs/sources.md 3.3). That is right for the ordinary case and
    backwards for the interesting one: a story carried by two left-rated titles
    and nobody else is not weak coverage, it is a **measured blind spot on one
    side of the spectrum** -- exactly what this product exists to surface. The
    standard gate suppresses precisely those, because a bubble is by definition
    where fewer newsrooms went.

    "One-sided" requires every *rated* covering outlet to sit on the same side.
    Unrated outlets do not break it -- fög measured no Italian title, so counting
    RSI as an opposing side would be an assertion the study never made -- but
    they do not establish it either: a cluster with no rated outlet at all has no
    measured side and returns None.

    Centre coverage does break it. A story the centre carried is not a story one
    wing carried alone, whatever the count.
    """
    # One vote per newsroom, not per article. The caller passes an outlet for
    # every article in the cluster, so Blick publishing three pieces arrived here
    # as three left-rated outlets and satisfied the two-rated rule by itself --
    # which is how "only the left covered this" got asserted from a single
    # masthead. Deduplicated on newsroom id, matching what the gate counts, and
    # falling back to the outlet's own identity for outlets built without one.
    seen: dict[object, Outlet] = {}
    for outlet in outlets:
        key = outlet.newsroom_id
        seen.setdefault(key, outlet)
    buckets = [bucket_of(outlet, settings) for outlet in seen.values()]
    sides = {bucket for bucket in buckets if bucket is not None}
    if len(sides) != 1:
        return None
    side = sides.pop()
    if side not in ("left", "right"):
        return None
    return side


def rated_on_side(outlets: Iterable[Outlet], side: LeanSide, settings: Settings) -> int:
    """How many distinct newsrooms on `side` are among these outlets.

    Newsrooms, not outlets: the caller passes one outlet per *article*, so an
    outlet publishing three pieces would otherwise count three times. That is
    not hypothetical -- it is how Blick, filing repeatedly, once satisfied a
    two-newsroom rule by itself and promoted 53 football-transfer clusters as
    left-only findings.
    """
    seen: dict[object, Outlet] = {}
    for outlet in outlets:
        key = outlet.newsroom_id
        seen.setdefault(key, outlet)
    return sum(1 for outlet in seen.values() if bucket_of(outlet, settings) == side)


def reachable_floor(desired: int, tracked: int) -> int:
    """`desired` newsrooms, or all the ones we track if we track fewer.

    A bar nothing can meet is not a quality standard, it is a standing exclusion,
    and this codebase has now found the same mistake twice in two different
    dimensions:

    * **Political.** Under the +/-15 cut exactly one tracked title sits left of
      centre -- the WOZ at -80 -- and SonntagsBlick, the only other measured title
      left of the cut, cannot be ingested at all: sonntagsblick.ch redirects to
      blick.ch, its articles carry no distinguishing URL, and every entry in
      Blick's news sitemap declares `<news:name>BLICK</news:name>`. So "two left
      newsrooms" would silently delete the entire left of the spectrum.
    * **Linguistic.** The ordinary gate wants three newsrooms, and when this was
      written we tracked seven German-language newsrooms against two French and
      two Italian. So a French-only or Italian-only story could never exist --
      measured, 19 French-only and 14 Italian-only clusters sat at exactly two
      newsrooms and were held back, while every one of the 103 single-region
      stories that did promote was German. The cross-language dimension
      docs/product.md 1.1 calls the differentiator no competitor offers was
      unreachable in two of its three directions.

      **The French half has since self-corrected, which is the intended
      behaviour rather than a regression.** We now track four Romandie newsrooms
      (RTS, Le Temps, Le Courrier and Blick Romandie), so `fr` returns the
      desired 3 and French-only stories face the ordinary gate -- they can now
      actually clear it. Italian is still two, so `it` still floors at 2.

    Both are the same shape, so they share one function. It is self-correcting in
    both: track a second left-of-cut title, or a third Romandie newsroom, and the
    floor rises back to the desired value on its own.
    """
    return max(1, min(desired, tracked))


def one_sided_floor(tracked_on_side: int, settings: Settings) -> int:
    """How many newsrooms a one-sided story needs, given how many we track there.

    Normally two: one measured title is a data point, not a pattern, and
    asserting a blind spot from it is the unsourced claim docs/product.md 1.3 forbids.
    Bounded by what is reachable -- see `reachable_floor` for why that matters.
    """
    return reachable_floor(settings.story_gate_one_sided_min_newsrooms, tracked_on_side)


def single_region(languages: Iterable[str]) -> str | None:
    """The one language region all of this coverage sits in, or None.

    The linguistic mirror of `one_sided`, and it exists for the same reason: a
    story that surfaced in only one language region is a bubble in exactly the
    sense this product is named after (docs/product.md 1.4), and the ordinary gate
    suppressed those hardest in the two regions where we track fewest newsrooms.

    Unlike `one_sided` there is nothing to abstain on. Every article has a
    language, so a single-region cluster is a fact rather than an inference, and
    no equivalent of the unrated-outlet caveat is needed.
    """
    seen = set(languages)
    return seen.pop() if len(seen) == 1 else None


def title_head(title: str) -> str:
    """The recurring part of a headline: everything before the first colon.

    Swiss papers name their standing columns this way -- "Politour",
    "Leser:innenbriefe", "Auf allen Kanälen: ...", "Interessante Welt: ...",
    "Kommentar: ..." -- so the head repeats week after week while the tail
    changes. That makes recurrence detectable without a per-outlet list of
    column names, which would rot the moment a paper renamed one.

    Length does not work as a substitute, which is why this exists: measured over
    the WOZ corpus, Politour runs 963 to 2629 characters and a real Kommentar
    3098, so any length floor either admits the listings or cuts the commentary.
    """
    head, _, _ = title.partition(":")
    return " ".join(head.split()).casefold()


#: Rated newsrooms a blind-spot claim needs behind it. Inferring "the left is
#: ignoring this" from a single measured outlet would be an unsourced assertion,
#: which is the one thing this product must not make (docs/product.md 1.3).
MIN_RATED_FOR_LEAN_CLAIM = 2


def is_blind_spot(
    *,
    side: int,
    opposite: int,
    centre: int,
    unique_perspective: bool = False,
) -> bool:
    """Whether "`side` is not covering this" is a claim we can actually make.

    Counts are *newsrooms*, syndication already collapsed. Lives here, beside
    the bucketing it depends on, because it was implemented twice and the copies
    disagreed -- the same drift `lean_of` and `bucket_of` exist to prevent, and
    the front-page section rule and the card badge were the two places.

    The API's copy had only the last of these four conditions, so the badge fired
    whenever the left was absent and any two rated newsrooms were present. On the
    live page that put "Für Linksleser" on all nine cards of the big-stories row,
    including stories carried by five centrist newsrooms and one right-rated one
    -- a claim the byline list printed underneath it disproves.

    Four conditions, each earned:

    * The side really is absent. Anything else makes the heading false outright.
    * Somebody identifiable is on the other side. Centre-only coverage used to
      qualify, and at the +/-15 cut, where five of eight rated titles are centre,
      that made most stories satisfy "the left is not covering this" *and* "the
      right is not covering this" at once -- both sections filling with the same
      stories under opposite captions.
    * The other side is at least as present as the centre. Without it the section
      fills with broadly-covered international stories that are really centre
      stories; measured, 77 stories qualified where 23 do now.
    * Two rated newsrooms behind the claim, unless the story is a deliberate
      single-source one -- there the single newsroom *is* the whole observation
      rather than an extrapolation from part of it.
    """
    if side:
        return False
    if opposite < 1:
        return False
    if opposite < centre:
        return False
    return unique_perspective or opposite + centre >= MIN_RATED_FOR_LEAN_CLAIM
