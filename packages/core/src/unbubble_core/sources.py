"""Collapsing a story's articles to the newsrooms that actually covered it.

This is the story gate's counting rule (docs/sources.md 3.3) and it lives here, in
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

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.enums import ArticleKind
from unbubble_core.models import Article, Outlet

__all__ = [
    "SourceGroup",
    "count_articles",
    "distinct_newsrooms",
    "group_sources",
    "is_confirmed_commentary",
    "mastheads_by_language",
    "newsrooms_by_language",
    "tracked_newsrooms",
]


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
    #: The same text from the *same* newsroom under a new headline and URL,
    #: keyed by the article it duplicates. Not a second article at all -- the
    #: publisher re-ran its own piece -- so it must not become a second card.
    #:
    #: Keyed rather than a flat list because a newsroom can do this to more than
    #: one of its pieces in a single story, and SRF did exactly that here: two
    #: articles, each re-run under a new headline. A flat list put both alternate
    #: headlines under whichever card happened to be first, so one card claimed
    #: the other's title.
    republished: dict[uuid.UUID, list[Article]] = field(default_factory=dict)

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
    #: The first article seen for each syndication group: what later copies of
    #: that same text are copies *of*.
    first_of_text: dict[uuid.UUID, Article] = {}

    for article in ordered:
        syndication = article.syndication_group_id
        # Both conditions in one guard so the type checker can see that
        # `syndication` is a real id wherever `known` exists.
        if syndication is not None and (known := by_syndication.get(syndication)) is not None:
            # Being in a syndication group means "the same text", so a member
            # from the same newsroom is a *republication*, not a follow-up.
            # This used to land in `more`, which the story page renders as its
            # own card -- so SRF appeared twice with two headlines over one
            # article, which is exactly the inflated coverage this product
            # exists to expose, committed by us.
            #
            # `more` keeps its meaning: another piece from this newsroom, with
            # text of its own. That still earns a card.
            if article.outlet.newsroom_id == known.newsroom_id:
                original = first_of_text[syndication]
                known.republished.setdefault(original.id, []).append(article)
            else:
                known.syndicated.append(article)
            continue

        group = by_newsroom.get(article.outlet.newsroom_id)
        if group is not None:
            group.more.append(article)
            if syndication is not None:
                by_syndication[syndication] = group
                first_of_text[syndication] = article
            continue

        group = SourceGroup(outlet=article.outlet, article=article)
        groups.append(group)
        by_newsroom[article.outlet.newsroom_id] = group
        if syndication is not None:
            by_syndication[syndication] = group
            first_of_text[syndication] = article

    return groups


def distinct_newsrooms(articles: list[Article]) -> set[uuid.UUID]:
    """The newsrooms the story gate counts."""
    return {group.newsroom_id for group in group_sources(articles)}


def mastheads_by_language(articles: list[Article]) -> dict[str, dict[uuid.UUID, list[str]]]:
    """Per language region, each newsroom that published there and its mastheads' names.

    The names are what a text may call the newsroom: «Tages-Anzeiger», not
    the newsroom's own «Tamedia Redaktion». A writer shown the newsroom names
    wrote them, and the check that holds it to the outlets it was given then
    found none of them. The grouping is the newsroom's, as everywhere: two
    mastheads of one newsroom in one region are one newsroom there.

    A newsroom counts in every language it published in, not only in the
    language of the article that happens to represent its group. Watson and
    watson Romandie are one newsroom; grouped, the French masthead disappears
    behind the German representative, and both the writer's coverage list and
    the region map then said «Romandie: keine Redaktion» while a watson
    Romandie card sat on the same page. Copies of one text under another
    masthead are left out, as everywhere else: a translation is coverage, a
    syndicated copy is not.
    """
    by_language: dict[str, dict[uuid.UUID, list[str]]] = {}
    for group in group_sources(articles):
        for article in (group.article, *group.more):
            names = by_language.setdefault(article.language.value, {}).setdefault(
                group.newsroom_id, []
            )
            if article.outlet.name not in names:
                names.append(article.outlet.name)
    return by_language


def newsrooms_by_language(articles: list[Article]) -> dict[str, set[uuid.UUID]]:
    """Which newsrooms published in which language region, over every piece.

    `mastheads_by_language` without the names: the one rule for who counts
    where, so the region map and the writer's coverage list cannot disagree.
    """
    return {
        language: set(newsrooms) for language, newsrooms in mastheads_by_language(articles).items()
    }


def count_articles(articles: list[Article]) -> int:
    """How many pieces the story holds, for "7 Artikel, 3 Redaktionen".

    A copy of one text under another masthead still counts -- that a Tamedia
    piece appears as four articles from four titles is the point the number
    makes. A newsroom's *own* re-publication of its text under a new headline
    does not: SRF ran one bus-crash ticker under seven URLs in ten hours, and
    "27 Artikel" for what a reader would count as twenty overstates coverage
    in the product's own voice.
    """
    republished = sum(
        len(copies) for group in group_sources(articles) for copies in group.republished.values()
    )
    return len(articles) - republished


def is_confirmed_commentary(article: Article) -> bool:
    """Whether an article is the kind of piece that may stand beside a story.

    A commentary link is shown only for a ``perspective``: commentary,
    analysis, essay, explainer, interview about a subject (docs/decisions/0023).
    Ordinary reports about Swiss Life, Skyguide, BLS and Volkswagen once all
    matched a Swiss Post story on the generic subject of job cuts, which is
    why a link needs a label at all. The label was the opinion bit until the
    kind existed; it answered the wrong question, leaving most analyses and
    interviews linked nowhere while letting advertisements headed «Meinung»
    through. An article without a kind is not confirmed: nobody has read it.

    A report is shown too, because the linker admits one only where check B
    placed it on that story's occurrence as commentary: a legacy piece or a
    portrait a news desk filed on the day (decision 0027). That rule lives in
    the linker's candidate query, which is the only writer of links; links to
    reports from before it exist only on stories retracted in the alpha reset
    (12 rows on 2026-10-02). A discard is never shown.

    Keeping this decision in one helper makes the linker, the release
    snapshot, synthesis and the balance audit agree on which links are real.
    """
    return article.kind in (ArticleKind.PERSPECTIVE, ArticleKind.REPORT)


def shows_opinion_mark(article: Article) -> bool:
    """Whether a reader sees «Meinung» on this article.

    Only a ``perspective`` the opinion label calls opinion (owner decision
    2026-10-02). The two labels come from separate calls, and on their own the
    opinion label also marked Weltwoche Daily bundles, quizzes, polls and
    satire listicles that the kind call had already filed as report or
    discard: 23 of 221 marks, 10 %, in a sample of 4,772 primaries
    (docs/evaluations/2026-10-02-opinion-flag.md). A piece that reports an
    occurrence is not an argued position, whatever its headline. An article
    without a kind has not been read and is not marked.

    The stored ``is_opinion`` is left alone: the commentary linker and the
    debate gate read it for their own questions, and this is a rule about
    what is shown, applied where the API maps an article for display.
    """
    return article.kind is ArticleKind.PERSPECTIVE and article.is_opinion is True


def tracked_newsrooms(session: Session) -> dict[str, int]:
    """How many newsrooms unbubble follows in each language region.

    One denominator, two questions that must not disagree. The story gate uses
    it for the language floor -- a French-only story promotes at two newsrooms
    because three is more than we track there -- and the region map uses it to
    shade a region by share rather than count, so that "both Romandie newsrooms
    covered this" does not read as indifference the way "2" beside a German 7
    would.

    Counted as distinct newsrooms rather than outlets, because Blick publishes
    in two languages from one newsroom. **Active outlets only**: a deactivated
    outlet is not polled, so it can never contribute an article, and counting it
    raises a floor nothing can reach. The two copies of this query disagreed on
    exactly that point, which cost nothing while every outlet was active and
    would have silently raised the gate for a region the moment one was not.
    """
    rows = session.execute(
        select(Outlet.language, func.count(func.distinct(Outlet.newsroom_id)))
        .where(Outlet.active.is_(True))
        .group_by(Outlet.language)
    ).all()
    tracked = {language.value: count for language, count in rows}
    if not tracked:
        # Zero tracked newsrooms is an unseeded database, not a fact about
        # Swiss media, and it would read as one in every denominator above.
        raise RuntimeError("no active outlets: reference data has not been seeded")
    return tracked
