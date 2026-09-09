"""Stage 2: one comparative synthesis per story, per language.

Three calls with identical input; only the output language differs. The input is
the Stage 1 extracts in their *original* languages -- Apertus reads DE/FR/IT
natively, and translating first would flatten exactly the nuance this product
exists to show (CLAUDE.md 7.1).

Syntheses are append-only. A prompt change ships as a backfill that writes
version n+1; version n keeps its reviews so the two can be compared on numbers.
"""

import uuid
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import (
    ALL_LANGUAGES,
    AnalysisScope,
    Language,
    RatingDimension,
    StoryStatus,
    SynthesisStatus,
)
from unbubble_core.llm.client import LlmClient, LlmError, is_scaleway
from unbubble_core.llm.langid import detect
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.llm.schemas import (
    ArticlePerspective,
    PerspectiveParagraph,
    StorySynthesis,
)
from unbubble_core.llm.validation import (
    ValidationReport,
    only_lean_failures,
    repair_outlet_slugs,
    strip_lean_claims,
    validate_synthesis,
)
from unbubble_core.models import Article, Story, StoryArticle, Synthesis
from unbubble_core.ratings import bucket_of
from unbubble_core.sources import distinct_newsrooms, group_sources, is_confirmed_commentary
from unbubble_pipeline.framing_inputs import profile_for, stable
from unbubble_pipeline.synthesis.ledger import dead_letter, record

log = structlog.get_logger(__name__)

PROMPT = "synthesis_v5"
#: The per-article paragraph, generated one call per newsroom.
PERSPECTIVE_PROMPT = "perspective_v3"
#: Version of non-prompt rules that change which evidence enters Stage 2.
#:
#: The original commentary linker admitted ordinary topically-related reports;
#: 109 live stories were synthesised with at least one such false commentary.
#: Filtering them changes the evidence as materially as a prompt edit, so it
#: must make those artefacts eligible for regeneration instead of leaving their
#: broadened headlines and comparisons published indefinitely.
INPUT_POLICY_VERSION = "scope-aware-framing-v2"
# A perspective is at most 600 characters by prompt and 900 by the defensive
# validator. Do not give it the global 12k-token synthesis allowance: a model
# ignoring the prose instruction can otherwise spend minutes and thousands of
# tokens filling an unconstrained JSON string before the application rejects
# it. 512 tokens comfortably holds the requested paragraph plus JSON.
PERSPECTIVE_MAX_OUTPUT_TOKENS = 512
SYSTEM = (
    "Du vergleichst, wie verschiedene Redaktionen dasselbe Ereignis rahmen. "
    "Du urteilst nie darueber, wer recht hat. Du antwortest ausschliesslich "
    "mit JSON nach dem vorgegebenen Schema."
)


def current_prompt_version() -> str:
    """Version the complete Stage 2 artefact, not only its main prompt.

    A synthesis contains per-newsroom paragraphs produced by a separate
    prompt. Tracking only ``PROMPT`` made Dagster notice a perspective prompt
    change while ``stories_needing_synthesis`` still considered every old row
    delivered. The combined digest is also stable and compact enough for the
    database column.
    """
    if get_settings().release_policy == "private_alpha":
        import hashlib

        return hashlib.sha256(
            "|".join(
                [
                    *(
                        load_prompt(p)[1]
                        for p in (
                            "synthesis_alpha_v1",
                            "framing_evidence_v2",
                            "framing_perspective_v2",
                        )
                    ),
                    INPUT_POLICY_VERSION,
                ]
            ).encode()
        ).hexdigest()[:32]
    return "+".join(
        (load_prompt(PROMPT)[1], load_prompt(PERSPECTIVE_PROMPT)[1], INPUT_POLICY_VERSION)
    )


LANGUAGE_NAMES = {Language.DE: "Deutsch", Language.FR: "français", Language.IT: "italiano"}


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


def stories_needing_synthesis(session: Session, prompt_version: str, limit: int) -> list[Story]:
    """Stories without a usable synthesis at this prompt version.

    Keying on prompt version is what makes a prompt improvement a backfill: bump
    the prompt, and every story becomes eligible again without deleting
    anything.

    A *rejected* synthesis does not count as delivered. It used to: any row at
    this prompt made the story ineligible, so a story whose Italian attempt was
    vetoed was blocked from ever being retried, and a fix to the guardrails
    could never reach it -- the prompt hash captures prompt changes, and
    validation lives outside it. That is how 17 of 40 syntheses at synthesis_v2
    sat rejected while the site served text from a prompt three versions old.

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
    from unbubble_core.models import SynthesisReview

    raised_rows = session.execute(
        select(Synthesis.story_id, func.count(func.distinct(Synthesis.version)))
        .join(Story, Story.id == Synthesis.story_id)
        .join(SynthesisReview, SynthesisReview.synthesis_id == Synthesis.id)
        .where(
            Synthesis.prompt_version == prompt_version,
            Synthesis.source_revision == Story.source_revision,
            Synthesis.status == SynthesisStatus.DRAFT,
            SynthesisReview.reviewer.like("llm:%"),
            SynthesisReview.verdict == "raise",
        )
        .group_by(Synthesis.story_id)
    ).all()
    raised_retry_ids = {story_id for story_id, n in raised_rows if n < MAX_RAISED_RETRIES}
    # Only stories with at least two *extracted* outlets: without that the
    # batch is spent on stories that can only be skipped, which is how the
    # first run managed to synthesise nothing at all.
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


def _without_quotes(output: StorySynthesis) -> StorySynthesis:
    """The same synthesis with every quotation removed.

    All of them, not just the offending one. The guardrail knows which quote
    failed, but a document that misattributed one sentence has demonstrated it
    is guessing, and the remaining quotes passed a substring check rather than
    an authorship check -- the cheap, safe move is to publish the prose without
    quotations at all and let the next run try again.
    """
    return output.model_copy(
        update={
            "perspectives": [p.model_copy(update={"quote": None}) for p in output.perspectives],
            "claims": [
                c.model_copy(update={"quote": None, "quote_outlet_slug": None})
                for c in output.claims
            ],
        }
    )


def outgrown(story: Story, since: datetime) -> str | None:
    """Why this story's synthesis is out of date, or None if it still holds.

    A story keeps absorbing articles for as long as its cluster stays inside the
    rolling window (CLAUDE.md 4.4), so the synthesis written on its third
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


