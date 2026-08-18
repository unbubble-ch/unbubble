"""Phase 3: the two-stage synthesis pipeline -- the heart of the product.

Extract once per article, then synthesise once per output language. Never
generate one language and translate: Apertus reads DE/FR/IT natively, and
feeding it the extracts in their original wording is what preserves the nuance
the whole product is about (CLAUDE.md 7.1).
"""

from dagster import AssetExecutionContext, Output, asset

from perspekt_core.config import get_settings
from perspekt_core.enums import ALL_LANGUAGES
from perspekt_pipeline.assets.clustering import story_gate
from perspekt_pipeline.assets.ingestion import fetch_fulltext
from perspekt_pipeline.resources import LlmResource, PostgresResource

GROUP = "synthesis"


@asset(group_name=GROUP, compute_kind="apertus", deps=[fetch_fulltext])
def extract_article(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Stage 1: structured extraction per article, in the article's language.

    Phase 3. Output is validated against ``ArticleExtraction``; one retry with
    the validation error in the prompt, then dead-letter. Also produces the
    one-line gists in the other two languages that sit under the original
    headlines on the story page.
    """
    del db, llm
    settings = get_settings()
    context.log.info("extract_article not implemented yet (Phase 3)")
    return Output(0, metadata={"model": settings.model_extraction, "phase": "3 - not implemented"})


@asset(group_name=GROUP, compute_kind="apertus", deps=[story_gate, extract_article])
def synthesize(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Stage 2: one call per output language, same input each time.

    Phase 3. Every output goes through the mechanical guardrails in
    ``perspekt_core.llm.validation`` before it is written: no hallucinated
    outlet, no over-long or invented quote, correct output language. Two
    failures and the story still publishes -- from extracts, with
    "Zusammenfassung folgt" -- because a story page must never depend on the
    hardest LLM call succeeding (CLAUDE.md 7.3).

    Syntheses are append-only. A prompt change ships as a backfill producing
    version n+1; version n keeps its reviews so the two can be compared.
    """
    del db, llm
    settings = get_settings()
    context.log.info("synthesize not implemented yet (Phase 3)")
    return Output(
        0,
        metadata={
            "model": settings.model_synthesis,
            "languages": [language.value for language in ALL_LANGUAGES],
            "phase": "3 - not implemented",
        },
    )
