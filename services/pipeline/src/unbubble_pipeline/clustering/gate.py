"""Whether a cluster is a story, and why.

The gate is what this product is named after (docs/sources.md 3.3): three newsrooms
are the right bar for "is there a comparison here" and the wrong one for a
bubble, which is by definition where fewer newsrooms went. Every relaxation
below is a case where the ordinary bar is not a standard but a standing
exclusion, and each one is bounded by what we actually track so it cannot
become a general loosening of the gate.

Pure on purpose. The first live run of the lower gate promoted 53 stories,
almost all football transfers, because all three of its edges were wrong at
once -- centre coverage, unrated coverage and one newsroom filing repeatedly --
and none of them could be exercised without running the asset against a
database. Everything this needs is passed in, so each edge is one test.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, FulltextStatus
from unbubble_core.models import Article
from unbubble_core.ratings import (
    one_sided,
    one_sided_floor,
    rated_on_side,
    reachable_floor,
    single_region,
    title_head,
)
from unbubble_core.schemas.media import LeanSide
from unbubble_core.sources import distinct_newsrooms
from unbubble_core.topics import sport_share

#: Why a cluster was held back, in the vocabulary the asset reports. A verdict
#: that merely said "no" would leave the run metadata unable to tell an
#: unsupported blind-spot claim from an ordinary thin cluster, and those are
#: different problems: one is a rule doing its job, the other is ingestion.
GateReason = Literal[
    "promoted",
    "one_sided_unsupported",
    "below_floor",
    "standing_column",
    "unreadable",
]


@dataclass(frozen=True)
class GateVerdict:
    """The gate's answer, with everything the caller would otherwise recompute."""

    promote: bool
    reason: GateReason
    #: Newsrooms this cluster reaches, syndication groups already collapsed.
    #: Carried rather than recounted because it is also the denormalised
    #: ``newsroom_count`` a promoted story keeps (docs/ARCHITECTURE.md 6).
    newsrooms: frozenset[uuid.UUID]
    #: The bar this cluster was actually held to: the lowest applicable floor.
    floor: int
    #: The single measured side that covered it, if there is one.
    side: LeanSide | None
    #: The single language region it surfaced in, if there is one.
    region: str | None


def decide(
    articles: list[Article],
    *,
    tracked_on_side: Mapping[str, int],
    tracked_in_region: Mapping[str, int],
    recurring_heads: Mapping[tuple[uuid.UUID, str], int],
    settings: Settings,
) -> GateVerdict:
    """Does this cluster clear the gate?

    ``tracked_on_side`` and ``tracked_in_region`` are how many newsrooms exist
    in our corpus per side of the fög cut and per language region. They are the
    reason a relaxation cannot turn into a loophole: a floor is never lowered
    below what is reachable, and never lowered past what we track.

    ``recurring_heads`` counts how often each (outlet, headline-head) pair has
    appeared, which is how a standing column is told from an event without a
    per-outlet list of column names that would rot on the first rename.
    """
    newsrooms = frozenset(distinct_newsrooms(articles))
    side = one_sided([a.outlet for a in articles], settings)
    region = single_region(a.language.value for a in articles)

    if len(articles) == 1:
        # A deliberate singleton. `group()` never emits a one-member cluster, so
        # anything of this size was chosen by `clustering.singletons` -- which
        # already applied the column, readability and connectedness filters and a
        # hard cap. Re-testing it against a newsroom count here would silently
        # discard the unrated ones: Republik has no fög rating, so `one_sided`
        # returns None for it and the ordinary floor of three would reject every
        # one of its stories, which is precisely the outcome keying eligibility
        # on clustering behaviour rather than on a rating was meant to avoid.
        floor = 1
    else:
        # The ordinary bar, then every reachable relaxation that applies, and the
        # lowest of them wins.
        floors = [settings.story_gate_min_newsrooms]
        if side is not None:
            # Two newsrooms on the side, or as many as we track there if that is
            # fewer. Under the +/-15 cut exactly one tracked title is left of
            # centre, so an unconditional two would not be a quality bar but a
            # standing exclusion of the entire left.
            side_floor = one_sided_floor(tracked_on_side.get(side, 0), settings)
            if rated_on_side([a.outlet for a in articles], side, settings) < side_floor:
                # Rejected outright rather than falling back to the ordinary bar:
                # a claim about one side of the spectrum resting on one measured
                # title is the unsourced assertion docs/product.md 1.3 forbids, and a
                # cluster whose rated coverage is that thin has nothing else to
                # say either.
                return GateVerdict(
                    False, "one_sided_unsupported", newsrooms, side_floor, side, region
                )
            floors.append(side_floor)
        if region is not None:
            # A story that surfaced in one language region only is the same kind
            # of finding as a one-sided one (docs/product.md 1.4), and the ordinary
            # three-newsroom bar is unreachable in two of the three regions: we
            # track seven German-language newsrooms against two French and two
            # Italian. German-only clusters are unaffected, because German can
            # reach three.
            floors.append(
                reachable_floor(settings.story_gate_min_newsrooms, tracked_in_region.get(region, 0))
            )
        floor = min(floors)

    if len(newsrooms) < floor:
        return GateVerdict(False, "below_floor", newsrooms, floor, side, region)

    # A story resting on a single newsroom is admitted only when it is not one of
    # that outlet's standing columns. Half the WOZ's output is a recurring format
    # -- Politour, Leser:innenbriefe, Diese Woche, Auf allen Kanälen -- and
    # promoting those would fill the left of the spectrum with event listings and
    # letters pages while spending review attention and model calls on them. Only
    # single-newsroom stories are checked: an event two newsrooms independently
    # covered is news whatever either of them called it.
    if len(newsrooms) == 1:
        # The cluster's first article stands for it. With one newsroom that is
        # almost always the only article there is.
        lone = articles[0]
        if recurring_heads.get((lone.outlet_id, title_head(lone.title)), 0) > 1:
            return GateVerdict(False, "standing_column", newsrooms, floor, side, region)
        # And it has to be readable. With one article there is nothing else to
        # write the story from, so a teaser or a purged body leaves a page that
        # can never say more than its own headline. "Fotokolumne: Heimspiel" -- a
        # photo column with no body text at all -- was promoted before this check
        # existed. A multi-newsroom story is different: the others carry it.
        if lone.fulltext_status != FulltextStatus.FETCHED:
            return GateVerdict(False, "unreadable", newsrooms, floor, side, region)

    return GateVerdict(True, "promoted", newsrooms, floor, side, region)


