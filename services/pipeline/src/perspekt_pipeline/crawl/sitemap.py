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

from perspekt_pipeline.crawl.fetcher import PoliteFetcher

log = structlog.get_logger(__name__)

SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
NEWS_NS = "http://www.google.com/schemas/sitemap-news/0.9"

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


def _parse(text: str) -> etree._Element | None:
    try:
        return etree.fromstring(text.encode("utf-8", errors="replace"), parser=_PARSER)
    except etree.XMLSyntaxError as exc:
        log.warning("sitemap.unparseable", error=str(exc))
        return None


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
    value = re.sub(r"(\.\d+)(?=Z|[+-]\d{2}:?\d{2}$)", "", value)
    value = value.replace("Z", "+00:00")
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
    _depth: int = 0,
) -> list[SitemapEntry]:
    """Fetch a sitemap and return recent entries, following one level of index.

    ``child_pattern`` narrows an index whose children are not sorted by
    freshness -- Weltwoche paginates its daily sitemap across 35 files, and only
    the ``daily-sitemap*`` ones contain articles.
    """
    cutoff = datetime.now(UTC) - timedelta(days=lookback_days)
    result = fetcher.get(url)
    if not result.ok:
        log.warning("sitemap.http_error", url=url, status=result.status_code)
        return []

    root = _parse(result.text)
    if root is None:
        return []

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
                    _depth=_depth + 1,
                )
            )
        return entries

    entries = parse_urlset(result.text)
    fresh = [e for e in entries if e.published_at is None or e.published_at >= cutoff]
    log.info("sitemap.urlset", url=url, total=len(entries), fresh=len(fresh))
    return fresh
