"""Jobs and schedules.

Ingestion and synthesis run through the day, and so does the count behind the
methodology page. Retention and the display-safe methodology samples run once
a night. Everything else is a backfill someone
triggers deliberately.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from dagster import (
    AssetSelection,
    DagsterRunStatus,
    DefaultScheduleStatus,
    RunsFilter,
    ScheduleDefinition,
    ScheduleEvaluationContext,
    define_asset_job,
)

from unbubble_pipeline.assets import (
    classify_kind,
    classify_opinion,
    cluster_stories,
    discover_debates,
    embed,
    extract_article,
    fetch_fulltext,
    link_commentary,
    methodology_figures,
    methodology_report,
    reader_stats,
    retention_purge,
    rss_poll,
    sitemap_poll,
    story_gate,
    story_illustrations,
    syndication_detect,
    synthesize,
    thread_stories,
    translate_headlines,
    triage_syntheses,
)
from unbubble_pipeline.run_queue import IN_FLIGHT

#: Every schedule keeps one wall clock. A cron read in UTC drifts an hour
#: against the newsroom day twice a year, which would move the nightly purge
#: and the retention window out from under each other.
SCHEDULE_TIMEZONE = "Europe/Zurich"

#: Run tag the coordinator limits to one at a time (deploy/dagster/dagster.yaml,
#: `tag_concurrency_limits`). Its own key rather than `dagster/concurrency_key`,
#: which newer Dagster versions also read for op-level pools.
QUEUE_TAG = "unbubble/queue"
#: The two lanes. Ingestion is network- and CPU-bound and wants to run often;
#: synthesis is model-bound and wants a budget. Before 2026-08-27 they were one
#: job, so a forty-minute synthesis batch delayed the next feed poll by forty
#: minutes -- and a stalled model call stalled ingestion with it.
INGEST_QUEUE = "ingest"
HOURLY_QUEUE = "hourly"  # synthesis lane; the backfill job shares it

INGEST_ASSETS = AssetSelection.assets(
    rss_poll,
    sitemap_poll,
    fetch_fulltext,
    classify_opinion,
    classify_kind,
    embed,
    syndication_detect,
    cluster_stories,
    story_gate,
    link_commentary,
    discover_debates,
    thread_stories,
)
SYNTHESIS_ASSETS = AssetSelection.assets(
    extract_article, translate_headlines, synthesize, triage_syntheses, story_illustrations
)
PROMPT_SOURCES = AssetSelection.keys("extract_prompt", "synthesis_prompt")

# Feeds to stories, every half hour. No model calls anywhere in it, so its
# duration is bounded by the crawl (fetch_fulltext at polite delays is the long
# pole, ~2.5 min on average, 24 min worst case) and it can run twice an hour
# without ever touching the spend cap.
ingest_job = define_asset_job(
    name="ingest",
    selection=INGEST_ASSETS,
    description=(
        "RSS/sitemaps -> full text -> opinion label -> embed -> cluster -> gate -> debates"
        " -> threads."
    ),
    tags={QUEUE_TAG: INGEST_QUEUE},
)

# Stories to syntheses, hourly, on its own lane. `include_sources` so the prompt
# files are *observed* on every run: an observable source asset only reports a
# new data version when something observes it, so without this the prompts would
# be declared as inputs and then never read. Observing is a file read and a
# sha256, free next to anything else here.
synthesis_job = define_asset_job(
    name="synthesise",
    selection=SYNTHESIS_ASSETS | PROMPT_SOURCES,
    description="Stage 1 extraction, headline gaps, Stage 2 synthesis -- the model-bound lane.",
    tags={QUEUE_TAG: HOURLY_QUEUE},
)

# The whole chain in one run, for a manual end-to-end pass (`dagster job launch
# -j hourly_pipeline`). Not scheduled since 2026-08-27; it carries both lane
# tags so it serialises against both scheduled jobs.
hourly_pipeline_job = define_asset_job(
    name="hourly_pipeline",
    selection=AssetSelection.all(include_sources=True)
    - AssetSelection.assets(retention_purge, methodology_figures, methodology_report, reader_stats),
    description="Everything except retention and the page snapshots, in one run. Manual use.",
    tags={QUEUE_TAG: HOURLY_QUEUE, "unbubble/ingest": INGEST_QUEUE},
)


def skip_while_running(*job_names: str) -> Callable[[ScheduleEvaluationContext], bool]:
    """A `should_execute` that declines the tick while any named job is in flight.

    Two guards, because they fail differently. The coordinator's
    `tag_concurrency_limits` stops two runs on one lane *executing* at once, but
    a stalled run still lets every later tick pile up as QUEUED -- and when the
    stall clears they all launch back to back, each doing the same work. On
    2026-08-27 that was 69 queued ticks behind four dead runs, and the moment
    the slots were freed, four identical runs began the same LLM batch.

    Skipping is right because every job here is idempotent and selects its own
    work: whatever this tick would have done, the next one does. A skipped tick
    shows in the schedule's tick history as SKIPPED with this reason, and
    `make health` alarms when successes stop arriving.
    """

    def guard(context: ScheduleEvaluationContext) -> bool:
        for name in job_names:
            in_flight = context.instance.get_runs(
                filters=RunsFilter(job_name=name, statuses=list(IN_FLIGHT)), limit=1
            )
            if in_flight:
                context.log.info(
                    "skipping tick: %s run %s is %s",
                    name,
                    in_flight[0].run_id,
                    in_flight[0].status.value,
                )
                return False
        return True

    return guard


# RUNNING, not the Dagster default of STOPPED: a deployment whose schedules
# have to be switched on by hand is a deployment that silently does nothing.
ingest_schedule = ScheduleDefinition(
    name="ingest_schedule",
    job=ingest_job,
    cron_schedule="7,37 * * * *",
    execution_timezone=SCHEDULE_TIMEZONE,
    default_status=DefaultScheduleStatus.RUNNING,
    should_execute=skip_while_running("ingest", "hourly_pipeline"),
)

#: The synthesis lane's cadence: at most one run in this long.
SYNTHESIS_EVERY = timedelta(minutes=55)
#: A synthesis run starts only this soon after an ingest run has finished, so
#: that it has the gap before the next ingest tick to itself.
SYNTHESIS_AFTER_INGEST = timedelta(minutes=12)
#: Past this, synthesis runs whatever ingestion is doing: a wedged ingest lane
#: must not stop the other lane as well.
SYNTHESIS_OVERDUE = timedelta(hours=2)
#: Run states that mean a run is over.
FINISHED = (DagsterRunStatus.SUCCESS, DagsterRunStatus.FAILURE, DagsterRunStatus.CANCELED)


def synthesis_skip_reason(
    *,
    lane_busy: bool,
    ingest_busy: bool,
    last_synthesis: datetime | None,
    last_ingest_end: datetime | None,
    now: datetime,
) -> str | None:
    """Why the synthesis lane should not start now, or None when it should.

    Synthesis must not overlap the step of an ingest run that attaches new
    articles. A story's drafts are written for its sources at one revision,
    and the review and the release refuse drafts for an older one; an
    attachment committed between the writing and the review makes the whole
    round worthless. The lane used to tick at :12 on the assumption that the
    :07 ingest was over by then. Measured on 2026-10-02 the :07 ingest ran
    11 to 18 minutes and attached at :12 to :15, inside every synthesis run:
    the Parmelin resignation gained articles in each of them and was written
    eight times without one review
    (docs/evaluations/2026-10-02-story-fragmentation.md).

    So the lane starts in the gap that opens when an ingest run finishes, at
    most once in `SYNTHESIS_EVERY`. A run that has not happened for
    `SYNTHESIS_OVERDUE` starts regardless, so a stuck ingest lane cannot hold
    synthesis back as well; `make health` reports the stuck lane itself.
    """
    if lane_busy:
        return "a synthesis run is in flight"
    since = None if last_synthesis is None else now - last_synthesis
    if since is not None and since < SYNTHESIS_EVERY:
        return "not due yet"
    if since is None or since >= SYNTHESIS_OVERDUE:
        return None
    if ingest_busy:
        return "waiting for the ingest run to finish"
    if last_ingest_end is not None and now - last_ingest_end > SYNTHESIS_AFTER_INGEST:
        return "waiting for the gap after the next ingest run"
    return None


def _when(timestamp: float | None) -> datetime | None:
    return None if timestamp is None else datetime.fromtimestamp(timestamp, tz=UTC)


def synthesis_due(context: ScheduleEvaluationContext) -> bool:
    """The synthesis schedule's `should_execute`; the rule is `synthesis_skip_reason`."""
    instance = context.instance

    def busy(*names: str) -> bool:
        return any(
            instance.get_runs(filters=RunsFilter(job_name=n, statuses=list(IN_FLIGHT)), limit=1)
            for n in names
        )

    last = instance.get_run_records(filters=RunsFilter(job_name="synthesise"), limit=1)
    ended = instance.get_run_records(
        filters=RunsFilter(job_name="ingest", statuses=list(FINISHED)), limit=1
    )
    last_synthesis = None
    if last:
        created = last[0].create_timestamp
        last_synthesis = created if created.tzinfo else created.replace(tzinfo=UTC)
    reason = synthesis_skip_reason(
        lane_busy=busy("synthesise", "synthesis_backfill", "hourly_pipeline"),
        ingest_busy=busy("ingest"),
        last_synthesis=last_synthesis,
        last_ingest_end=_when(ended[0].end_time) if ended else None,
        now=datetime.now(UTC),
    )
    if reason is not None:
        context.log.info("skipping tick: %s", reason)
        return False
    return True


