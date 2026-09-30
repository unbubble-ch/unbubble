"""Finding the copies of one text that are wearing several mastheads.

Tamedia runs a shared central newsroom whose articles appear under many
mastheads. Counting that once is what makes "7 Artikel, 3 Redaktionen" honest,
and surfacing it is itself a media-literacy feature (docs/product.md 1.2).

The same machinery also collapses a newsroom's *own* re-publications. A live
piece re-headlined under a new URL is the same text wearing a new slug, and
before `update_chain_edges` existed each version was a separate article: SRF's
bus-crash ticker became seven cards, seven members for the clusterer to score,
and "27 Artikel" on a page a reader would count at twenty
(docs/decisions/0011).
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.models import Article, ArticleContent
from unbubble_core.vectors import VectorStore
from unbubble_pipeline.clustering.grouping import Edge


def near_duplicate_edges(
    store: VectorStore,
    by_id: dict[uuid.UUID, Article],
    vectors: Mapping[uuid.UUID, list[float]],
    settings: Settings,
    window_start: datetime,
) -> list[Edge]:
    """Pairs close enough to be the same text rather than the same event.

    Found the same way clusters are, but at a much higher threshold and only
    within one language: a translation is coverage of the same event, not a
    syndicated copy of the same text.
    """
    edges: list[Edge] = []
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for article_id, vector in vectors.items():
        article = by_id[article_id]
        for hit in store.neighbours(
            vector,
            limit=15,
            since=window_start,
            exclude_article_id=article_id,
            score_threshold=settings.syndication_similarity_threshold,
        ):
            other = by_id.get(hit.article_id)
            if other is None or other.language != article.language:
                continue
            key = (min(article_id, hit.article_id), max(article_id, hit.article_id))
            if key in seen:
                continue
            seen.add(key)
            edges.append(Edge(a=key[0], b=key[1], score=hit.score))
    return edges


#: A headline word long enough to be content rather than grammar. Five
#: letters keeps "der", "les", "und", "dans" out and "Xhaka", "Lucens",
#: "SpaceX" in.
_HEADLINE_WORD = re.compile(r"\w{5,}")


def body_names_headline(title: str, body: str) -> bool:
    """Whether a stored body says anything its headline says.

    A body is evidence of which piece an article is only if it is that
    piece's text. Extraction sometimes stores something else: the
    Weltwoche's comment policy, a Blick promo for a hockey tipping game, an
    author box, the "Jetzt folgen" text under a video. Two articles holding
    the same such block are not one text, and treating them as one made the
    Blick video of a SpaceX launch a syndicated copy of a Blick video about
    the neutrality vote, which then followed it into that story.

    Measured on production (2026-09-29): 2398 articles share a byte-identical
    body with another, and 100 of them carry a headline none of whose words
    of five or more letters appears in that body. They include all 41
    Weltwoche pages sharing its comment-policy block, the ten Blick hockey
    pages sharing a promo, watson's sport-ticker shells and the two Blick
    videos above. The genuine pieces among them are mostly one Le Temps essay
    under one headline at two URLs, which the near-duplicate pass joins on
    its own. A headline with no such word says nothing either way and is not
    held against the body.
    """
    words = {word.casefold() for word in _HEADLINE_WORD.findall(title)}
    if not words:
        return True
    folded = body.casefold()
    return any(word in folded for word in words)


def identical_text_edges(
    bodies: Mapping[uuid.UUID, str], titles: Mapping[uuid.UUID, str]
) -> list[Edge]:
    """Edges between articles whose stored full text is identical.

    Scored 1.0 so they clear any threshold: there is nothing probabilistic about
    two rows holding the same characters.

    This is the case the embedding pass cannot see: it compares title and
    teaser, and a publisher re-headlining its own article changes exactly those
    and nothing else. SRF ran one piece under "Warum der Ruf nach Wahlen ...
    kaum verfaengt" and again as "Wie die Ukraine und ihr Praesident zu Wahlen
    stehen" -- byte-identical text, new slug, new row, two cards on the story
    page.

    Whitespace is collapsed before hashing, because a re-render can change line
    wrapping without changing a word. Nothing else is normalised -- if the text
    differs at all it is a different piece, and merging on a fuzzy hash is what
    the embedding pass is already for. An article whose body does not name
    anything its headline names takes no part (`body_names_headline`): the
    characters are identical, but they are not its text.
    """
    digests: dict[str, list[uuid.UUID]] = defaultdict(list)
    for article_id, fulltext in bodies.items():
        title = titles.get(article_id)
        if title is not None and not body_names_headline(title, fulltext):
            continue
        digest = hashlib.sha256(" ".join(fulltext.split()).encode()).hexdigest()
        digests[digest].append(article_id)

    edges: list[Edge] = []
    for members in digests.values():
        if len(members) < 2:
            continue
        # A star from the first member is enough: union-find closes the group.
        first, *rest = sorted(members)
        edges.extend(Edge(a=first, b=other, score=1.0) for other in rest)
    return edges


#: A run of at least six digits in a URL path. Blick (`-id22249217.html`), NZZ
#: (`ld.10023365`), watson (`/474196443-`) and Tamedia (`-494245568096`) all
#: carry the article's own id this way, and it survives a re-headlining.
#: Six digits keeps dates and section numbers out.
_URL_ARTICLE_ID = re.compile(r"\d{6,}")
#: Word shingle length for the body overlap. Five words is long enough that a
#: shared shingle is a shared sentence fragment, not a shared idiom.
_SHINGLE = 5


def url_article_id(url: str) -> str | None:
    """The publisher's own article id, if the URL carries one.

    The longest digit run in the path, on the observation that every outlet
    that keeps an id in the URL makes it the longest number there. Only ever
    compared between two URLs of the *same* outlet, so a coincidence across
    publishers cannot join anything.
    """
    runs: list[str] = _URL_ARTICLE_ID.findall(urlsplit(url).path)
    if not runs:
        return None
    return max(runs, key=len)


def _shingles(text: str) -> set[str]:
    words = text.split()
    return {" ".join(words[i : i + _SHINGLE]) for i in range(max(0, len(words) - _SHINGLE + 1))}


def body_overlap(a: str, b: str) -> float:
    """Jaccard similarity of two bodies over word 5-grams.

    An updated ticker keeps most of its earlier text, so the overlap is high; two
    different pieces on one event by one newsroom share vocabulary but not
    sentences, so it is low. Cheap enough to run on every same-outlet pair the
    embedding retrieved.
    """
    left, right = _shingles(a), _shingles(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def update_chain_edges(
    store: VectorStore,
    by_id: dict[uuid.UUID, Article],
    vectors: Mapping[uuid.UUID, list[float]],
    bodies: Mapping[uuid.UUID, str],
    settings: Settings,
    window_start: datetime,
) -> list[Edge]:
    """Pairs that are one newsroom's article and its own later version.

    Retrieved like near-duplicates, at a lower bar, and restricted to one
    outlet and one language within ``update_chain_hours``. The lower bar alone
    would be dangerous -- two *different* French articles on one event measured
    0.953 and 0.959 -- so a pair is confirmed only by a shared URL article id or
    by bodies that overlap at least ``update_chain_body_overlap_min``. Both are
    deterministic and neither can join two different pieces.
    """
    edges: list[Edge] = []
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    span = timedelta(hours=settings.update_chain_hours)
    for article_id, vector in vectors.items():
        article = by_id[article_id]
        for hit in store.neighbours(
            vector,
            limit=15,
            since=window_start,
            exclude_article_id=article_id,
            score_threshold=settings.update_chain_similarity_min,
        ):
            other = by_id.get(hit.article_id)
            if other is None or other.outlet_id != article.outlet_id:
                continue
            if other.language != article.language:
                continue
            if (
                article.published_at is None
                or other.published_at is None
                or abs(article.published_at - other.published_at) > span
            ):
                continue
            key = (min(article_id, hit.article_id), max(article_id, hit.article_id))
            if key in seen:
                continue
            seen.add(key)
            if not _same_piece(article, other, bodies, settings):
                continue
            edges.append(Edge(a=key[0], b=key[1], score=hit.score))
    return edges


def _same_piece(
    a: Article, b: Article, bodies: Mapping[uuid.UUID, str], settings: Settings
) -> bool:
    id_a, id_b = url_article_id(a.url), url_article_id(b.url)
    if id_a is not None and id_a == id_b:
        return True
    body_a, body_b = bodies.get(a.id), bodies.get(b.id)
    if not body_a or not body_b:
        return False
    # A shared boilerplate block overlaps at 1.0; it proves nothing about
    # either piece (`body_names_headline`).
    if not (body_names_headline(a.title, body_a) and body_names_headline(b.title, body_b)):
        return False
    return body_overlap(body_a, body_b) >= settings.update_chain_body_overlap_min


def load_bodies(session: Session, article_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Stored full texts, for the two rules that read them here and nowhere downstream."""
    rows = session.execute(
        select(ArticleContent.article_id, ArticleContent.fulltext).where(
            ArticleContent.article_id.in_(article_ids),
            ArticleContent.fulltext.isnot(None),
        )
    ).all()
    return {article_id: fulltext for article_id, fulltext in rows if fulltext}


