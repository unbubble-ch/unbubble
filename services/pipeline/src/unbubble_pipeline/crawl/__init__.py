"""Polite, lawful crawling: robots.txt, rate limiting, sitemaps, extraction."""

from unbubble_pipeline.crawl.extract import Extraction, extract, public_preview
from unbubble_pipeline.crawl.fetcher import (
    DisallowedByRobotsError,
    FetchResult,
    PoliteFetcher,
    UnsafeUrlError,
    polite_client,
)
from unbubble_pipeline.crawl.limiter import HostRateLimiter
from unbubble_pipeline.crawl.paywall import PaywallVerdict, detect
from unbubble_pipeline.crawl.robots import RobotsPolicy
from unbubble_pipeline.crawl.sitemap import SitemapEntry, collect, parse_index, parse_urlset

__all__ = [
    "DisallowedByRobotsError",
    "Extraction",
    "FetchResult",
    "HostRateLimiter",
    "PaywallVerdict",
    "PoliteFetcher",
    "RobotsPolicy",
    "SitemapEntry",
    "UnsafeUrlError",
    "collect",
    "detect",
    "extract",
    "parse_index",
    "parse_urlset",
    "polite_client",
    "public_preview",
]