def build_input(story: Story, settings: Settings) -> tuple[dict[str, Any], dict[str, str]] | None:
    """The frozen input snapshot, plus per-outlet source text for validation.

    Extracts rather than article text, so retention can purge full text while
    syntheses stay reproducible (CLAUDE.md 6).
    """
    per_outlet: dict[str, list[dict[str, Any]]] = {}
    # Commentary is a perspective, not a second-class citizen.
    #
    # It used to be excluded here, and the result was a synthesis blind to a
    # third of its own page: the Neutralitätsinitiative story showed Watson, SRF
    # and Corriere del Ticino as commentary cards while "Was auffällt" discussed
    # NZZ and Weltwoche alone, because those were the only two Stage 2 could
    # see. For a product whose subject is *how newsrooms frame things*, an
    # argument about the story is at least as revealing as another report of the
    # event -- and CLAUDE.md 4.4 records that event clustering structurally
    # cannot hold such pieces, which is why `story_commentary` exists at all.
    # Excluding them from the synthesis meant the outlets that write mostly
    # commentary -- the measured poles, the ones the feature was built for --
    # were the least likely to be discussed.
    #
    # What does *not* change is the counting. `story_articles` still drives the
    # gate and the "7 Artikel, 3 Redaktionen" transparency figure, because those
    # answer "how many newsrooms reported this event" and a commentary did not.
    # The entry carries `is_commentary` so the prompt can say so plainly rather
    # than presenting an argument as a report.
    members = [(m.article, False) for m in story.story_articles]
    members += [
        (link.article, True) for link in story.commentary if is_confirmed_commentary(link.article)
    ]
    for article, is_commentary in members:
        if not article.extraction:
            continue
        # Syndicated copies add nothing to a comparison of newsrooms.
        if article.syndication_group_id and not article.is_syndication_primary:
            continue
        per_outlet.setdefault(article.outlet.slug, []).append(
            {
                "is_commentary": is_commentary,
                "outlet_name": article.outlet.name,
                "newsroom": article.outlet.newsroom.name,
                "language": article.language.value,
                # The measured bucket, spelled out so the prompt can write
                # "rechts eingestufte Medien wie X" without having to work it
                # out from a raw score and a threshold it cannot see.
                "lean_bucket": bucket_of(article.outlet, settings),
                "title": article.title,
                "extraction": article.extraction,
                "profile": profile_for(article.outlet, settings),
                "ratings": [
                    {
                        "dimension": rating.dimension.value,
                        "value": rating.value,
                        "scale": rating.scale,
                        "citation": rating.source_citation,
                    }
                    for rating in article.outlet.ratings
                    if rating.dimension == RatingDimension.LEFT_RIGHT
                ],
            }
        )
    # One outlet is enough *only* when the story genuinely has one member.
    #
    # This guard was the reason the whole single-article feature never reached a
    # page. The gate promotes a unique perspective at a floor of one newsroom and
    # the front page has a section built to show them, but Stage 2 refused every
    # one of them with "fewer than two outlets" -- so they were clustered,
    # selected, reranked, gated and then never synthesised, never approvable, and
    # both sections that display them were permanently empty.
    #
    # Nothing downstream actually needed two: `validate_synthesis` already gates
    # its "name at least two newsrooms" rule on there being two to name, and
    # `coverage_breakdown` reporting two regions with zero coverage is not a
    # degenerate case for a single-source story -- it is the most interesting
    # thing such a page can say.
    #
    # The distinction that matters is *deliberate* against *incomplete*: a
    # five-article story whose other four extractions failed must still be
    # refused, because writing it up as one newsroom's view would misdescribe it.
    #
    # `deliberate` is counted *after* syndication collapse, not before, and that
    # distinction stranded eight stories permanently. Each paired an RTS article
    # with a Le Temps one that syndication detection had marked a non-primary
    # copy -- both running the same agency wire. The loop above correctly drops
    # the copy, leaving one outlet; the old check then compared that against a
    # raw member count of two, decided the story was `incomplete` rather than
    # single-source, and returned None. Every run picked them first (they were
    # the only stories never attempted), skipped all of them, wrote no row, and
    # so never recorded an attempt -- an unbreakable loop that also stalled the
    # backfill behind it.
    #
    # Collapsing syndication is a *deliberate* reduction: after it the story
    # genuinely has one independent voice, which is exactly the case the
    # single-source path exists for. A failed extraction is not, which is why
    # the count below is of members that survived syndication rather than of
    # members that produced an extract.
    eligible = [
        membership
        for membership in story.story_articles
        if not (
            membership.article.syndication_group_id
            and not membership.article.is_syndication_primary
        )
    ]
    deliberate = len(eligible) == 1
    if not per_outlet:
        # Not "too few outlets": *no extraction at all*. A prerequisite failure,
        # and it was being logged under the other reason.
        log.warning("synthesis.skipped", story=story.slug, reason="no member has an extraction")
        return None
    if len(per_outlet) < 2 and not deliberate:
        log.info("synthesis.skipped", story=story.slug, reason="fewer than two extracted outlets")
        return None

    # Quote validation runs against verbatim material *only*: an outlet's
    # notable_quote. key_claims are Stage 1's own paraphrase, so presenting one
    # inside quotation marks attributes wording to a newsroom that it never
    # wrote. The model was doing exactly that -- condensing claims into
    # plausible-looking quotes -- and a laxer check would have let it through.
    # Every outlet keeps a key, empty when it has nothing quotable, so a quote
    # attributed to it fails rather than silently passing.
    quotable: dict[str, str] = {}
    for slug, entries in per_outlet.items():
        quotes = [
            str(entry["extraction"]["notable_quote"])
            for entry in entries
            if entry["extraction"].get("notable_quote")
        ]
        quotable[slug] = " \n ".join(quotes)

    return {"story_slug": story.slug, "outlets": per_outlet}, quotable