# Every five minutes, and almost every tick is skipped: the rule above picks
# the first tick after an ingest run has finished, once an hour.
synthesis_schedule = ScheduleDefinition(
    name="synthesis_schedule",
    job=synthesis_job,
    cron_schedule="*/5 * * * *",
    execution_timezone=SCHEDULE_TIMEZONE,
    default_status=DefaultScheduleStatus.RUNNING,
    should_execute=synthesis_due,
)

# Observing on its own, for the case the hourly run is not what you want: after
# editing a prompt, this says immediately whether the change is live and which
# assets it made stale, without waiting for the top of the hour or spending a
# model call to find out.
observe_prompts_job = define_asset_job(
    name="observe_prompts",
    # By key: `AssetSelection.assets` takes definitions or keys, and an
    # observable source asset is a `SourceAsset`, which is neither.
    selection=AssetSelection.keys("extract_prompt", "synthesis_prompt"),
    description="Re-read the prompt files and record their hashes.",
)

retention_job = define_asset_job(
    name="retention",
    selection=AssetSelection.assets(retention_purge),
    description="Nightly purge of the analysis store.",
)

retention_schedule = ScheduleDefinition(
    name="nightly_retention_schedule",
    job=retention_job,
    cron_schedule="30 3 * * *",
    execution_timezone=SCHEDULE_TIMEZONE,
    default_status=DefaultScheduleStatus.RUNNING,
)


