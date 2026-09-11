"""Sitemap ingestion.

Planned as a fallback for the two weeklies, this turned out to be the *primary*
path for most of the launch set (see docs/decisions/0005): SRF, Tages-Anzeiger
and Blick publish Google News sitemaps, which carry title, publication date and
language and cover a rolling two-day window — strictly better than their RSS.
Weltwoche and Corriere del Ticino have no working RSS at all.

Three shapes are handled:

* ``<sitemapindex>``  -- traversed, newest children first, bounded.
* ``<urlset>`` with ``<news:news>``  -- title, date and language for free.
* ``<urlset>`` with only ``<lastmod>`` -- URL and a rough date.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from lxml import etree

from unbubble_pipeline.crawl.fetcher import PoliteFetcher

log = structlog.get_logger(__name__)

# XML namespace *identifiers*, not addresses. They are compared against what a
# document declares and are never fetched, so the scheme is part of the name and
# changing it to https would stop matching every sitemap in the world.
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"  # NOSONAR: namespace, not a URL
NEWS_NS = "http://www.google.com/schemas/sitemap-news/0.9"  # NOSONAR: namespace, not a URL

# Entity resolution and network access stay off: these are third-party
# documents and an XML parser is a remote-code-execution surface.
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=True)


@dataclass(slots=True)
class SitemapEntry:
    url: str
    title: str | None = None
    published_at: datetime | None = None
    language: str | None = None

    @property
    def has_news_metadata(self) -> bool:
        return self.title is not None and self.published_at is not None


@dataclass(slots=True)
class SitemapChild:
    url: str
    lastmod: datetime | None


class SitemapError(RuntimeError):
    """A sitemap that could not be fetched or parsed.

    Raised rather than returned as an empty list: `collect()` returning `[]`
    made the caller record a *success* on the feed row, so an HTTP 500 or an
    unparseable document read as a quiet news day forever and never reached
    `Feed.consecutive_failures` -- the one counter `make health` watches.
    """


def _parse(text: str) -> etree._Element:
    try:
        root = etree.fromstring(text.encode("utf-8", errors="replace"), parser=_PARSER)
    except etree.XMLSyntaxError as exc:
        raise SitemapError(f"unparseable XML: {exc}") from exc
    if root is None:
        # A recovering parser hands back None instead of raising on hopeless input.
        raise SitemapError("unparseable XML: no root element")
    return root


def _text(element: etree._Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None


def _datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    value = raw.strip()
    # Sitemaps in the wild use 'Z', milliseconds, and bare dates.
    value = re.sub(r"(\.\d+)(?=(?:Z)|(?:[+-]\d{2}:?\d{2}$))", "", value)
    value = value.replace("Z", "+00:00")
    # ...and a trailing zone *name* with a space separator, which is not ISO
    # 8601 and which `fromisoformat` rejects outright. Le Temps writes
    # "2023-06-10 19:52:44 UTC" on every child of its sitemap index.
    #
    # Returning None here is quietly destructive rather than merely lossy,
    # because `collect()` ranks index children by lastmod: with every child
    # unparseable the sort collapses to document order and the *oldest* children
    # win. That is exactly what happened -- Le Temps' index runs 1998-03 first,
    # so we fetched the year 2000 twice an hour and ingested nothing, while the
    # feed reported a clean 200 with no failures.
    value = re.sub(r"\s+(UTC|GMT)$", "+00:00", value)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def is_index(root: etree._Element) -> bool:
    return str(etree.QName(root).localname) == "sitemapindex"


def parse_index(text: str) -> list[SitemapChild]:
    root = _parse(text)
    if root is None or not is_index(root):
        return []
    children: list[SitemapChild] = []
    for node in root.iterfind(f"{{{SITEMAP_NS}}}sitemap"):
        loc = _text(node.find(f"{{{SITEMAP_NS}}}loc"))
        if loc:
            children.append(
                SitemapChild(loc, _datetime(_text(node.find(f"{{{SITEMAP_NS}}}lastmod"))))
            )
    return children


def parse_urlset(text: str) -> list[SitemapEntry]:
    root = _parse(text)
    if root is None or is_index(root):
        return []
    entries: list[SitemapEntry] = []
    for node in root.iterfind(f"{{{SITEMAP_NS}}}url"):
        loc = _text(node.find(f"{{{SITEMAP_NS}}}loc"))
        if not loc:
            continue
        news = node.find(f"{{{NEWS_NS}}}news")
        title = published = language = None
        if news is not None:
            title = _text(news.find(f"{{{NEWS_NS}}}title"))
            published = _datetime(_text(news.find(f"{{{NEWS_NS}}}publication_date")))
            publication = news.find(f"{{{NEWS_NS}}}publication")
            if publication is not None:
                language = _text(publication.find(f"{{{NEWS_NS}}}language"))
        if published is None:
            published = _datetime(_text(node.find(f"{{{SITEMAP_NS}}}lastmod")))
        entries.append(
            SitemapEntry(url=loc, title=title, published_at=published, language=language)
        )
    return entries


def collect(
    fetcher: PoliteFetcher,
    url: str,
    *,
    lookback_days: int = 3,
    child_pattern: str | None = None,
    max_children: int = 3,
    exclude_pattern: str | None = None,
    _depth: int = 0,
) -> list[SitemapEntry]:
    """Fetch a sitemap and return recent entries, following one level of index.

    ``child_pattern`` narrows an index whose children are not sorted by
    freshness -- Weltwoche paginates its daily sitemap across 35 files, and only
    the ``daily-sitemap*`` ones contain articles.

    ``exclude_pattern`` drops entries by URL, and it exists for a legal reason
    rather than a tidiness one. NZZ's news sitemap carries 12 of 147 entries
    under ``/nzz-am-sonntag/``, every one of them declaring
    ``<news:name>Neue Zürcher Zeitung</news:name>`` -- so the feed itself cannot
    tell the two apart, but the path can. NZZ am Sonntag is a *separately
    measured title* with its own fög value, and ingesting it under this outlet
    would attach ``nzz.ch``'s score to it, which docs/sources.md 3.1 forbids outright.
    Without this knob the sitemap path is unusable and the outlet stays stuck on
    a 15-item feed that refuses pagination.
    """
    cutoff = datetime.now(UTC) - timedelta(days=lookback_days)
    result = fetcher.get(url)
    if not result.ok:
        raise SitemapError(f"{url}: HTTP {result.status_code}")

    root = _parse(result.text)

    if is_index(root):
        if _depth >= 2:  # a sitemap index pointing at indexes pointing at indexes
            log.warning("sitemap.too_deep", url=url)
            return []
        children = parse_index(result.text)
        if child_pattern:
            matcher = re.compile(child_pattern)
            children = [child for child in children if matcher.search(child.url)]
        # Newest first; children without a lastmod sort last but are still
        # reachable, because some sites omit it entirely.
        children.sort(key=lambda c: (c.lastmod is not None, c.lastmod or cutoff), reverse=True)
        selected = children[:max_children]
        log.info("sitemap.index", url=url, children=len(children), selected=len(selected))
        entries: list[SitemapEntry] = []
        for child in selected:
            entries.extend(
                collect(
                    fetcher,
                    child.url,
                    lookback_days=lookback_days,
                    child_pattern=None,
                    max_children=max_children,
                    exclude_pattern=exclude_pattern,
                    _depth=_depth + 1,
                )
            )
        return entries

    entries = parse_urlset(result.text)
    if exclude_pattern:
        blocked = re.compile(exclude_pattern)
        kept = [e for e in entries if not blocked.search(e.url)]
        log.info("sitemap.excluded", url=url, dropped=len(entries) - len(kept))
        entries = kept
    fresh = [e for e in entries if e.published_at is None or e.published_at >= cutoff]
    log.info("sitemap.urlset", url=url, total=len(entries), fresh=len(fresh))
    return fresh