def render_extracts(snapshot: dict[str, Any]) -> str:
    return "\n\n".join(
        extract_block(slug, entry)
        for slug, entries in snapshot["outlets"].items()
        for entry in entries
    )


def extract_block(slug: str, entry: dict[str, Any]) -> str:
    """One article's block, as the model sees it.

    Split out of `render_extracts` so a single article can be rendered on its
    own: the per-newsroom paragraphs are now generated one call per article,
    and that call must see exactly one of these and nothing else.
    """
    extraction = entry["extraction"]
    rating = ""
    if entry["ratings"]:
        first = entry["ratings"][0]
        citation = first.get("citation") or {}
        bucket = BUCKET_LABELS.get(entry.get("lean_bucket") or "", "nicht eingestuft")
        # The resolved label and the study, and deliberately **no number**.
        #
        # The raw score used to sit right here beside the label, and the model
        # preferred it: told `Einstufung: Mitte` for outlets at 0, -2 and -6, it
        # wrote "die als links gemessenen Redaktionen wie SRF und RTS sowie die
        # Romandie-Le Temps" -- deriving a side from the sign of a number instead
        # of reading the word next to it. Nothing downstream needs the figure:
        # the prose is supposed to say "rechts eingestufte", never "+56", and the
        # page carries the exact value with its citation in the badge tooltip.
        # Removing it removes the temptation rather than policing it afterwards.
        rating = (
            f"\nEinstufung: {bucket} ({citation.get('study', 'fög')})"
            # Spelled as a prohibition as well as a fact, because the failure
            # was never ignorance of the label -- it was a paragraph that
            # grouped this newsroom with the wrong side two hundred tokens
            # later.
            f"\nDiese Redaktion NIE einer anderen Seite zuordnen als: {bucket}"
        )
    else:
        rating = "\nEinstufung: nicht eingestuft (von der Studie nicht gemessen)"
    region = REGION_LABELS.get(entry["language"], entry["language"])
    quote = extraction.get("notable_quote")
    quotable_line = (
        f"\nZitierfaehig (woertlich, nur dieser Satz): {quote}"
        if quote
        else "\nZitierfaehig: nichts - diese Redaktion darf nicht zitiert werden"
    )
    # Register and omissions are the evidence for two of the three
    # axes the insight has to cover -- how a newsroom argues, and what
    # it leaves out. Omitted from the block entirely when Stage 1 has
    # nothing, rather than printed empty: a blank "Auslassungen:" line
    # reads to the model as a finding of "nothing omitted", which is a
    # different claim from "not analysed".
    diction = extraction.get("diction")
    diction_line = f"\nSprachlicher Duktus: {diction}" if diction else ""
    omissions = extraction.get("omissions") or []
    omissions_line = (
        "\nAuslassungen:\n" + "\n".join(f"- {item}" for item in omissions) if omissions else ""
    )
    # Stated, not implied. A commentary is a full perspective and belongs in the
    # comparison -- but calling an argument a report would misdescribe both it
    # and the story, and the newsroom counts beside it deliberately exclude it
    # (CLAUDE.md 6). Naming the kind lets the synthesis write "X kommentiert"
    # rather than "X berichtet", which is the honest sentence in either case.
    kind = (
        "\nArt: Kommentar zum Thema (kein Bericht ueber das Ereignis; "
        "zaehlt nicht zur Redaktionszahl)"
        if entry.get("is_commentary")
        else ""
    )
    return (
        f"### {slug} — {entry['outlet_name']} "
        f"(Redaktion: {entry['newsroom']}, Sprachregion: {region}){rating}{kind}\n"
        f"Schlagzeile: {entry['title']}\n"
        f"Analysegrundlage: {extraction.get('input', {'scope': 'unknown'})}. "
        "Bei Teaser, gekuerztem oder unbekanntem Text keine Auslassungen "
        "des Gesamtartikels behaupten.\n"
        f"Frame: {extraction.get('frame')}\n"
        f"Ton: {extraction.get('tone')}"
        f"{diction_line}\n"
        f"Kernaussagen:\n"
        + "\n".join(f"- {claim}" for claim in extraction.get("key_claims") or [])
        + omissions_line
        + (
            "\nFraming observations (inferences, not quotations): " + stable(extraction["framing"])
            if extraction.get("framing")
            else ""
        )
        + (
            "\nFraming evidence scope: "
            + str(extraction.get("framing_scope") or AnalysisScope.FULL_TEXT.value)
            + (
                ". LIMITED INPUT: describe only what the supplied public preview or "
                "bounded text shows; never infer what the complete article omits."
                if extraction.get("framing_scope")
                in (AnalysisScope.PUBLIC_PREVIEW.value, AnalysisScope.TRUNCATED_TEXT.value)
                else ""
            )
            if extraction.get("framing")
            else ""
        )
        + (
            "\nSourced outlet context (not evidence of article stance): " + stable(entry["profile"])
            if entry.get("profile")
            else ""
        )
        + quotable_line
    )