methodology_figures_job = define_asset_job(
    name="methodology_figures_refresh",
    selection=AssetSelection.assets(methodology_figures),
    description="Refresh the real-data samples shown on the methodology page.",
)


methodology_figures_schedule = ScheduleDefinition(
    name="methodology_figures_schedule",
    job=methodology_figures_job,
    cron_schedule="10 4 * * *",
    execution_timezone=SCHEDULE_TIMEZONE,
    default_status=DefaultScheduleStatus.RUNNING,
)

# Hourly, at a minute no other schedule uses: the counts move with ingestion
# (:07, :37) and synthesis (after an ingest run), and an hour is how stale the page may be --
# its SWR window in apps/web/nuxt.config.ts is the same hour. No queue tag:
# it only reads, and it shares no work with either lane. Skipped while a
# previous run is still in flight, for the same pile-up reason as the lanes.
methodology_report_job = define_asset_job(
    name="methodology_report_refresh",
    selection=AssetSelection.assets(methodology_report),
    description="Count the corpus, guardrail, triage and cost figures the methodology page serves.",
)

methodology_report_schedule = ScheduleDefinition(
    name="methodology_report_schedule",
    job=methodology_report_job,
    cron_schedule="50 * * * *",
    execution_timezone=SCHEDULE_TIMEZONE,
    default_status=DefaultScheduleStatus.RUNNING,
    should_execute=skip_while_running("methodology_report_refresh"),
)

reader_stats_job = define_asset_job(
    name="reader_stats_refresh",
    selection=AssetSelection.assets(reader_stats),
    description="Copy the day's reader statistics from Umami for the statistics page.",
)

# After midnight in Zurich, so "the last thirty days" and "last month" are
# complete days; after the methodology refresh, so the two never share a slot.
reader_stats_schedule = ScheduleDefinition(
    name="reader_stats_schedule",
    job=reader_stats_job,
    cron_schedule="40 4 * * *",
    execution_timezone=SCHEDULE_TIMEZONE,
    default_status=DefaultScheduleStatus.RUNNING,
)

# The deliberate backfill: the three LLM assets, nothing upstream, launched by
# hand with a story limit and a franc ceiling (`make ops ARGS="backfill --limit
# 20 --max-usd 2"`). Same queue key as the hourly run so the two never
# synthesise the same stories at once. This is what a prompt change is tried on
# before it reaches the corpus (docs/ARCHITECTURE.md 7.4): thirteen prompt versions in six
# days each re-queued every published story, at about USD 20 a time.
synthesis_backfill_job = define_asset_job(
    name="synthesis_backfill",
    selection=AssetSelection.assets(
        extract_article, translate_headlines, synthesize, triage_syntheses
    ),
    description="Extract + synthesise a bounded batch; run by hand with limits.",
    tags={QUEUE_TAG: HOURLY_QUEUE},
)

ALL_JOBS = [
    ingest_job,
    synthesis_job,
    hourly_pipeline_job,
    observe_prompts_job,
    retention_job,
    methodology_figures_job,
    methodology_report_job,
    reader_stats_job,
    synthesis_backfill_job,
]
ALL_SCHEDULES = [
    ingest_schedule,
    synthesis_schedule,
    retention_schedule,
    methodology_figures_schedule,
    methodology_report_schedule,
    reader_stats_schedule,
]
