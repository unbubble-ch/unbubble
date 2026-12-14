"""Phase 3: the two-stage synthesis pipeline -- the heart of the product.

Extract once per article, then synthesise once per output language. Never
generate one language and translate: Apertus reads DE/FR/IT natively, and
feeding it the extracts in their original wording is what preserves the nuance
the whole product is about (docs/ARCHITECTURE.md 7.1).
"""

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import structlog
from dagster import (
    AssetExecutionContext,
    Config,
    Failure,
    MetadataValue,
    Output,
    RetryPolicy,
    asset,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import ALL_LANGUAGES, StoryStatus, SynthesisStatus
from unbubble_core.llm.client import LlmClient
from unbubble_core.models import Article, Story, Synthesis
from unbubble_core.releases import ReleaseNotReadyError, release_story
from unbubble_pipeline.assets._common import (
    CAP_REACHED,
    budget_left,
    fail_if_nothing_worked,
    per_item,
)
from unbubble_pipeline.assets.clustering import discover_debates, link_commentary, story_gate
from unbubble_pipeline.assets.prompt_versions import extract_prompt, synthesis_prompt
from unbubble_pipeline.resources import LlmResource, PostgresResource
from unbubble_pipeline.review import newest_drafts, review_queue, standing_versions
from unbubble_pipeline.synthesis import revision, selection, stage1, stage2, triage

log = structlog.get_logger(__name__)

GROUP = "synthesis"
RETRY = RetryPolicy(max_retries=1, delay=60)


class SynthesizeConfig(Config):
    """Per-run overrides, used by the `synthesis_backfill` job.

    Both default to the settings, so the hourly schedule needs no config. A
    backfill sets `limit` to scope the work and `max_usd` to put a ceiling under
    the daily cap -- "twenty stories, at most two dollars" is a statement someone
    can make before a prompt change goes to the whole corpus (docs/ARCHITECTURE.md 7.4).
    """

    limit: int | None = None
    max_usd: float | None = None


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
    if not budget_left(context, db, None):
        return Output(0, metadata={"skipped": CAP_REACHED})
    client = llm.client()
    done = failed = vanished = 0

    with db.session() as session:
        pending = stage1.pending_articles(session, settings.extract_batch_size)
        context.log.info("extracting %d articles", len(pending))
        article_ids = [article.id for article in pending]

    def one(article_id: uuid.UUID) -> str:
        # One session and one transaction per article, so a provider failure
        # on article 7 keeps articles 1-6.
        with db.session() as session:
            article = session.get(Article, article_id)
            if article is None:
                return "vanished"
            return "done" if stage1.extract_one(session, article, client, settings) else "failed"

    guarded = per_item(one, context=context, asset="extract_article", default="failed")

    # Articles are independent, so they run `llm_concurrency` abreast -- the
    # same pool the per-newsroom perspectives use. Sequential extraction made
    # the lane's duration a multiple of the provider's latency: at 35 s a call
    # (DeepSeek through OpenRouter's cheapest host) 300 articles took three
    # hours; the pool brings it back to minutes without touching the model.
    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        for index, outcome in enumerate(pool.map(guarded, article_ids), start=1):
            if outcome == "done":
                done += 1
            elif outcome == "failed":
                failed += 1
            else:
                vanished += 1
            if index % 20 == 0 or index == len(article_ids):
                # Keeps the run's event log warm for the zombie check; see synthesize.
                context.log.info("extracted %d/%d (%d failed)", index, len(article_ids), failed)

    fail_if_nothing_worked(asset="extract_article", done=done, failed=failed)

    with db.session() as session:
        total = session.scalar(
            select(func.count()).select_from(Article).where(Article.extraction.isnot(None))
        )

    return Output(
        done,
        metadata={
            "extracted": done,
            "failed": failed,
            # Articles that disappeared between the query and the fetch, which
            # retention does routinely. Counted and then dropped before, so the
            # three outcomes did not add up to the batch and this asset said
            # less than the headline backfill beside it.
            "vanished": vanished,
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
    filled = vanished = attempted = provider_failures = rejected = 0
    per_language: dict[str, int] = {}

    with db.session() as session:
        pending = stage1.articles_missing_headlines(session, settings.headline_batch_size)
        article_ids = [article.id for article in pending]
    context.log.info("filling headline gaps for %d articles", len(article_ids))

    def one(article_id: uuid.UUID) -> stage1.HeadlineFill | None:
        # One transaction per article: a provider failure late in the batch
        # keeps every headline already translated.
        with db.session() as session:
            article = session.get(Article, article_id)
            if article is None:
                return None
            return stage1.fill_missing_headlines(article, client, model, session)

    # A raise here counts as one attempt that the provider did not answer,
    # which is what the outage guard below reads -- an article whose title
    # breaks the call must not take the other gaps down with it.
    guarded: Callable[[uuid.UUID], stage1.HeadlineFill | None] = per_item(
        one,
        context=context,
        asset="translate_headlines",
        default=stage1.HeadlineFill(filled=[], attempted=1, provider_failures=1),
    )

    for article_id in article_ids:
        fill = guarded(article_id)
        if fill is None:
            vanished += 1
            continue
        for language in fill.filled:
            per_language[language.value] = per_language.get(language.value, 0) + 1
            filled += 1
        attempted += fill.attempted
        provider_failures += fill.provider_failures
        rejected += fill.rejected

    with db.session() as session:
        remaining = len(stage1.articles_missing_headlines(session, 10_000))

    # Outage, not quality: raise only when every call to the provider failed.
    # Twenty successful calls whose answers were all rejected as unusable is a
    # real finding, and it is reported below -- but it once failed the whole run.
    fail_if_nothing_worked(
        asset="translate_headlines",
        done=attempted - provider_failures,
        failed=provider_failures,
    )

    return Output(
        filled,
        metadata={
            "filled": filled,
            **{f"filled_{code}": count for code, count in sorted(per_language.items())},
            "articles_seen": len(article_ids),
            "attempted": attempted,
            "provider_failures": provider_failures,
            "rejected_as_unusable": rejected,
            "vanished": vanished,
            "articles_still_incomplete": remaining,
            "model": settings.model_extraction,
        },
    )


@asset(
    group_name=GROUP,
    compute_kind="apertus",
    # `link_commentary` is a dependency because the synthesis reads commentary.
    # Without it the two were siblings under `story_gate`, and the multiprocess
    # executor could run this step before this run's commentary was linked --
    # so a story was written up, then gained the card the text never mentions.
    deps=[story_gate, link_commentary, discover_debates, extract_article, synthesis_prompt],
    retry_policy=RETRY,
)
def synthesize(
    context: AssetExecutionContext,
    config: SynthesizeConfig,
    db: PostgresResource,
    llm: LlmResource,
) -> Output[int]:
    """Stage 2: one call per output language, same input each time.

    Every output goes through the mechanical guardrails before it is written:
    no hallucinated outlet, no quote moved between newsrooms, no over-long
    quote, correct output language. A failing synthesis is stored as
    ``rejected`` rather than dropped -- the review UI needs to see what was
    wrong -- and the story still publishes from extracts with "Zusammenfassung
    folgt". A story page never depends on the hardest model call succeeding
    (docs/ARCHITECTURE.md 7.3).

    Nothing is marked published here. Launch runs in "a human approves
    everything" mode (docs/ARCHITECTURE.md 7.4).
    """
    settings = get_settings()
    if not budget_left(context, db, config.max_usd):
        return Output(0, metadata={"skipped": CAP_REACHED})
    client = llm.client()
    prompt_version = stage2.current_prompt_version()
    totals = {"published": 0, "rejected": 0, "failed": 0, "skipped": 0}
    limit = config.limit if config.limit is not None else settings.synthesis_batch_size

    with db.session() as session:
        stories = selection.stories_needing_synthesis(session, prompt_version, limit)
        story_ids = [story.id for story in stories]
        context.log.info("synthesising %d stories at prompt %s", len(story_ids), prompt_version)

    def one(story_id: uuid.UUID) -> tuple[str, dict[str, int]]:
        # One transaction per story: a provider failure on story 7 must not
        # discard the six syntheses already written.
        with db.session() as session:
            story = session.get(Story, story_id)
            if story is None:
                return "?", {"vanished": 1}
            return story.slug, stage2.synthesise_story(session, story, client, settings)

    guarded = per_item(one, context=context, asset="synthesize", default=("?", {"failed": 1}))

    # Stories are independent, so several run abreast; each still fans its
    # perspectives out over `llm_concurrency` workers of its own.
    workers = max(1, settings.synthesis_story_concurrency)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, (slug, counts) in enumerate(pool.map(guarded, story_ids), start=1):
            for key, value in counts.items():
                totals[key] = totals.get(key, 0) + value
            # Through `context.log`, not structlog, on purpose: this is the only
            # thing that puts an event into Dagster's log while the step runs.
            # The health check treats a STARTED run with no event for 30 minutes
            # as a dead worker -- and a 40-story batch is an hour of otherwise
            # silent work, which on 2026-08-27 made a perfectly healthy run look
            # like a zombie.
            context.log.info("synthesised %d/%d: %s", index, len(story_ids), slug)

    fail_if_nothing_worked(
        asset="synthesize",
        done=totals["published"] + totals["rejected"],
        failed=totals["failed"],
    )
    if story_ids and totals.get("skipped", 0) == len(story_ids):
        # Every story skipped for a prerequisite -- no extractions, or one outlet
        # after syndication. Zero items processed because something upstream is
        # missing is the definition of a silent failure.
        raise Failure(f"synthesize: all {len(story_ids)} selected stories were skipped")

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


def _awaiting_review(session: Session) -> list[str]:
    """The slugs to review next, most useful first.

    Candidates included. The gate creates every promoted story as CANDIDATE and
    approval is what publishes it -- so a triage that only looked at PUBLISHED
    stories could never publish anything new. Found 2026-08-28 16:53: 30 stories
    promoted that day, 25 synthesised, none triaged, newest published story from
    11:18. HELD stays out: a human held it, and only a human lets it go.

    Candidates first -- they have nothing on the page until triaged -- and
    stories whose current drafts already carry a verdict are dropped *here*,
    before the batch is cut. Skipping them inside the batch let ~150
    already-raised stories fill all 100 slots every run while the day's new
    stories sat at the tail (2026-08-28, 17:13).
    """
    entries = [
        e
        for e in review_queue(session)
        if e.status in (StoryStatus.PUBLISHED, StoryStatus.CANDIDATE) and e.verdict is None
    ]
    entries.sort(key=lambda e: (e.status != StoryStatus.CANDIDATE, -e.newsrooms, e.slug))
    return [e.slug for e in entries]


def _triage_slug(
    session: Session,
    slug: str,
    client: LlmClient,
    settings: Settings,
    *,
    advisory_enabled: bool,
) -> tuple[str, str]:
    """Review one story inside its own locked transaction, and release it if approved.

    The outcome word is what the caller tallies; an empty summary means there
    was nothing for a human to read.
    """
    story = session.scalar(
        select(Story)
        .options(selectinload(Story.syntheses).selectinload(Synthesis.reviews))
        .where(Story.slug == slug)
        .with_for_update()
    )
    if story is None:
        return "vanished", ""
    drafts = newest_drafts(story)
    if not drafts:
        return "skipped", ""
    # A draft in one language beside published versions in the others is a
    # complete set for the reviewer: the standing versions fill the gaps.
    # Left incomplete, such a story was skipped every hour and sat in the
    # queue until a re-write happened to replace all three (27 stories on the
    # morning of 2026-09-16, left behind by the previous night's rollbacks).
    drafts = {**standing_versions(story), **drafts}
    if set(drafts) != {language.value for language in ALL_LANGUAGES}:
        return "skipped", ""
    if triage.already_triaged(drafts):
        return "skipped", ""
    outcome = triage.triage_story(
        session, story, drafts, client, settings, advisory_enabled=advisory_enabled
    )
    if outcome is None:
        return "failed", ""
    # A raise is answered by the writer first, up to `review_revision_rounds`
    # times: the reviewer's quoted sentences go back into the writer's own
    # conversation, the revised draft is persisted as the next version and
    # reviewed again. Only what survives every round reaches a person
    # (docs/decisions/0013). The budget check that gates the review gates
    # the revision too, since both are model calls.
    #
    # Best effort, on top of a verdict that already stands. The first night
    # this ran, a revision that touched two of three languages left the
    # third without a newer draft; the set handed to the release was
    # incomplete, the release refused, and the whole story transaction --
    # the alpha publication included -- rolled back. 76 stories sat in the
    # queue by morning, re-triaged and rolled back every hour. So the drafts
    # after a round are the revised languages plus the standing drafts of the
    # rest, and nothing the loop does can undo what the first review decided.
    rounds = 0
    first_drafts = dict(drafts)
    try:
        rounds, outcome, drafts = _revise_until_approved(
            session,
            story,
            drafts,
            outcome,
            client,
            settings,
            advisory_enabled=advisory_enabled,
        )
    except Exception as exc:  # noqa: BLE001  # the first verdict stands; logged here and visible as revision_failed in the run metadata
        log.warning("revision.loop_failed", story=story.slug, error=str(exc)[:200])
        rounds = -1
        drafts = first_drafts
    if set(drafts) != {language.value for language in ALL_LANGUAGES}:
        drafts = first_drafts
    if outcome.published:
        release_story(session, story, drafts)
    if rounds < 0:
        return f"{outcome.verdict}_revision_failed", outcome.summary
    verdict = outcome.verdict if rounds == 0 else f"{outcome.verdict}_after_revision"
    return verdict, outcome.summary


def _revise_until_approved(
    session: Session,
    story: Story,
    drafts: dict[str, Synthesis],
    outcome: triage.TriageOutcome,
    client: LlmClient,
    settings: Settings,
    *,
    advisory_enabled: bool,
) -> tuple[int, triage.TriageOutcome, dict[str, Synthesis]]:
    """Revise and re-review while the reviewer blocks, within the round bound.

    Returns the rounds run, the last verdict, and the draft set that verdict
    is about: for every language the newest revised draft where one was
    written, otherwise the draft the previous verdict covered. That set is
    always complete, which is what the release needs.
    """
    rounds = 0
    while (
        outcome.verdict == "raise"
        and outcome.blocks
        and advisory_enabled
        and rounds < settings.review_revision_rounds
    ):
        revised = revision.revise_story(
            session,
            story=story,
            drafts=drafts,
            blocks=outcome.blocks,
            client=client,
            settings=settings,
        )
        if not any(r.kept for r in revised):
            break
        rounds += 1
        session.flush()
        session.refresh(story)
        drafts = {**drafts, **newest_drafts(story)}
        again = triage.triage_story(
            session,
            story,
            drafts,
            client,
            settings,
            advisory_enabled=advisory_enabled,
            revision_round=rounds,
        )
        if again is None:
            break
        outcome = again
    return rounds, outcome, drafts


@asset(
    group_name=GROUP,
    compute_kind="apertus",
    deps=[synthesize],
    retry_policy=RETRY,
)
def triage_syntheses(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    """Read every fresh synthesis against its sources; publish or raise.

    Owner's decision of 2026-08-28 (see `synthesis/triage.py`). One model call
    per story covers all three languages. Approved stories publish here when
    `review_auto_publish` is on; raised ones wait for a human with the reason
    attached. A story whose review call failed is neither -- it stays
    un-triaged and is retried next run, and if *every* call failed the asset
    fails, because that is an outage and not a batch of hard cases.
    """
    settings = get_settings()
    advisory_enabled = budget_left(context, db, None)
    if not advisory_enabled and settings.release_policy != "private_alpha":
        return Output(0, metadata={"skipped": CAP_REACHED})
    client = llm.client()
    approved = raised = failed = skipped = revised_ok = revised_still = revision_failed = 0
    with db.session() as session:
        queue = _awaiting_review(session)
    context.log.info("%d stories awaiting review", len(queue))

    def one(slug: str) -> tuple[str, str]:
        try:
            with db.session() as session:
                return _triage_slug(
                    session, slug, client, settings, advisory_enabled=advisory_enabled
                )
        except ReleaseNotReadyError as exc:
            # One stale or incomplete story must not roll back the other
            # independent story transactions in this batch. The session
            # context rolls this story back; a later source-matched synthesis
            # may release it while every other result continues to commit.
            context.log.warning("release blocked /%s: %s", slug, exc)
            return "release_blocked", str(exc)

    guarded = per_item(one, context=context, asset="triage_syntheses", default=("failed", ""))

    # Stories are independent; one call each, `llm_concurrency` abreast.
    batch = queue[: settings.review_batch_size]
    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        for index, (slug, (outcome, summary)) in enumerate(
            zip(batch, pool.map(guarded, batch), strict=True), 1
        ):
            revision_failed += outcome.endswith("_revision_failed")
            if outcome.startswith("approve"):
                approved += 1
                revised_ok += outcome.endswith("_after_revision")
            elif outcome.startswith("raise"):
                raised += 1
                revised_still += outcome.endswith("_after_revision")
                context.log.info("raised /%s: %s", slug, summary)
            elif outcome == "failed":
                failed += 1
            else:
                skipped += 1
            if index % 10 == 0 or index == len(batch):
                context.log.info(
                    "triaged %d/%d (approved %d, raised %d, failed %d)",
                    index,
                    len(batch),
                    approved,
                    raised,
                    failed,
                )
    fail_if_nothing_worked(asset="triage_syntheses", done=approved + raised, failed=failed)
    return Output(
        approved + raised,
        metadata={
            "approved": approved,
            "raised": raised,
            "approved_after_revision": revised_ok,
            "raised_after_revision": revised_still,
            "revision_failed": revision_failed,
            "review_failed": failed,
            "already_triaged": skipped,
            "auto_publish": settings.review_auto_publish,
            "model": settings.model_review or settings.model_synthesis,
        },
    )


@asset(
    deps=[triage_syntheses],
    group_name="synthesis",
    description=(
        "Generate 45-degree halftone WebP editorial illustrations via Black Forest Labs "
        "(EU) and upload them to Infomaniak S3 for published stories missing one."
    ),
)
def story_illustrations(
    context: AssetExecutionContext, db: PostgresResource, llm: LlmResource
) -> Output[int]:
    from unbubble_pipeline import illustrations

    settings = get_settings()
    if not settings.bfl_api_key or (
        not settings.illustrations_s3_bucket and not settings.illustrations_local_dir
    ):
        return Output(0, metadata={"skipped": "bfl_or_storage_unconfigured"})
    if not budget_left(context, db, None):
        return Output(0, metadata={"skipped": CAP_REACHED})
    with db.session() as session:
        pending_ids = [
            s.id for s in illustrations.pending_stories(session, settings.illustrations_batch_size)
        ]

    client = llm.client()
    done = failed = 0
    for story_id in pending_ids:
        with db.session() as session:
            story = session.get(Story, story_id)
            if story is None or story.illustration_key is not None:
                continue
            try:
                key = illustrations.generate_for_story(session, story, client, settings)
                if key:
                    done += 1
            except Exception as exc:  # noqa: BLE001  # one story must not block the batch; counted below
                failed += 1
                context.log.warning("illustration failed /%s: %s", story.slug, exc)

    fail_if_nothing_worked(asset="story_illustrations", done=done, failed=failed)
    return Output(
        done,
        metadata={
            "generated": done,
            "failed": failed,
            "model": f"bfl/{settings.bfl_model}:{settings.bfl_mode}",
        },
    )