REGION_NAMES = {"de": "Deutschschweiz", "fr": "Romandie", "it": "italienischsprachige Schweiz"}

#: How a measured position is named to the model, so it can group outlets by
#: it in prose without inventing a label of its own.
#: The measured side, written out in all three output languages at once.
#:
#: It used to be German only, and the synthesis is written in German, French or
#: Italian -- so for two runs in three the model had to translate the label
#: before using it, and translation is where it broke. The guardrail caught the
#: results: `Corriere del Ticino centro` for an outlet classified *right*,
#: `SRF News destra` for one classified *centre*, `NZZ Mitte` for a measured
#: right. 24 stories exhausted their retries on that alone and published with no
#: synthesis at all.
#:
#: Giving all three spellings costs a few tokens and removes the step that
#: failed. Same reasoning as dropping the raw score from this line: do not ask
#: the model to derive something it can be told.
BUCKET_LABELS = {
    "left": "links / gauche / sinistra",
    "centre": "Mitte / centre / centro",
    "right": "rechts / droite / destra",
}
REGION_LABELS = REGION_NAMES


_SCOPE_RANK = {
    AnalysisScope.FULL_TEXT.value: 0,
    AnalysisScope.TRUNCATED_TEXT.value: 1,
    AnalysisScope.PUBLIC_PREVIEW.value: 2,
}


