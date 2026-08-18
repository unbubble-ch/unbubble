"""All Dagster assets, grouped by pipeline stage."""

from perspekt_pipeline.assets.clustering import (
    cluster_stories,
    embed,
    story_gate,
    syndication_detect,
)
from perspekt_pipeline.assets.ingestion import (
    fetch_fulltext,
    retention_purge,
    rss_poll,
    sitemap_poll,
)
from perspekt_pipeline.assets.synthesis import extract_article, synthesize

ALL_ASSETS = [
    rss_poll,
    sitemap_poll,
    fetch_fulltext,
    embed,
    syndication_detect,
    cluster_stories,
    story_gate,
    extract_article,
    synthesize,
    retention_purge,
]

__all__ = [
    "ALL_ASSETS",
    "cluster_stories",
    "embed",
    "extract_article",
    "fetch_fulltext",
    "retention_purge",
    "rss_poll",
    "sitemap_poll",
    "story_gate",
    "syndication_detect",
    "synthesize",
]
