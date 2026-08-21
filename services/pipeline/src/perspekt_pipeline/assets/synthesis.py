"""Phase 3: the two-stage synthesis pipeline -- the heart of the product.

Extract once per article, then synthesise once per output language. Never
generate one language and translate: Apertus reads DE/FR/IT natively, and
feeding it the extracts in their original wording is what preserves the nuance
the whole product is about (CLAUDE.md 7.1).
"""

from dagster import AssetExecutionContext, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select

from perspekt_core.config import get_settings
from perspekt_core.enums import ALL_LANGUAGES, SynthesisStatus
from perspekt_core.llm.prompts import load_prompt
from perspekt_core.models import Article, Synthesis
from perspekt_pipeline.assets.clustering import story_gate
from perspekt_pipeline.resources import LlmResource, PostgresResource
from perspekt_pipeline.synthesis import stage1, stage2

GROUP = "synthesis"
RETRY = RetryPolicy(max_retries=1, delay=60)


@asset(group_name=GROUP, compute_kind="apertus", deps=[story_gate], retry_policy=RETRY)
def extract_article(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Stage 1: structured extraction per article, in the article's language.

    Only story members are extracted. An article that never reached a story
    needs no extraction, and extracting everything ingested would spend most of
    the inference budget on material no reader will ever see.

    Each article is committed on its own, so a provider failure halfway through
    a batch keeps the work already done.
    """
    settings = get_settings()
    client = llm.client()
    done = failed = 0

    with db.session() as session:
        pending = stage1.pending_articles(session, settings.extract_batch_size)
        context.log.info("extracting %d articles", len(pending))
        article_ids = [article.id for article in pending]

    for article_id in article_ids:
        with db.session() as session:
            article = session.get(Article, article_id)
            if article is None:
                continue
            if stage1.extract_one(session, article, client, settings) is not None:
                done += 1
            else:
                failed += 1

    with db.session() as session:
        total = session.scalar(
            select(func.count()).select_from(Article).where(Article.extraction.isnot(None))
        )

    return Output(
        done,
        metadata={
            "extracted": done,
            "failed": failed,
            "extractions_total": total or 0,
            "model": settings.model_extraction,
        },
    )


@asset(
    group_name=GROUP,
    compute_kind="apertus",
    deps=[story_gate, extract_article],
    retry_policy=RETRY,
)
def synthesize(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Stage 2: one call per output language, same input each time.

    Every output goes through the mechanical guardrails before it is written:
    no hallucinated outlet, no quote moved between newsrooms, no over-long
    quote, correct output language. A failing synthesis is stored as
    ``rejected`` rather than dropped -- the review UI needs to see what was
    wrong -- and the story still publishes from extracts with "Zusammenfassung
    folgt". A story page never depends on the hardest model call succeeding
    (CLAUDE.md 7.3).

    Nothing is marked published here. Launch runs in "a human approves
    everything" mode (CLAUDE.md 7.4).
    """
    settings = get_settings()
    client = llm.client()
    _, prompt_version = load_prompt(stage2.PROMPT)
    totals = {"published": 0, "rejected": 0, "failed": 0, "skipped": 0}

    with db.session() as session:
        stories = stage2.stories_needing_synthesis(
            session, prompt_version, settings.synthesis_batch_size
        )
        story_ids = [story.id for story in stories]
        context.log.info("synthesising %d stories at prompt %s", len(story_ids), prompt_version)

    for story_id in story_ids:
        # One transaction per story: a provider failure on story 7 must not
        # discard the six syntheses already written.
        with db.session() as session:
            from perspekt_core.models import Story

            story = session.get(Story, story_id)
            if story is None:
                continue
            for key, value in stage2.synthesise_story(session, story, client, settings).items():
                totals[key] = totals.get(key, 0) + value

    with db.session() as session:
        drafts = session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.DRAFT)
        )
        rejected = session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.REJECTED)
        )

    return Output(
        totals["published"],
        metadata={
            **{key: MetadataValue.int(value) for key, value in totals.items()},
            "prompt_version": prompt_version,
            "model": settings.model_synthesis,
            "languages": [language.value for language in ALL_LANGUAGES],
            "drafts_awaiting_review": drafts or 0,
            "rejected_total": rejected or 0,
        },
    )
