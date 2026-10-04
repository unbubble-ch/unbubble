"""Shared ingestion helpers: feed parsing and article upsert.

Kept out of the asset bodies so they can be unit tested without Dagster and
without a network.
"""

import re
from calendar import timegm
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import feedparser
import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from unbubble_core.config import get_settings
from unbubble_core.enums import FulltextStatus, Language
from unbubble_core.markup import decode_entities
from unbubble_core.models import Article, Feed

log = structlog.get_logger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

#: Tracking parameters carried by feed links; stripped so the same article
#: arriving from two places is recognised as one.
#:
#: ``rts_source`` is not merely cosmetic: every link in RTS's feeds carries
#: ``?rts_source=rss_t``, and their robots.txt disallows ``/*?*rts_source=``.
#: Fetching a feed link verbatim would therefore breach robots.txt, so
#: stripping it is a compliance requirement rather than tidiness.
_TRACKING_PARAMS = re.compile(
    r"(?:^|[?&])(utm_[^=&]*|fbclid|gclid|mtm_[^=&]*|at_medium|at_campaign"
    r"|rts_source)=[^&]*"
)


@dataclass(slots=True)
class FeedItem:
    url: str
    title: str
    teaser: str | None
    published_at: datetime | None


def clean_text(raw: str | None, max_chars: int | None = None) -> str | None:
    """Strip markup, decode entities and collapse whitespace; optionally cap the length.

    Feeds deliver summaries as HTML, and stripping the tags alone left the
    entities: 480 stored teasers read «&nbsp;» or «&#8230;» where a space or an
    ellipsis was meant, in front of readers and of every classifier and
    membership check that reads a teaser. Decoded after the tags are gone, so
    an escaped `&lt;b&gt;` the publisher meant as text stays text. Decoded
    until stable, because some feeds escape an already escaped summary and
    one pass leaves «&nbsp;» behind.
    """
    if not raw:
        return None
    text = _WS_RE.sub(" ", decode_entities(_TAG_RE.sub(" ", raw))).strip()
    if not text:
        return None
    return text[:max_chars] if max_chars else text


def canonicalise(url: str) -> str:
    """Drop tracking parameters and fragments from a URL."""
    url = url.split("#", 1)[0]
    cleaned = _TRACKING_PARAMS.sub("", url)
    cleaned = re.sub(r"\?&+", "?", cleaned).rstrip("?&")
    return cleaned


#: Le Temps addresses an article by its slug alone. Any path ending in the slug
#: -- ``/articles/<slug>``, which is what its RSS links to, or the section path
#: its sitemap lists, or a section the article has since been moved out of --
#: answers with a 308 to the article's current section path. The section is
#: presentation, the slug is identity, so one article reached through both
#: feeds is keyed by its permalink here. Without this, 643 of the 1,283 Le Temps
#: rows ingested in the fortnight to 2026-09-29 were second copies of another
#: row, and every story page listed Le Temps pieces twice.
_LE_TEMPS_ARTICLE = re.compile(
    r"^https?://(?:www\.)?letemps\.ch/(?:[^/?#]+/)+(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)+)/?$"
)


def article_key(url: str) -> str:
    """The address an article is stored and recognised under.

    The cleaned URL, except where a publisher reaches one article through
    several paths and names the one that identifies it. Two discoveries of one
    article must produce the same key, or the unique constraint on
    ``article.url`` cannot recognise them as one.
    """
    cleaned = canonicalise(url)
    match = _LE_TEMPS_ARTICLE.match(cleaned)
    if match:
        return f"https://www.letemps.ch/articles/{match['slug']}"
    return cleaned


def parse_rss(body: str) -> list[FeedItem]:
    """Parse an RSS/Atom body into items, skipping anything without a link."""
    items: list[FeedItem] = []
    teaser_max = get_settings().teaser_max_chars
    for entry in feedparser.parse(body).entries:
        url = str(entry.get("link") or "").strip()
        if not url:
            continue
        items.append(
            FeedItem(
                url=url,
                title=clean_text(entry.get("title")) or "",
                # Capped at the boundary: a teaser points at an article, it
                # never substitutes for one (docs/legal.md 2.2).
                teaser=clean_text(entry.get("summary") or entry.get("description"), teaser_max),
                published_at=_entry_datetime(entry),
            )
        )
    return items


