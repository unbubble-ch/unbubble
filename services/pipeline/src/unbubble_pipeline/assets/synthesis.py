"""Phase 3: the two-stage synthesis pipeline -- the heart of the product.

Extract once per article, then synthesise once per output language. Never
generate one language and translate: Apertus reads DE/FR/IT natively, and
feeding it the extracts in their original wording is what preserves the nuance
the whole product is about (CLAUDE.md 7.1).
"""

from dagster import AssetExecutionContext, Failure, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select

from unbubble_core.config import get_settings
from unbubble_core.enums import ALL_LANGUAGES, SynthesisStatus
from unbubble_core.llm.prompts import load_prompt
from unbubble_core.models import Article, Synthesis
from unbubble_pipeline.assets.clustering import story_gate
from unbubble_pipeline.assets.prompt_versions import extract_prompt, synthesis_prompt
from unbubble_pipeline.resources import LlmResource, PostgresResource
from unbubble_pipeline.synthesis import stage1, stage2

GROUP = "synthesis"
RETRY = RetryPolicy(max_retries=1, delay=60)


def _fail_if_nothing_worked(*, asset: str, done: int, failed: int) -> None:
    """Raise when a batch was attempted and every single call failed.

    This is the lesson of 2026-08-21/22, when an absent credential made every
    call fail for over a day while the asset reported success: it had genuinely
    processed its batch, and `done == 0` was just a number in the metadata that
    nobody was reading. A run that achieves nothing must be red, because the
    Dagster UI is the only thing watching until error tracking is wired up.

    Deliberately not a failure rate. Some failures are normal -- a model that
    will not produce valid JSON for one article is a dead letter, not an
    outage -- so only "attempted work, achieved none" is treated as broken.
    """
    if done == 0 and failed > 0:
        raise Failure(
            description=(
                f"{asset}: all {failed} calls failed and nothing was produced. "
                "This is an outage, not a bad batch -- check the credential, the "
                "provider and the rate limit before re-running."
            ),
            metadata={"attempted": failed, "succeeded": 0},
        )


@asset(
    group_name=GROUP,
    compute_kind="apertus",
    deps=[story_gate, extract_prompt],
    retry_policy=RETRY,
)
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

    _fail_if_nothing_worked(asset="extract_article", done=done, failed=failed)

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


@asset(group_name=GROUP, compute_kind="apertus", deps=[extract_article], retry_policy=RETRY)
def translate_headlines(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Fill the headline slots Stage 1 left empty, one focused call per gap.

    Its own asset rather than part of Stage 1, because it has to reach articles
    Stage 1 will never look at again: extraction is selected on
    ``extraction IS NULL``, so an article extracted under an older prompt keeps
    whatever that prompt produced forever. That is how RTS's French headline
    was still being served as the German one long after the check that rejects
    it shipped.

    Independent of `synthesize`: Stage 2 reads the extracts, not these, so a
    missing headline must not hold up a story's synthesis.
    """
    settings = get_settings()
    client = llm.client()
    model = f"openai/{settings.model_extraction}"
    filled = 0
    per_language: dict[str, int] = {}

    with db.session() as session:
        pending = stage1.articles_missing_headlines(session, settings.headline_batch_size)
        article_ids = [article.id for article in pending]
    context.log.info("filling headline gaps for %d articles", len(article_ids))

    for article_id in article_ids:
        # One transaction per article: a provider failure late in the batch
        # keeps every headline already translated.
        with db.session() as session:
            article = session.get(Article, article_id)
            if article is None:
                continue
            for language in stage1.fill_missing_headlines(article, client, model, session):
                per_language[language.value] = per_language.get(language.value, 0) + 1
                filled += 1

    with db.session() as session:
        remaining = len(stage1.articles_missing_headlines(session, 10_000))

    return Output(
        filled,
        metadata={
            "filled": filled,
            **{f"filled_{code}": count for code, count in sorted(per_language.items())},
            "articles_seen": len(article_ids),
            "articles_still_incomplete": remaining,
            "model": settings.model_extraction,
        },
    )


@asset(
    group_name=GROUP,
    compute_kind="apertus",
    deps=[story_gate, extract_article, synthesis_prompt],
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
            from unbubble_core.models import Story

            story = session.get(Story, story_id)
            if story is None:
                continue
            for key, value in stage2.synthesise_story(session, story, client, settings).items():
                totals[key] = totals.get(key, 0) + value

    _fail_if_nothing_worked(
        asset="synthesize",
        done=totals["published"] + totals["rejected"],
        failed=totals["failed"],
    )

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