@dataclass(frozen=True)
class Kinds:
    """Articles sorted by where they may go (docs/decisions/0023)."""

    #: Found and grow stories.
    reports: tuple[Article, ...]
    #: Count towards a founding when the model places them on its occurrence;
    #: otherwise commentary and debate voices.
    perspectives: tuple[Article, ...]
    #: Go nowhere.
    discards: tuple[Article, ...]
    #: Not read yet, or the classifier failed on them. Held, never guessed:
    #: treating one as a report would let a classifier outage decide what
    #: founds a story.
    unclassified: tuple[Article, ...]


def by_kind(articles: Iterable[Article]) -> Kinds:
    groups: dict[ArticleKind | None, list[Article]] = {kind: [] for kind in ArticleKind}
    groups[None] = []
    for article in articles:
        groups[article.kind].append(article)
    return Kinds(
        reports=tuple(groups[ArticleKind.REPORT]),
        perspectives=tuple(groups[ArticleKind.PERSPECTIVE]),
        discards=tuple(groups[ArticleKind.DISCARD]),
        unclassified=tuple(groups[None]),
    )


#: Check B's relations under which a perspective found beside the reports is
#: coverage of their occurrence: the occurrence itself (the classifier's
#: errors lean towards calling a report a perspective) or commentary on it.
#: A new or different occurrence, or a piece on the general subject, is not.
FOUNDING_RELATIONS = frozenset({"same_event", "commentary"})


def founding_members(
    reports: Sequence[Article],
    perspectives: Sequence[Article],
    relations: Mapping[uuid.UUID, str] | None,
) -> list[Article]:
    """What a new story is founded on: its reports, and the perspectives on their occurrence.

    A story needs a report, because the report is what defines the
    occurrence: two commentaries on one subject once founded
    ``armeechef-suessli-verbreitete-fixpreis-luege`` as an event story.
    Without a report there is nothing to found. A perspective then counts
    like any member, towards the gate and on the page, only when check B
    placed it on that occurrence. ``relations`` is None when the check does
    not run, and then only the reports count (the owner's rule, 2026-09-30).
    """
    if not reports:
        return []
    confirmed = [
        p
        for p in perspectives
        if relations is not None and relations.get(p.id) in FOUNDING_RELATIONS
    ]
    return [*reports, *confirmed]


def is_sport(urls: Iterable[str], settings: Settings) -> bool:
    """Whether this cluster is the one topic the product excludes.

    Read off the publisher's own section path, so it costs no model call and is
    auditable by reading the address (docs/project-status.md 10 (open item 11)).

    Separate from `decide` because of where it applies: it is asked only of
    clusters that are about to become *new* stories. A cluster that continues an
    existing story is past that question -- dropping its new members would leave
    a published page frozen at the coverage it happened to have when the rule
    was introduced.
    """
    return settings.topic_filter_sport and sport_share(urls) >= settings.sport_share_threshold


def sport_may_join(
    candidate_urls: Iterable[str], founder_urls: Iterable[str], settings: Settings
) -> bool:
    """Whether articles may join a story without carrying sport past `is_sport`.

    The gate asks `is_sport` only of a cluster about to become a story. A story
    founded on news about a match -- a protest in the stands -- then took in
    the match reports twice on 2026-10-16: by tracking, which a model reads as
    the same occasion, and as a fragment joining the story minted in the same
    run. So whatever joins a story is held to the same share: sport joins only
    a story that is itself sport by its founders, which the gate never mints
    and which therefore only exists from before the rule.
    """
    if not settings.topic_filter_sport or not is_sport(candidate_urls, settings):
        return True
    return is_sport(founder_urls, settings)


__all__ = [
    "FOUNDING_RELATIONS",
    "GateReason",
    "GateVerdict",
    "Kinds",
    "by_kind",
    "decide",
    "founding_members",
    "is_sport",
    "sport_may_join",
]