#: Anything older than this is a broken date, not a genuinely old article.
_IMPLAUSIBLY_OLD = datetime(2000, 1, 1, tzinfo=UTC)


def _entry_datetime(entry: Any) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed is None:
        return None
    try:
        value = datetime.fromtimestamp(timegm(parsed), tz=UTC)
    except (ValueError, OverflowError, TypeError):
        return None
    # Roughly 1% of RSI items carry the Unix epoch as their pubDate. Treating
    # that as real would park them outside every window forever; None lets
    # fetch_fulltext recover the real date from the article page.
    return value if value > _IMPLAUSIBLY_OLD else None


def upsert_article(
    session: Session,
    *,
    outlet_id: UUID,
    feed_id: UUID | None,
    url: str,
    title: str,
    teaser: str | None,
    language: Language,
    published_at: datetime | None,
) -> bool:
    """Insert an article if it is new. Returns True when a row was created.

    An article already seen through another feed is enriched rather than
    duplicated: a sitemap entry can supply the publication date an RSS item
    lacked, and vice versa.

    The row is stored under `article_key`. Where that differs from the address
    the feed gave, the feed's address goes to ``canonical_url``: it is a real
    page of the publisher's, and until the fetch records where the key
    actually lands, it is the better link to hand a reader.
    """
    cleaned = canonicalise(url)
    key = article_key(url)
    readable = cleaned if cleaned != key else None
    # `cleaned` too, not only the key: a row stored before its publisher had a
    # key rule sits under its cleaned address until `ops dedupe-articles`
    # re-keys it, and must still be recognised in the meantime.
    existing = session.scalar(select(Article).where(Article.url.in_({url, cleaned, key})))
    if existing is not None:
        _enrich(existing, title=title, teaser=teaser, published_at=published_at)
        if existing.canonical_url is None and readable is not None:
            existing.canonical_url = readable
        return False

    # RSS and sitemap assets execute concurrently. A select-then-add here can
    # therefore let both transactions observe a missing URL and make the loser
    # abort on the unique constraint. PostgreSQL arbitrates that race at the
    # constraint itself; RETURNING tells us which transaction inserted it.
    inserted_id = session.scalar(
        pg_insert(Article)
        .values(
            outlet_id=outlet_id,
            feed_id=feed_id,
            url=key,
            canonical_url=readable,
            title=title,
            teaser=teaser,
            language=language,
            published_at=published_at,
            fulltext_status=FulltextStatus.PENDING,
        )
        .on_conflict_do_nothing(index_elements=[Article.url])
        .returning(Article.id)
    )
    if inserted_id is not None:
        return True

    # The competing transaction has committed by the time ON CONFLICT returns,
    # so its row is now visible and can receive any metadata this source adds.
    existing = session.scalar(select(Article).where(Article.url == key))
    if existing is None:
        raise RuntimeError(f"article disappeared after URL conflict: {key}")
    _enrich(existing, title=title, teaser=teaser, published_at=published_at)
    if existing.canonical_url is None and readable is not None:
        existing.canonical_url = readable
    return False


def _enrich(
    existing: Article, *, title: str, teaser: str | None, published_at: datetime | None
) -> None:
    """Fill what an earlier discovery of the same article could not supply."""
    if not existing.title and title:
        existing.title = title
    if existing.teaser is None and teaser:
        existing.teaser = teaser
    if existing.published_at is None and published_at is not None:
        existing.published_at = published_at


def record_feed_success(feed: Feed) -> None:
    feed.consecutive_failures = 0
    feed.last_error = None


def record_feed_failure(feed: Feed, error: str) -> None:
    feed.consecutive_failures += 1
    feed.last_error = error[:2000]
    log.warning("feed.failed", url=feed.url, error=error, consecutive=feed.consecutive_failures)
