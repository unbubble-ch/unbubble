"""All Dagster assets, grouped by pipeline stage."""

from unbubble_pipeline.assets.clustering import (
    cluster_stories,
    embed,
    link_commentary,
    story_gate,
    syndication_detect,
)
from unbubble_pipeline.assets.ingestion import (
    fetch_fulltext,
    retention_purge,
    rss_poll,
    sitemap_poll,
)
from unbubble_pipeline.assets.synthesis import (
    extract_article,
    synthesize,
    translate_headlines,
)

ALL_ASSETS = [
    rss_poll,
    sitemap_poll,
    fetch_fulltext,
    embed,
    syndication_detect,
    cluster_stories,
    link_commentary,
    story_gate,
    extract_article,
    translate_headlines,
    synthesize,
    retention_purge,
]

__all__ = [
    "ALL_ASSETS",
    "cluster_stories",
    "embed",
    "extract_article",
    "fetch_fulltext",
    "link_commentary",
    "retention_purge",
    "rss_poll",
    "sitemap_poll",
    "story_gate",
    "syndication_detect",
    "synthesize",
    "translate_headlines",
]