def assign_groups(
    articles: list[Article],
    groups: Mapping[uuid.UUID, uuid.UUID],
) -> tuple[int, int]:
    """Write the grouping onto the articles; return (articles grouped, groups).

    Every article in the window is reset first, because a re-run at a different
    threshold must not leave one sitting in a group that no longer exists --
    which would keep it collapsed out of a newsroom count for ever.
    """
    by_id = {a.id: a for a in articles}
    members: dict[uuid.UUID, list[Article]] = defaultdict(list)
    for article_id, group_id in groups.items():
        members[group_id].append(by_id[article_id])

    for article in articles:
        article.syndication_group_id = None
        article.is_syndication_primary = True

    grouped = multi = 0
    for group_id, group_members in members.items():
        if len(group_members) < 2:
            continue
        multi += 1
        # The earliest copy represents the group; the rest still display, they
        # just stop inflating the newsroom count.
        ordered = sorted(group_members, key=lambda a: a.published_at or datetime.now(UTC))
        for index, article in enumerate(ordered):
            article.syndication_group_id = group_id
            article.is_syndication_primary = index == 0
            grouped += 1
    return grouped, multi


__all__ = [
    "assign_groups",
    "body_names_headline",
    "body_overlap",
    "identical_text_edges",
    "load_bodies",
    "near_duplicate_edges",
    "update_chain_edges",
    "url_article_id",
]
