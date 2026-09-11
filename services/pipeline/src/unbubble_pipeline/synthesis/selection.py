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

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import get_settings
from unbubble_core.enums import ALL_LANGUAGES, StoryStatus, SynthesisStatus
from unbubble_core.models import Article, Story, StoryArticle, Synthesis, SynthesisReview
from unbubble_core.sources import distinct_newsrooms, is_confirmed_commentary

#: How many times one language of one story may be rejected at a given prompt
#: before we stop retrying it. Nothing is near this today -- every rejected pair
#: has been tried exactly once -- and it exists only so a story the model can
#: never get past the guardrails cannot consume a slot in every run forever.
MAX_REJECTED_ATTEMPTS = 3
#: How many times a story the triage *raised* is re-synthesised at a given
#: prompt before it is left to the human. A raise is often transient -- on
#: 2026-08-28 one fp4 host made the model loop, and 38 candidates were raised
#: in two hours for text the next host got right -- so a raised story earns a
#: fresh attempt after the cooldown, twice. Persistent raises stay raised.
MAX_RAISED_RETRIES = 2


def raised_attempts_per_language(prompt_version: str) -> Select[tuple[uuid.UUID, int]]:
    """How many times each language of a raised story has been attempted.

    Grouped by language and not only by story, which is the whole point.
    Versions are numbered per (story, language) and the three do not always
    advance together -- a language whose synthesis failed validation stays
    behind -- so counting distinct versions story-wide reports the union of
    three sequences as one attempt count. Measured over the live corpus: twelve
    stories where that overstated the attempts, one reading five where the
    most-attempted language had three. The bound is two, so a story raised for
    the first time could be retired from the retry immediately, which is the
    opposite of what a retry bound is for.
    """
    return (
        select(
            Synthesis.story_id.label("story_id"),
            func.count(func.distinct(Synthesis.version)).label("attempts"),
        )
        .join(Story, Story.id == Synthesis.story_id)
        .join(SynthesisReview, SynthesisReview.synthesis_id == Synthesis.id)
        .where(
            Synthesis.prompt_version == prompt_version,
            Synthesis.source_revision == Story.source_revision,
            Synthesis.status == SynthesisStatus.DRAFT,
            SynthesisReview.reviewer.like("llm:%"),
            SynthesisReview.verdict == "raise",
        )
        .group_by(Synthesis.story_id, Synthesis.language)
    )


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
    exhausted_ids = set(session.scalars(exhausted))
    delivered_ids = set(session.scalars(delivered))
    # Stories whose current drafts at this prompt were raised by the triage:
    # delivered in the sense of "written", but not publishable. Below the retry
    # bound they are offered again after the cooldown, like an outgrown story.
    #
    # Counted per language and then maxed, not across the story. Versions are
    # numbered per (story, language) and the three do not always advance
    # together -- a language whose synthesis failed validation stays behind --
    # so counting distinct versions story-wide reports the union of three
    # sequences as one attempt count. Measured over the live corpus: twelve
    # stories where that overstated the attempts, one reading five for three,
    # and the bound is two. A story raised for the first time could therefore
    # be retired from the retry immediately, which is the opposite of what the
    # bound is for.
    raised_per_language = raised_attempts_per_language(prompt_version).subquery()
    raised_rows = session.execute(
        select(raised_per_language.c.story_id, func.max(raised_per_language.c.attempts)).group_by(
            raised_per_language.c.story_id
        )
    ).all()
    raised_retry_ids = {story_id for story_id, n in raised_rows if n < MAX_RAISED_RETRIES}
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
    # When each story was last attempted at this prompt, so a story that has
    # since grown can be offered again.
    # A dict comprehension here trips ruff's "rewrite using dict()", and dict()
    # over a Sequence[Row] trips mypy. A loop satisfies both.
    last_attempt: dict[uuid.UUID, datetime] = {}
    for story_id, attempted in session.execute(
        select(Synthesis.story_id, func.max(Synthesis.created_at))
        .where(Synthesis.prompt_version == prompt_version)
        .group_by(Synthesis.story_id)
    ).all():
        last_attempt[story_id] = attempted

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

    settings = get_settings()
    cooldown = timedelta(hours=settings.resynthesis_cooldown_hours)
    chosen: list[Story] = []
    for story in candidates:
        if story.id in exhausted_ids:
            continue
        if story.id not in delivered_ids:
            chosen.append(story)  # never synthesised at this prompt
        elif story.id in raised_retry_ids:
            attempted = last_attempt.get(story.id)
            if attempted is not None and datetime.now(UTC) - attempted < cooldown:
                continue
            chosen.append(story)  # raised by the triage; one more try after the cooldown
        else:
            attempted = last_attempt.get(story.id)
            if attempted is None or datetime.now(UTC) - attempted < cooldown:
                continue
            if outgrown(story, attempted) is not None:
                chosen.append(story)
        if len(chosen) >= limit:
            break
    return chosen


def outgrown(story: Story, since: datetime) -> str | None:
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

    new_newsrooms = distinct_newsrooms(current) - distinct_newsrooms(before)
    if new_newsrooms:
        return f"{len(new_newsrooms)} new newsroom(s) since the last synthesis"

    new_languages = {a.language for a in current} - {a.language for a in before}
    if new_languages:
        # Reachable on its own: an outlet already counted can publish in a
        # second language, and a blind-spot claim about that region is now false.
        return f"new language coverage: {', '.join(sorted(x.value for x in new_languages))}"
    return None
