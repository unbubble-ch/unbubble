"""Polite, lawful crawling: robots.txt, rate limiting, sitemaps, extraction."""

from perspekt_pipeline.crawl.extract import Extraction, extract
from perspekt_pipeline.crawl.fetcher import (
    DisallowedByRobotsError,
    FetchResult,
    PoliteFetcher,
    polite_client,
)
from perspekt_pipeline.crawl.limiter import HostRateLimiter
from perspekt_pipeline.crawl.paywall import PaywallVerdict, detect
from perspekt_pipeline.crawl.robots import RobotsPolicy
from perspekt_pipeline.crawl.sitemap import SitemapEntry, collect, parse_index, parse_urlset

__all__ = [
    "DisallowedByRobotsError",
    "Extraction",
    "FetchResult",
    "HostRateLimiter",
    "PaywallVerdict",
    "PoliteFetcher",
    "RobotsPolicy",
    "SitemapEntry",
    "collect",
    "detect",
    "extract",
    "parse_index",
    "parse_urlset",
    "polite_client",
]
