"""Which stories a Stage 2 batch spends itself on.

Two questions, and they are separate on purpose. `stories_needing_synthesis`
asks what is *eligible* -- keyed on prompt version, so a prompt change is a
backfill rather than a deletion -- and `outgrown` asks whether a story that
already has text has since changed enough to need new text. A story can be
ineligible and outgrown at the same time, which is why the cooldown sits
between them.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import ALL_LANGUAGES, StoryStatus, SynthesisStatus
from unbubble_core.llm.pricing import peak_tariff
from unbubble_core.models import (
    Article,
    Outlet,
    Story,
    StoryArticle,
    StoryCommentary,
    StoryRelease,
    Synthesis,
)
from unbubble_core.ratings import bucket_of
from unbubble_core.sources import distinct_newsrooms, is_confirmed_commentary

log = structlog.get_logger(__name__)

#: How many times one language of one story may be rejected at a given prompt
#: before we stop retrying it. Nothing is near this today -- every rejected pair
#: has been tried exactly once -- and it exists only so a story the model can
#: never get past the guardrails cannot consume a slot in every run forever.
MAX_REJECTED_ATTEMPTS = 3


def stories_needing_synthesis(session: Session, prompt_version: str, limit: int) -> list[Story]:
    """Stories without a usable synthesis at this prompt version.

    Keying on prompt version is what makes a prompt improvement a backfill: bump
    the prompt, and every story becomes eligible again without deleting
    anything.

    A *rejected* synthesis does not count as delivered. It used to: any row at
    this prompt made the story ineligible, so a story whose Italian attempt was
    vetoed was blocked from ever being retried, and a fix to the guardrails
    could never reach it -- the prompt hash captures prompt changes, and
    validation lives outside it. That is how 17 of 40 syntheses sat rejected
    under the August 2026 synthesis prompt while the site served Italian readers
    text from a long-superseded one.

    Bounded by `MAX_REJECTED_ATTEMPTS` so a story the model genuinely cannot get
    right does not occupy a slot in every run for the rest of time.
    """
    delivered = (
        select(Synthesis.story_id)
        .join(Story, Story.id == Synthesis.story_id)
        .where(
            Synthesis.prompt_version == prompt_version,
            Synthesis.source_revision == Story.source_revision,
            Synthesis.status.in_((SynthesisStatus.PUBLISHED, SynthesisStatus.DRAFT)),
        )
        .group_by(Synthesis.story_id)
        .having(func.count(func.distinct(Synthesis.language)) >= len(ALL_LANGUAGES))
    )
    per_language = (
        select(Synthesis.story_id.label("story_id"), func.count().label("attempts"))
        .join(Story, Story.id == Synthesis.story_id)
        .where(
            Synthesis.prompt_version == prompt_version,
            Synthesis.source_revision == Story.source_revision,
            Synthesis.status == SynthesisStatus.REJECTED,
        )
        .group_by(Synthesis.story_id, Synthesis.language)
        .subquery()
    )
    exhausted = (
        select(per_language.c.story_id)
        .group_by(per_language.c.story_id)
        .having(func.max(per_language.c.attempts) >= MAX_REJECTED_ATTEMPTS)
    )
    # Annotated because a subquery's columns are untyped, so mypy cannot infer
    # the element type from the select.
    exhausted_ids: set[uuid.UUID] = set(session.scalars(exhausted))
    delivered_ids = set(session.scalars(delivered))
    # At least two extracted outlets, *or* a story the gate deliberately promoted
    # on one newsroom. The two-outlet floor exists so a batch is not spent on
    # stories that can only be skipped -- that is how the first run synthesised
    # nothing at all -- but a single-newsroom story is not one of those: the gate
    # admitted it on purpose, because the only left-rated newsroom we can ingest
    # reports events nobody else does, and its solitary pieces are the entire
    # left-hand perspective available. Excluding them here would promote a story
    # and then never write it, leaving "Zusammenfassung folgt" on the page
    # permanently.
    ready = (
        select(StoryArticle.story_id)
        .join(Article, Article.id == StoryArticle.article_id)
        .join(Story, Story.id == StoryArticle.story_id)
        .where(
            Article.extraction.isnot(None),
            # Retracted and held stories are decisions already taken; writing
            # them again spends the batch on pages nobody will see (four
            # retracted sport stories were re-synthesised on 2026-08-28).
            Story.status.in_((StoryStatus.PUBLISHED, StoryStatus.CANDIDATE)),
        )
        .group_by(StoryArticle.story_id, Story.newsroom_count)
        .having(
            or_(
                func.count(func.distinct(Article.outlet_id)) >= 2,
                Story.newsroom_count == 1,
            )
        )
    )
    # When each story was last attempted at this prompt, and how many
    # non-rejected versions it already has at this prompt (in one language),
    # so mature stories can be capped against runaway re-synthesis loops.
    # A dict comprehension here trips ruff's "rewrite using dict()", and dict()
    # over a Sequence[Row] trips mypy. A loop satisfies both.
    last_attempt: dict[uuid.UUID, datetime] = {}
    for story_id, attempted in session.execute(
        select(Synthesis.story_id, func.max(Synthesis.created_at))
        .where(Synthesis.prompt_version == prompt_version)
        .group_by(Synthesis.story_id)
    ).all():
        last_attempt[story_id] = attempted

    version_counts: dict[uuid.UUID, int] = {}
    for story_id, lang_versions in session.execute(
        select(Synthesis.story_id, func.count(func.distinct(Synthesis.version)))
        .where(
            Synthesis.prompt_version == prompt_version,
            Synthesis.status != SynthesisStatus.REJECTED,
        )
        .group_by(Synthesis.story_id, Synthesis.language)
    ).all():
        version_counts[story_id] = max(version_counts.get(story_id, 0), int(lang_versions))

    # Stories never attempted at this prompt go first, and only then the widest.
    #
    # Ordering on `newsroom_count` alone is right for a steady state and wrong
    # after a prompt change, because a prompt change makes *every* story eligible
    # again (that is the backfill design, above) and the already-published ones
    # are precisely the widely-covered ones. Measured on 2026-08-25, with 367
    # stories eligible after the Stage 2 prompt dropped its numeric scores: five
    # passes moved `delivered` 13 -> 35 while the never-attempted count moved
    # 247 -> 244. The queue was rewording pages that were already live, and the
    # 28 French-only and Italian-only stories -- which existed at all only
    # because that day's ingestion audit recovered Blick Romandie, watson
    # Romandie and Le Temps -- sat at `newsroom_count` 2 and 1, roughly 248
    # stories deep, about seventeen hours away.
    #
    # A story with no synthesis has nothing on the page; a story being
    # backfilled has last version's text. Serving the first group sooner costs
    # the second group only wording, so unseen coverage outranks rewording. Note
    # the cross-language stories benefit *incidentally* rather than by a rule of
    # their own: they are new, and newness is what is being prioritised. A
    # cheaper-looking "single-region first" rule would have been a thumb on the
    # scale for the sections this product is judged by.
    attempted_here = select(Synthesis.story_id).where(Synthesis.prompt_version == prompt_version)
    attempted_current_sources = (
        select(Synthesis.story_id)
        .join(Story, Story.id == Synthesis.story_id)
        .where(Synthesis.source_revision == Story.source_revision)
    )
    candidates = session.scalars(
        select(Story)
        .options(
            selectinload(Story.story_articles)
            .selectinload(StoryArticle.article)
            .selectinload(Article.outlet)
            .selectinload(Outlet.ratings),
            selectinload(Story.commentary)
            .selectinload(StoryCommentary.article)
            .selectinload(Article.outlet)
            .selectinload(Outlet.ratings),
            # `offer` reads when the live release was made.
            selectinload(Story.published_release),
        )
        .where(Story.id.in_(ready))
        .order_by(
            # New stories first of all: a CANDIDATE has nothing on the page yet
            # and cannot publish until it is synthesised and triaged. After a
            # prompt bump the whole live corpus is "never attempted at this
            # prompt" too, and on 2026-08-28 that put 400 rewordings ahead of
            # the day's 30 new stories for six hours.
            (Story.status != StoryStatus.CANDIDATE).asc(),
            # A source change makes the story disappear from the API until a
            # matching synthesis is approved. Restore those before spending a
            # batch slot on an ordinary prompt-version backfill.
            Story.id.in_(attempted_current_sources).asc(),
            # Postgres sorts false before true, so ascending is "untouched first".
            Story.id.in_(attempted_here).asc(),
            Story.newsroom_count.desc(),
            Story.first_published_at.desc(),
        )
    ).unique()

    # When each story first reached readers, which sets its cooldown phase.
    first_release: dict[uuid.UUID, datetime] = {}
    for story_id, released in session.execute(
        select(StoryRelease.story_id, func.min(StoryRelease.created_at)).group_by(
            StoryRelease.story_id
        )
    ).all():
        first_release[story_id] = released

    settings = get_settings()
    now = datetime.now(UTC)
    chosen: list[Story] = []
    deferred = 0
    for story in candidates:
        if story.id in exhausted_ids:
            continue
        decision = offer(
            story,
            delivered=story.id in delivered_ids,
            last_attempt=last_attempt.get(story.id),
            released_at=story.published_release.created_at if story.published_release else None,
            first_released_at=first_release.get(story.id),
            version_count=version_counts.get(story.id, 0),
            now=now,
            settings=settings,
        )
        if decision == "defer":
            deferred += 1
        if decision != "now":
            continue
        chosen.append(story)
        if len(chosen) >= limit:
            break
    if deferred:
        log.info("synthesis.deferred_to_off_peak", stories=deferred)
    return chosen


def offer(
    story: Story,
    *,
    delivered: bool,
    last_attempt: datetime | None,
    released_at: datetime | None,
    now: datetime,
    settings: Settings,
    first_released_at: datetime | None = None,
    version_count: int = 0,
) -> Literal["now", "skip", "defer"]:
    """Whether one eligible story is written in this batch.

    Immediately when the story has no text at this prompt yet, or nothing on
    the page: a first synthesis is the product and waits for nothing. Every
    other re-write -- a released story whose sources have since grown, as
    much as a delivered one whose evidence was refreshed -- goes through the
    cost rules: the cooldown, a change a reader could see (`outgrown`), and
    the off-peak tariff.

    The grown-sources case once skipped all three. `delivered` is keyed on
    the story's current ``source_revision``, every new member moves that, and
    a story that was not delivered was taken as never written: measured on
    2026-10-02, 112 of 143 re-writes of released stories came within the six
    hours `resynthesis_cooldown_hours` promises, 55 of them within ninety
    minutes (docs/evaluations/2026-10-02-story-fragmentation.md).

    What changed is read against the text readers have: the release, for a
    story whose current sources have no complete text, so that a re-write the
    guardrails rejected is tried again once the cooldown has passed; the last
    attempt, for a delivered one.

    The cooldown has two phases (decision 0027, the owner's, 2026-10-02):
    `resynthesis_cooldown_first_day_hours` while the story's first release is
    younger than `resynthesis_first_day_hours`, `resynthesis_cooldown_hours`
    after that. Counted from the first release rather than from the founding
    coverage, because the cooldown is about text readers have: a story whose
    first release came hours after its first report, as a fast-growing one
    does, would otherwise spend its busiest hours on the page already in the
    slow phase.
    """
    if last_attempt is None or (not delivered and released_at is None):
        return "now"
    if settings.resynthesis_max_versions > 0 and version_count >= settings.resynthesis_max_versions:
        return "skip"
    if now - last_attempt < cooldown(first_released_at or released_at, now, settings):
        return "skip"
    if (
        outgrown(
            story,
            last_attempt if delivered or released_at is None else released_at,
        )
        is None
    ):
        return "skip"
    if waits_for_off_peak(story, now, settings):
        return "defer"
    return "now"


def cooldown(first_released_at: datetime | None, now: datetime, settings: Settings) -> timedelta:
    """How long a released story is left alone after a re-write: short on its first day."""
    first_day = timedelta(hours=settings.resynthesis_first_day_hours)
    if first_released_at is not None and now - first_released_at < first_day:
        return timedelta(hours=settings.resynthesis_cooldown_first_day_hours)
    return timedelta(hours=settings.resynthesis_cooldown_hours)


def waits_for_off_peak(story: Story, now: datetime, settings: Settings) -> bool:
    """Whether this re-write should wait for the provider's half-price hours.

    A story that already has a release is on the page; a re-write for a new
    article costs the same at 09:00 as at 10:00 UTC but twice as much under
    DeepSeek's weekday peak tariff, and readers do not see the hour's delay.
    A story with no release yet never waits: peak hours are the Swiss morning
    news window, and a first synthesis is the product. Measured over one
    production week, 19 % of calls fell in peak hours and cost 24 % of the
    synthesis spend; deferring the re-writes moves most of that.
    """
    return story.published_release_id is not None and peak_tariff(settings.model_synthesis, now)


def outgrown(story: Story, since: datetime, *, settings: Settings | None = None) -> str | None:
    """Why this story's synthesis is out of date, or None if it still holds.

    A story keeps absorbing articles for as long as its cluster stays inside the
    rolling window (docs/ARCHITECTURE.md 4.4), so the synthesis written on its third
    newsroom can end up describing a story that now has eight. Measured on the
    first fourteen published stories, six had grown since their synthesis, one
    by three newsrooms and one by five -- each of those insights names a
    minority of its own coverage.

    Worse than stale: the blind-spot section asserts that a language region has
    *no* coverage, and `validate_synthesis` checks that claim against the
    coverage that existed when the text was generated. If RTS publishes two
    hours later, the page carries a false claim that passed validation -- the
    exact failure the region check exists to prevent, arriving through time
    rather than through the model.

    The trigger is the *newsroom* set, not article arrival. A second Tamedia
    masthead carrying the same text is collapsed by `distinct_newsrooms` and
    changes nothing about the comparison, so it must not cost a re-run; on the
    observed corpus, triggering per article would have cost several times as
    much for no analytical gain. A new language region counts too, because that
    is what can falsify a blind spot.
    """
    before: list[Article] = []
    current: list[Article] = []
    # Members and commentary alike: since 2026-08-25 the synthesis reads both
    # (build_input), so a commentary from a newsroom the story had not heard
    # from is new material for the comparison -- and, when it is the first
    # voice from a language region, it falsifies a blind-spot claim exactly the
    # way a new member would. Counting only members here left the text stale
    # while the page beneath it showed the new card.
    linked = [(m.article, m.added_at) for m in story.story_articles]
    linked += [
        (c.article, c.added_at) for c in story.commentary if is_confirmed_commentary(c.article)
    ]
    for article, added in linked:
        extracted_at = (article.extraction or {}).get("extracted_at")
        if extracted_at:
            try:
                refreshed = datetime.fromisoformat(extracted_at)
                if refreshed.tzinfo is not None and refreshed > since:
                    return "article evidence refreshed since the last synthesis"
            except (TypeError, ValueError):
                pass  # Legacy metadata is not a trustworthy refresh timestamp.
        current.append(article)
        if added is not None and added <= since:
            before.append(article)

    new_languages = {a.language for a in current} - {a.language for a in before}
    if new_languages:
        # Reachable on its own: an outlet already counted can publish in a
        # second language, and a blind-spot claim about that region is now false.
        return f"new language coverage: {', '.join(sorted(x.value for x in new_languages))}"

    before_newsrooms = distinct_newsrooms(before)
    new_newsrooms = distinct_newsrooms(current) - before_newsrooms
    if not new_newsrooms:
        return None

    cfg = settings or get_settings()
    if len(before_newsrooms) >= cfg.resynthesis_mature_newsrooms:
        before_leans = {
            side
            for a in before
            if a.outlet is not None and (side := bucket_of(a.outlet, cfg)) is not None
        }
        current_leans = {
            side
            for a in current
            if a.outlet is not None and (side := bucket_of(a.outlet, cfg)) is not None
        }
        new_leans = current_leans - before_leans
        if new_leans:
            return f"new political lean coverage: {', '.join(sorted(new_leans))}"
        if len(new_newsrooms) < cfg.resynthesis_mature_min_new_newsrooms:
            return None

    return f"{len(new_newsrooms)} new newsroom(s) since the last synthesis"