def representative_with_framing(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Prefer usable full text over partial text and public previews."""
    usable = [entry for entry in entries if entry["extraction"].get("framing")]
    if not usable:
        return None
    return min(
        usable,
        key=lambda entry: _SCOPE_RANK.get(str(entry["extraction"].get("framing_scope")), 3),
    )


def coverage_breakdown(story: Story) -> tuple[str, set[str]]:
    """A per-region newsroom breakdown, and which regions genuinely have one.

    Spelled out explicitly rather than left for the model to infer from the
    per-outlet blocks below, because leaving it implicit is what produced a
    blind-spots section claiming "keine Berichterstattung aus der Romandie"
    while RTS Info's block sat a few hundred tokens above it. The returned set
    is also what the mechanical guardrail checks the output against
    (CLAUDE.md 7.3), so the prompt and the check agree by construction.

    **Commentary counts here too, and leaving it out reproduced the original
    bug one layer down.** With commentary excluded, a synthesis wrote "keine der
    beiden Sprachregionen Romandie oder italienischsprachige Schweiz ist
    vertreten" for a story whose sidebar showed `1/2 Svizzera italiana` --
    Corriere del Ticino had commented on it. Both halves were right about their
    own set and the page contradicted itself in front of the reader, which is
    exactly the failure that made commentary first-class in the first place.
    The blocks below label a commentary as one, so the model can still say a
    region only commented rather than reported.
    """
    articles = [membership.article for membership in story.story_articles]
    articles += [link.article for link in story.commentary if is_confirmed_commentary(link.article)]
    groups = group_sources(articles)
    by_region: dict[str, list[str]] = {code: [] for code in REGION_NAMES}
    for group in groups:
        by_region.setdefault(group.article.language.value, []).append(group.outlet.newsroom.name)

    lines = []
    for code, name in REGION_NAMES.items():
        newsrooms = sorted(set(by_region.get(code, [])))
        if newsrooms:
            lines.append(f"- {name}: {len(newsrooms)} Redaktion(en) -- {', '.join(newsrooms)}")
        else:
            lines.append(f"- {name}: keine Redaktion")
    covered = {code for code, newsrooms in by_region.items() if newsrooms}
    return "\n".join(lines), covered


def covering_outlets(snapshot: dict[str, Any]) -> dict[str, str]:
    """Slug -> display name for the outlets that did cover this story.

    What the insight must name. Keyed by slug so the check counts distinct
    newsrooms rather than distinct spellings, and carries the same display
    strings the model sees in the extract block headers.
    """
    return {
        str(slug): str(entries[0]["outlet_name"])
        for slug, entries in snapshot["outlets"].items()
        if entries
    }


def foreign_outlet_names(session: Session, present: set[str]) -> list[str]:
    """Outlets that exist but did not cover this story.

    Naming one of these in the prose is a false statement about a newsroom, and
    checking only the structured slug fields does not catch it.
    """
    from unbubble_core.models import Outlet

    return [
        name
        for name, slug in session.execute(select(Outlet.name, Outlet.slug))
        if slug not in present
    ]


def perspectives_for(
    session: Session,
    story: Story,
    snapshot: dict[str, Any],
    language: Language,
    client: LlmClient,
    settings: Settings,
) -> list[PerspectiveParagraph]:
    """One paragraph per newsroom, each from a call that saw only that article.

    This used to be part of the single Stage 2 call, and writing eight
    paragraphs in sequence produced exactly what writing prose in sequence
    produces: cohesion. A live synthesis said "nennt die gleichen Zahlen" --
    the same as whom? On the story page each paragraph is an independent card in
    an unpredictable order, so the antecedent does not exist and the sentence
    says nothing.

    Isolation fixes it by construction rather than by instruction: a model shown
    one article cannot compare it to another. It also makes misattribution
    impossible, because the caller knows which newsroom it asked about instead
    of trusting a slug in the answer.

    One newsroom's failure costs that paragraph, not the story: the card falls
    back to no "Unsere Einordnung", which is what it showed before this section
    existed.
    """
    template, _version = load_prompt(PERSPECTIVE_PROMPT)
    if settings.release_policy == "private_alpha":
        template, _version = load_prompt("framing_perspective_v2")
    model = f"openai/{settings.model_synthesis}"

    # Issued concurrently, and this is the one place in the pipeline where that
    # is unambiguously safe: each call sees exactly one article *by design* --
    # the isolation described above is what stops the model comparing newsrooms
    # it was not asked about -- so they share no state and their order cannot
    # matter. They also dominate the call count, 32 per story against ~7 for
    # everything else, so serialising them was most of a story's wall time.
    #
    # Only the model calls run in threads. `record()` and the session stay on
    # the calling thread: a SQLAlchemy Session is not thread-safe, and the
    # ordering of the log rows is worth nothing next to the risk.
    def call(
        slug: str, entries: list[dict[str, Any]]
    ) -> tuple[str, Any, Any, Exception | None, AnalysisScope | None]:
        # The representative article: one paragraph per newsroom is what the
        # page keys by, and a second block from the same masthead would only
        # give the model something to compare against.
        if settings.release_policy == "private_alpha":
            representative = representative_with_framing(entries)
            if representative is None:
                return slug, None, None, ValueError("No usable framing evidence"), None
            evidence = representative["extraction"]["framing"]
            scope = AnalysisScope(
                representative["extraction"].get("framing_scope") or AnalysisScope.FULL_TEXT.value
            )
            user = render(
                template,
                evidence=stable({"scope": scope.value, "analysis": evidence}),
                profile=stable(
                    {
                        **representative.get("profile", {}),
                        "article_headline": representative["title"],
                    }
                ),
                language=LANGUAGE_NAMES[language],
            )
        else:
            scope = AnalysisScope.FULL_TEXT
            user = render(
                template,
                target_language=language.value,
                target_language_name=LANGUAGE_NAMES[language],
                extract=extract_block(slug, entries[0]),
            )
        # The paragraph must be in the requested language. GLM answered one
        # perspective in Chinese (2026-08-28) and nothing checked: the section
        # checks cover insight, shared facts and blind spots, and a perspective
        # arrives from its own call. One corrective retry, then the paragraph is
        # dropped -- a card in the wrong language is worse than no card.
        prompt = user
        for attempt in range(2):
            try:
                output, result = client.structured(
                    model=model,
                    system=SYSTEM,
                    user=prompt,
                    schema=ArticlePerspective,
                    temperature=0.2,
                    max_tokens=PERSPECTIVE_MAX_OUTPUT_TOKENS,
                    # Scaleway's schema decoder expanded this short paragraph
                    # until the token limit; the identical prompt with JSON
                    # object mode finished in 70 tokens (2026-09-05 canary).
                    # Pydantic still validates every answer and corrective
                    # retries keep the original cacheable message prefix.
                    response_format=(
                        "json_object" if is_scaleway(settings.llm_api_base) else "json_schema"
                    ),
                )
            except Exception as exc:  # noqa: BLE001  # handed back to the caller, which records it in llm_call
                return slug, None, None, exc, scope
            detected = detect(output.text)
            if detected is None or detected == language:
                return slug, output, result, None, scope
            log.warning(
                "perspective.wrong_language",
                story=story.slug,
                outlet=slug,
                detected=detected.value,
                attempt=attempt,
            )
            prompt = (
                f"{user}\n\nDie vorige Antwort war auf {detected.value!r} statt "
                f"{LANGUAGE_NAMES[language]}. Schreibe `text` in {LANGUAGE_NAMES[language]}."
            )
        wrong = detected.value if detected is not None else "?"
        return (
            slug,
            None,
            None,
            RuntimeError(f"perspective in {wrong!r}, not {language.value!r}"),
            scope,
        )

    work = [(slug, entries) for slug, entries in snapshot["outlets"].items() if entries]
    if not work:
        return []

    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        done = list(pool.map(lambda pair: call(*pair), work))

    written: list[PerspectiveParagraph] = []
    for slug, output, result, exc, scope in done:
        if exc is not None:
            record(
                session,
                purpose="perspective",
                model=model,
                subject_id=story.id,
                error=str(exc),
            )
            log.warning("perspective.failed", story=story.slug, outlet=slug, error=str(exc)[:160])
            continue
        record(session, purpose="perspective", model=model, subject_id=story.id, result=result)
        written.append(
            PerspectiveParagraph(
                outlet_slug=slug,
                text=output.text,
                quote=output.quote,
                evidence_scope=scope or AnalysisScope.FULL_TEXT,
            )
        )

    return written


def synthesise_story(
    session: Session,
    story: Story,
    client: LlmClient,
    settings: Settings,
) -> dict[str, int]:
    """Produce and persist up to three syntheses. Never raises on model trouble."""
    built = build_input(story, settings)
    if built is None:
        return {"skipped": 1}  # build_input logged the actual reason

    snapshot, sources = built
    template, _main_prompt_version = load_prompt(
        "synthesis_alpha_v1" if settings.release_policy == "private_alpha" else PROMPT
    )
    prompt_version = current_prompt_version()
    extracts = render_extracts(snapshot)
    region_lines, covered_languages = coverage_breakdown(story)
    coverage = (
        f"{story.article_count} Artikel aus {story.newsroom_count} Redaktionen.\n\n"
        f"Abdeckung nach Sprachregion (Syndizierung bereits zusammengefasst):\n"
        f"{region_lines}\n\n"
        f'Nenne eine Sprachregion in "Was fehlt" nur dann als Leerstelle, wenn '
        f'sie oben mit "keine Redaktion" steht. Fuer eine Region mit '
        f'mindestens einer Redaktion darfst du hoechstens "duenn" oder '
        f'"nur eine Redaktion" schreiben, niemals "keine Berichterstattung".'
    )
    model = f"openai/{settings.model_synthesis}"
    foreign = foreign_outlet_names(session, set(sources))
    covering = covering_outlets(snapshot)
    # What the study actually measured for each covering outlet, so the guardrail
    # can check a lean *claim* against it rather than only checking that the
    # outlet exists. Language-independent, so it is built once.
    leans = {
        slug: entries[0].get("lean_bucket")
        for slug, entries in snapshot["outlets"].items()
        if entries
    }
    counts = {
        "published": 0,
        "rejected": 0,
        "failed": 0,
        "perspectives_failed": 0,
        "insight_dropped": 0,
        "blind_spots_dropped": 0,
        "quotes_dropped": 0,
        "lean_claims_stripped": 0,
        "slugs_repaired": 0,
    }

    for language in ALL_LANGUAGES:
        user = render(
            template,
            target_language=language.value,
            target_language_name=LANGUAGE_NAMES[language],
            coverage_summary=coverage,
            extracts=extracts,
        )
        try:
            output, result = client.structured(
                model=model, system=SYSTEM, user=user, schema=StorySynthesis, temperature=0.2
            )
        except LlmError as exc:
            record(session, purpose="synthesize", model=model, subject_id=story.id, error=str(exc))
            dead_letter(
                session,
                stage="synthesize",
                subject_id=story.id,
                payload={"story": story.slug, "language": language.value},
                error=str(exc),
            )
            counts["failed"] += 1
            continue
        except Exception as exc:  # noqa: BLE001  # recorded in llm_call, counted as failed; the asset raises when nothing worked
            record(session, purpose="synthesize", model=model, subject_id=story.id, error=str(exc))
            log.warning("synthesis.provider_error", story=story.slug, error=str(exc)[:200])
            counts["failed"] += 1
            continue

        record(session, purpose="synthesize", model=model, subject_id=story.id, result=result)

        # The per-newsroom paragraphs come from their own calls, one article
        # each, and are attached before validation so every downstream check --
        # outlet exists, quote verified, language correct -- still runs over one
        # complete synthesis.
        paragraphs = perspectives_for(session, story, snapshot, language, client, settings)
        expected = sum(1 for entries in snapshot["outlets"].values() if entries)
        counts["perspectives_failed"] += max(0, expected - len(paragraphs))
        output = output.model_copy(update={"perspectives": paragraphs})

        def check(candidate: StorySynthesis, target: Language = language) -> ValidationReport:
            return validate_synthesis(
                candidate,
                requested_language=target,
                sources=sources,
                foreign_outlet_names=foreign,
                covering_outlets=covering,
                outlet_leans=leans,
                covered_languages=covered_languages,
                quote_max_words=settings.quote_max_words,
            )

        # Identifier typos are repaired before anything is judged: `blic` is a
        # misspelling of an id, not a claim about a newsroom, and rejecting the
        # synthesis for it threw away sound text (GLM, 2026-08-28: five of
        # eight rejections). Only unambiguous repairs happen; the log says which.
        output, repairs = repair_outlet_slugs(output, covering)
        if repairs:
            log.info(
                "synthesis.slugs_repaired",
                story=story.slug,
                language=language.value,
                repairs=repairs,
            )
            counts["slugs_repaired"] += len(repairs)

        report = check(output)

        # One retry with the failures fed back, which is what CLAUDE.md 5
        # specifies for LLM output and what `client.structured` already does
        # for schema violations -- these checks are the other half of the same
        # contract, and without the retry a guardrail was a one-strike
        # rejection.
        #
        # Insight failures have to trigger it too. They are soft, so they leave
        # `ok` true, and gating the retry on `ok` alone meant the one failure a
        # second attempt actually fixes never got one: the insight was cleared
        # on the first try and the story lost its lead paragraph silently.
        # A misstated lean that is the *only* hard failure is stripped before any
        # retry is considered. The retry cannot add anything here: the study's
        # value is what it is, and the sentence that contradicts it goes either
        # way. Measured 2026-08-28 on GLM: 25 of 30 syntheses took the retry,
        # most of them for exactly this, at a full second synthesis call each
        # (~45 s, ~$0.0012) -- so the strip moved in front of it.
        if only_lean_failures(report):
            stripped = strip_lean_claims(
                output, language=language, covering_outlets=covering, outlet_leans=leans
            )
            second = check(stripped)
            if not second.errors:
                log.info(
                    "synthesis.lean_claims_stripped",
                    story=story.slug,
                    language=language.value,
                    removed=report.errors,
                )
                output, report = stripped, second
                counts["lean_claims_stripped"] += 1

        if report.wants_retry:
            retried = _retry_with_errors(
                client=client,
                model=model,
                user=user,
                errors=report.errors
                + report.insight_errors
                + report.insight_warnings
                + report.blind_spot_errors,
                covering=covering,
                session=session,
                story=story,
            )
            if retried is not None:
                # Carry the paragraphs onto the retry before checking it.
                #
                # The retry re-runs the *main* call, and that prompt no longer
                # asks for perspectives -- they come from their own per-newsroom
                # calls, which the retry does not repeat. So a retried output
                # arrives with `perspectives: []`, and taking it discarded every
                # paragraph the separate calls had just produced. A live story
                # covered by eight newsrooms published with an empty
                # "Perspektiven" heading and nothing under it, which is the one
                # section the product exists for.
                #
                # Nothing else needs this treatment: insight, shared facts,
                # blind spots and claims all come from the main call, so a retry
                # replacing them is exactly the point.
                retried = retried.model_copy(update={"perspectives": paragraphs})
                second = check(retried)
                # Take the retry when it is strictly better: valid where the
                # first was not, or fewer failures of either kind.
                if _is_better(second, report):
                    output, report = retried, second

        # After the retry, a misstated lean that is the *only* remaining hard
        # failure costs the sentence, not the synthesis (see strip_lean_claims).
        if only_lean_failures(report):
            stripped = strip_lean_claims(
                output, language=language, covering_outlets=covering, outlet_leans=leans
            )
            second = check(stripped)
            if not second.errors:
                log.info(
                    "synthesis.lean_claims_stripped",
                    story=story.slug,
                    language=language.value,
                    removed=report.errors,
                )
                output, report = stripped, second
                counts["lean_claims_stripped"] += 1

        # An insight that fails its own quality bar is cleared, and the rest of
        # the synthesis publishes without it. Discarding good perspectives
        # because the lead paragraph named no newsrooms was the wrong trade --
        # the page falls back to the shared-facts section, which is what it
        # showed before the insight existed.
        if report.drop_insight:
            log.info(
                "synthesis.insight_dropped",
                story=story.slug,
                language=language.value,
                reasons=report.insight_errors,
            )
            output = output.model_copy(update={"insight": ""})
            counts["insight_dropped"] += 1

        # A blind-spots section that names a covered region as silent is false,
        # and the falsehood is confined to that section. Clearing it publishes a
        # story without its "Was fehlt" line, which is a smaller loss than
        # withholding the insight and every perspective as well.
        if report.drop_blind_spots:
            log.info(
                "synthesis.blind_spots_dropped",
                story=story.slug,
                language=language.value,
                reasons=report.blind_spot_errors,
            )
            output = output.model_copy(update={"blind_spots": ""})
            counts["blind_spots_dropped"] += 1

        # An unverifiable quote is removed rather than allowed to sink the
        # document. Attributing words to a newsroom that never wrote them is the
        # worst thing this product can do, so it must not be published -- but
        # deleting the quote makes the document true, and the framing paragraph
        # around it never depended on it. By the quality report this one class
        # accounted for 265 of 688 guardrail failures.
        if report.drop_quotes:
            log.info(
                "synthesis.quotes_dropped",
                story=story.slug,
                language=language.value,
                reasons=report.quote_errors,
            )
            output = _without_quotes(output)
            counts["quotes_dropped"] += 1

        # A synthesis that fails the mechanical checks is stored as rejected,
        # never silently dropped: the review UI needs to see what was wrong,
        # and the story still publishes from extracts (CLAUDE.md 7.3).
        _persist(
            session,
            story=story,
            language=language,
            output=output,
            snapshot=snapshot,
            model=settings.model_synthesis,
            prompt_version=prompt_version,
            report=report.as_dict(),
            ok=report.ok,
        )
        counts["published" if report.ok else "rejected"] += 1
        if not report.ok:
            log.warning(
                "synthesis.rejected",
                story=story.slug,
                language=language.value,
                errors=report.errors,
            )
    return counts


def _is_better(candidate: ValidationReport, previous: ValidationReport) -> bool:
    """Whether a retry is worth taking over the first attempt.

    Compared on both kinds of failure, so a retry that fixes the naming but
    introduces nothing new wins, and one that trades a soft failure for a hard
    one loses.
    """
    if candidate.ok != previous.ok:
        return candidate.ok
    return candidate.total_failures() < previous.total_failures()


def _retry_with_errors(
    *,
    client: LlmClient,
    model: str,
    user: str,
    errors: list[str],
    covering: dict[str, str],
    session: Session,
    story: Story,
) -> StorySynthesis | None:
    """Ask again, with the mechanical failures spelled out.

    The covering newsrooms are listed again here, verbatim. Telling the model
    only that it "names 0 of 8 covering newsrooms" left it to go back and find
    them in a long extract block, and it kept returning the same nameless
    prose; handing it the exact strings it is allowed to use is what actually
    fixed it.

    Returns None on any provider trouble: a failed retry must leave the first
    attempt's verdict standing, never take the story down with it.
    """
    complaint = "\n".join(f"- {error}" for error in errors)
    names = ", ".join(sorted(covering.values()))
    retry_user = (
        f"{user}\n\n## Korrektur\n\n"
        "Dein vorheriger Versuch wurde von der maschinellen Pruefung "
        "abgelehnt:\n"
        f"{complaint}\n\n"
        f"Die Redaktionen, die diese Geschichte abgedeckt haben, heissen genau: "
        f"{names}.\n"
        "Verwende in `insight` mindestens zwei dieser Namen wortwoertlich. "
        "Wenn sich die Berichterstattung kaum unterscheidet, nenne die Namen "
        "und schreibe, dass sie uebereinstimmen -- das ist eine gueltige "
        "Aussage und verlangt keinen erfundenen Gegensatz.\n\n"
        "Behebe genau diese Punkte. Alles andere bleibt wie beschrieben. "
        "Erfinde nichts hinzu, um einen Punkt zu erfuellen."
    )
    try:
        retried, result = client.structured(
            model=model, system=SYSTEM, user=retry_user, schema=StorySynthesis, temperature=0.2
        )
    except Exception as exc:  # noqa: BLE001  # the first attempt stands; the failure is recorded in llm_call, not dropped
        record(
            session, purpose="synthesize_retry", model=model, subject_id=story.id, error=str(exc)
        )
        log.warning("synthesis.retry_failed", story=story.slug, error=str(exc)[:200])
        return None
    record(session, purpose="synthesize_retry", model=model, subject_id=story.id, result=result)
    return retried


def _persist(
    session: Session,
    *,
    story: Story,
    language: Language,
    output: StorySynthesis,
    snapshot: dict[str, Any],
    model: str,
    prompt_version: str,
    report: dict[str, object],
    ok: bool,
) -> None:
    next_version = (
        session.scalar(
            select(func.coalesce(func.max(Synthesis.version), 0)).where(
                Synthesis.story_id == story.id, Synthesis.language == language
            )
        )
        or 0
    ) + 1
    session.add(
        Synthesis(
            story_id=story.id,
            language=language,
            version=next_version,
            model=model,
            prompt_version=prompt_version,
            source_revision=story.source_revision or 1,
            input_snapshot=snapshot,
            headline=output.headline,
            sections={
                "insight": output.insight,
                "shared_facts": output.shared_facts,
                "perspectives": [p.model_dump(mode="json") for p in output.perspectives],
                "blind_spots": output.blind_spots,
            },
            output_md=_as_markdown(output, covering_outlets(snapshot)),
            claims=[claim.model_dump(mode="json") for claim in output.claims],
            # Draft, not published: launch runs in "a human approves
            # everything" mode (CLAUDE.md 7.4). Nothing reaches a reader
            # because a machine liked it.
            status=SynthesisStatus.DRAFT if ok else SynthesisStatus.REJECTED,
            validation_report=report,
        )
    )


HEADINGS = {
    Language.DE: ("Worum es geht", "Perspektiven", "Was fehlt"),
    Language.FR: ("De quoi il s'agit", "Perspectives", "Ce qui manque"),
    Language.IT: ("Di cosa si tratta", "Prospettive", "Cosa manca"),
}


def _as_markdown(output: StorySynthesis, names: Mapping[str, str] | None = None) -> str:
    """Render the structured output into the fixed section order (CLAUDE.md 7.2).

    ``names`` maps outlet slug to the masthead's display name. Without it the
    paragraphs are headed by raw slugs -- "**corriere-del-ticino**",
    "**rsi-news**" -- which is what a reviewer reading the card on a phone saw.
    The website never showed this because it renders from the structured
    `perspectives` field and looks the name up itself; only this rendering, the
    one a human actually reads before approving, had the slugs in it.
    """
    facts, perspectives, blind = HEADINGS[output.language]
    lines = [
        f"# {output.headline}",
        "",
        f"## {facts}",
        "",
        output.shared_facts,
        "",
    ]
    # Guarded like the blind-spots section below it, for the same reason: a
    # heading with nothing under it reads as an unfinished document. This is
    # belt and braces now that an empty Perspektiven is a hard validation
    # failure, but it is the cheap half of that lesson.
    if output.perspectives:
        lines += [f"## {perspectives}", ""]
    for paragraph in output.perspectives:
        shown = (names or {}).get(paragraph.outlet_slug, paragraph.outlet_slug)
        lines.append(f"**{shown}** — {paragraph.text}")
        if paragraph.quote:
            lines.append(f"> {paragraph.quote}")
        lines.append("")
    # Only if there is something under it. A guardrail can clear this section --
    # a false "no coverage from the Romandie" is dropped rather than allowed to
    # sink the whole synthesis -- and the heading was still printed, so a
    # reviewer reading it in Telegram saw a document that ended on an empty
    # "Was fehlt" and reasonably read the whole thing as unfinished.
    if output.blind_spots.strip():
        lines += [f"## {blind}", "", output.blind_spots]
    return "\n".join(lines).strip()


__all__ = ["build_input", "stories_needing_synthesis", "synthesise_story"]
