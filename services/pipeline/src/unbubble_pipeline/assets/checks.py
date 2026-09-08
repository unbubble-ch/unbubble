"""Asset checks: invariants this week's incidents would have tripped.

Each one is a fact the product already promises somewhere in prose, turned into
a check that runs beside the asset that can break it and shows red in the same
UI the schedule does. A check that fails does not stop the run -- it makes the
failure visible where the next hourly run will otherwise paper over it.
"""

from datetime import UTC, datetime, timedelta

from dagster import AssetCheckExecutionContext, AssetCheckResult, AssetCheckSeverity, asset_check
from sqlalchemy import func, select

from unbubble_core.enums import Language, StoryStatus, SynthesisStatus
from unbubble_core.models import Article, Outlet, Story, StoryArticle, Synthesis
from unbubble_pipeline.assets.clustering import story_gate
from unbubble_pipeline.assets.ingestion import sitemap_poll
from unbubble_pipeline.assets.synthesis import synthesize
from unbubble_pipeline.resources import PostgresResource

#: A published story may lack a synthesis for this long -- one hourly cycle plus
#: the batch it may have missed -- before that is a defect rather than latency.
SYNTHESIS_GRACE = timedelta(hours=3)


@asset_check(
    asset=sitemap_poll,
    description="No NZZ am Sonntag URL is stored under the nzz outlet.",
)
def nzz_am_sonntag_excluded(
    context: AssetCheckExecutionContext, db: PostgresResource
) -> AssetCheckResult:
    """NZZ am Sonntag is a separately measured title (CLAUDE.md 3.1).

    The exclusion lives in a feed's `config.exclude_pattern`; an image built
    before that option existed ignored it and ingested 25 such URLs on
    2026-08-27. This check is the difference between finding that by accident
    and finding it on the next run.
    """
    with db.session() as session:
        leaked = session.scalar(
            select(func.count())
            .select_from(Article)
            .join(Outlet, Outlet.id == Article.outlet_id)
            .where(Outlet.slug == "nzz", Article.url.like("%/nzz-am-sonntag/%"))
        )
    return AssetCheckResult(
        passed=(leaked or 0) == 0,
        severity=AssetCheckSeverity.ERROR,
        metadata={"leaked_urls": leaked or 0},
    )


@asset_check(asset=story_gate, description="Every story has at least one member article.")
def stories_have_members(
    context: AssetCheckExecutionContext, db: PostgresResource
) -> AssetCheckResult:
    with db.session() as session:
        orphans = session.scalar(
            select(func.count())
            .select_from(Story)
            .where(
                Story.status != StoryStatus.RETRACTED,
                ~select(StoryArticle.story_id).where(StoryArticle.story_id == Story.id).exists(),
            )
        )
    return AssetCheckResult(
        passed=(orphans or 0) == 0,
        severity=AssetCheckSeverity.ERROR,
        metadata={"stories_without_members": orphans or 0},
    )


@asset_check(
    asset=synthesize,
    description="Every published story older than the grace period has a published "
    "synthesis in all three languages.",
)
def published_stories_are_synthesised(
    context: AssetCheckExecutionContext, db: PostgresResource
) -> AssetCheckResult:
    """ "Zusammenfassung folgt" is acceptable for an hour, not for a week.

    Two stories sat that way after the 2026-08-25 backfill because the
    guardrail had exhausted their retries; nothing surfaced it. WARN rather than
    ERROR, because the fix is usually "wait for the next batch" and an error
    on every run would train people to ignore the check.
    """
    cutoff = datetime.now(UTC) - SYNTHESIS_GRACE
    with db.session() as session:
        complete = (
            select(Synthesis.story_id)
            .join(Story, Story.id == Synthesis.story_id)
            .where(
                Synthesis.status == SynthesisStatus.PUBLISHED,
                Synthesis.source_revision == Story.source_revision,
            )
            .group_by(Synthesis.story_id)
            .having(func.count(func.distinct(Synthesis.language)) >= len(Language))
        )
        missing = session.scalars(
            select(Story.slug).where(
                Story.status == StoryStatus.PUBLISHED,
                Story.first_published_at < cutoff,
                Story.id.not_in(complete),
            )
        ).all()
    return AssetCheckResult(
        passed=not missing,
        severity=AssetCheckSeverity.WARN,
        metadata={"stories_missing_synthesis": len(missing), "slugs": list(missing[:20])},
    )


ALL_CHECKS = [nzz_am_sonntag_excluded, stories_have_members, published_stories_are_synthesised]
