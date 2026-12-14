"""All Dagster assets, grouped by pipeline stage."""

from dagster import AssetsDefinition, SourceAsset

from unbubble_pipeline.assets.classification import classify_kind, classify_opinion
from unbubble_pipeline.assets.clustering import (
    cluster_stories,
    discover_debates,
    embed,
    link_commentary,
    story_gate,
    syndication_detect,
    thread_stories,
)
from unbubble_pipeline.assets.ingestion import (
    fetch_fulltext,
    retention_purge,
    rss_poll,
    sitemap_poll,
)
from unbubble_pipeline.assets.methodology import methodology_figures, methodology_report
from unbubble_pipeline.assets.prompt_versions import extract_prompt, synthesis_prompt
from unbubble_pipeline.assets.reader_stats import reader_stats
from unbubble_pipeline.assets.synthesis import (
    extract_article,
    story_illustrations,
    synthesize,
    translate_headlines,
    triage_syntheses,
)

#: Annotated because the list is heterogeneous: the prompt files are observable
#: *source* assets, and without this the inferred element type collapses to the
#: nearest shared protocol and `Definitions(assets=...)` stops type-checking.
ALL_ASSETS: list[AssetsDefinition | SourceAsset] = [
    extract_prompt,
    synthesis_prompt,
    rss_poll,
    sitemap_poll,
    fetch_fulltext,
    classify_kind,
    classify_opinion,
    embed,
    syndication_detect,
    cluster_stories,
    link_commentary,
    story_gate,
    discover_debates,
    thread_stories,
    extract_article,
    translate_headlines,
    synthesize,
    triage_syntheses,
    story_illustrations,
    retention_purge,
    methodology_figures,
    methodology_report,
    reader_stats,
]

__all__ = [
    "ALL_ASSETS",
    "classify_kind",
    "classify_opinion",
    "cluster_stories",
    "discover_debates",
    "embed",
    "extract_article",
    "extract_prompt",
    "fetch_fulltext",
    "link_commentary",
    "methodology_figures",
    "methodology_report",
    "reader_stats",
    "retention_purge",
    "rss_poll",
    "sitemap_poll",
    "story_gate",
    "story_illustrations",
    "syndication_detect",
    "synthesis_prompt",
    "synthesize",
    "thread_stories",
    "translate_headlines",
    "triage_syntheses",
]
