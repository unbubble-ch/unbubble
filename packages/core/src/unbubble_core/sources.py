"""Collapsing a story's articles to the newsrooms that actually covered it.

This is the story gate's counting rule (CLAUDE.md 3.3) and it lives here, in
the shared package, because three different places need the same answer: the
pipeline decides whether a cluster clears the gate, it denormalises
``newsroom_count`` onto the story, and the API renders one row per source on
the story page. Three implementations of "count each syndication group once"
produced a page headed "11 Artikel, 8 Redaktionen" above a list of seven rows.

The rule also has to be deterministic. The earlier pipeline version skipped an
article whose syndication group it had already seen, but a *later* article could
still add that newsroom, so whether Blick and Watson -- which both ran the same
wire text -- collapsed into one newsroom or counted as two depended on the order
rows came back from the database. Grouping in publication order fixes that and
gives the representative article a meaning: whoever published first.
"""

import uuid
from dataclasses import dataclass, field

from unbubble_core.models import Article, Outlet


@dataclass
class SourceGroup:
    """One counted newsroom's contribution to a story."""

    #: The masthead representing this newsroom here.
    outlet: Outlet
    #: Its earliest article: what the story page shows, and who reported first.
    article: Article
    #: Further articles from the same newsroom -- follow-ups, later editions.
    #: Additional reporting, but not an additional voice.
    more: list[Article] = field(default_factory=list)
    #: The same text under other mastheads. Not coverage at all: a wire story
    #: republished by five titles is one newsroom's work, and presenting it as
    #: five is the illusion of plural coverage this product exists to expose.
    syndicated: list[Article] = field(default_factory=list)

    @property
    def newsroom_id(self) -> uuid.UUID:
        return self.outlet.newsroom_id


def group_sources(articles: list[Article]) -> list[SourceGroup]:
    """One group per newsroom that covered the story, oldest first.

    Every article ends up in exactly one group, so nothing is hidden by the
    collapsing: it is either a group's representative, a further piece from that
    newsroom, or a copy of that group's text under another masthead.

    A newsroom that only republished someone else's text therefore does not get
    a group of its own. That is the intended reading: it did not cover the
    story, it carried it.
    """
    ordered = sorted(
        articles,
        # `published_at` is nullable, and None must sort last rather than blow
        # up the comparison. The id breaks ties so the result never depends on
        # the order rows arrived in.
        key=lambda a: (a.published_at is None, a.published_at, str(a.id)),
    )
    groups: list[SourceGroup] = []
    by_syndication: dict[uuid.UUID, SourceGroup] = {}
    by_newsroom: dict[uuid.UUID, SourceGroup] = {}

    for article in ordered:
        syndication = article.syndication_group_id
        known = by_syndication.get(syndication) if syndication is not None else None
        if known is not None:
            # The same newsroom publishing its own text twice is a follow-up,
            # not syndication; without this the story page said "same text also
            # at SRF News" inside the SRF News row.
            target = (
                known.more if article.outlet.newsroom_id == known.newsroom_id else known.syndicated
            )
            target.append(article)
            continue

        group = by_newsroom.get(article.outlet.newsroom_id)
        if group is not None:
            group.more.append(article)
            if syndication is not None:
                by_syndication[syndication] = group
            continue

        group = SourceGroup(outlet=article.outlet, article=article)
        groups.append(group)
        by_newsroom[article.outlet.newsroom_id] = group
        if syndication is not None:
            by_syndication[syndication] = group

    return groups


def distinct_newsrooms(articles: list[Article]) -> set[uuid.UUID]:
    """The newsrooms the story gate counts."""
    return {group.newsroom_id for group in group_sources(articles)}
