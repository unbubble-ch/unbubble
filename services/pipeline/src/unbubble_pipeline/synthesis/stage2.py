"""Stage 2: one comparative synthesis per story, per language.

Three calls with identical input; only the output language differs. The input is
the Stage 1 extracts in their *original* languages -- Apertus reads DE/FR/IT
natively, and translating first would flatten exactly the nuance this product
exists to show (CLAUDE.md 7.1).

Syntheses are append-only. A prompt change ships as a backfill that writes
version n+1; version n keeps its reviews so the two can be compared on numbers.
"""

from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings
from unbubble_core.enums import ALL_LANGUAGES, Language, RatingDimension, SynthesisStatus
from unbubble_core.llm.client import LlmClient, LlmError
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.llm.schemas import StorySynthesis
from unbubble_core.llm.validation import validate_synthesis
from unbubble_core.models import Article, Story, StoryArticle, Synthesis
from unbubble_core.sources import group_sources
from unbubble_pipeline.synthesis.ledger import dead_letter, record

log = structlog.get_logger(__name__)

PROMPT = "synthesis_v1"
SYSTEM = (
    "Du vergleichst, wie verschiedene Redaktionen dasselbe Ereignis rahmen. "
    "Du urteilst nie darueber, wer recht hat. Du antwortest ausschliesslich "
    "mit JSON nach dem vorgegebenen Schema."
)
LANGUAGE_NAMES = {Language.DE: "Deutsch", Language.FR: "français", Language.IT: "italiano"}


def stories_needing_synthesis(session: Session, prompt_version: str, limit: int) -> list[Story]:
    """Stories with no synthesis at this prompt version yet.

    Keying on prompt version is what makes a prompt improvement a backfill: bump
    the prompt, and every story becomes eligible again without deleting
    anything.
    """
    already = (
        select(Synthesis.story_id)
        .where(Synthesis.prompt_version == prompt_version)
        .group_by(Synthesis.story_id)
        .having(func.count(func.distinct(Synthesis.language)) >= len(ALL_LANGUAGES))
    )
    # Only stories with at least two *extracted* outlets: without that the
    # batch is spent on stories that can only be skipped, which is how the
    # first run managed to synthesise nothing at all.
    ready = (
        select(StoryArticle.story_id)
        .join(Article, Article.id == StoryArticle.article_id)
        .where(Article.extraction.isnot(None))
        .group_by(StoryArticle.story_id)
        .having(func.count(func.distinct(Article.outlet_id)) >= 2)
    )
    return list(
        session.scalars(
            select(Story)
            .options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
            )
            .where(Story.id.notin_(already), Story.id.in_(ready))
            .order_by(Story.newsroom_count.desc(), Story.first_published_at.desc())
            .limit(limit)
        )
    )


def build_input(story: Story) -> tuple[dict[str, Any], dict[str, str]] | None:
    """The frozen input snapshot, plus per-outlet source text for validation.

    Extracts rather than article text, so retention can purge full text while
    syntheses stay reproducible (CLAUDE.md 6).
    """
    per_outlet: dict[str, list[dict[str, Any]]] = {}
    for membership in story.story_articles:
        article = membership.article
        if not article.extraction:
            continue
        # Syndicated copies add nothing to a comparison of newsrooms.
        if article.syndication_group_id and not article.is_syndication_primary:
            continue
        per_outlet.setdefault(article.outlet.slug, []).append(
            {
                "outlet_name": article.outlet.name,
                "newsroom": article.outlet.newsroom.name,
                "language": article.language.value,
                "title": article.title,
                "extraction": article.extraction,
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
    if len(per_outlet) < 2:
        return None  # nothing to compare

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
    blocks: list[str] = []
    for slug, entries in snapshot["outlets"].items():
        for entry in entries:
            extraction = entry["extraction"]
            rating = ""
            if entry["ratings"]:
                first = entry["ratings"][0]
                citation = first.get("citation") or {}
                rating = (
                    f"\nLinks-rechts: {first['value']} auf {first['scale']} "
                    f"({citation.get('study', 'n/a')}, {citation.get('year', 'n/a')})"
                )
            quote = extraction.get("notable_quote")
            quotable_line = (
                f"\nZitierfaehig (woertlich, nur dieser Satz): {quote}"
                if quote
                else "\nZitierfaehig: nichts - diese Redaktion darf nicht zitiert werden"
            )
            blocks.append(
                f"### {slug} — {entry['outlet_name']} "
                f"(Redaktion: {entry['newsroom']}, Sprache: {entry['language']}){rating}\n"
                f"Schlagzeile: {entry['title']}\n"
                f"Frame: {extraction.get('frame')}\n"
                f"Ton: {extraction.get('tone')}\n"
                f"Kernaussagen:\n"
                + "\n".join(f"- {claim}" for claim in extraction.get("key_claims") or [])
                + quotable_line
            )
    return "\n\n".join(blocks)


REGION_NAMES = {"de": "Deutschschweiz", "fr": "Romandie", "it": "italienischsprachige Schweiz"}


def coverage_breakdown(story: Story) -> tuple[str, set[str]]:
    """A per-region newsroom breakdown, and which regions genuinely have one.

    Spelled out explicitly rather than left for the model to infer from the
    per-outlet blocks below, because leaving it implicit is what produced a
    blind-spots section claiming "keine Berichterstattung aus der Romandie"
    while RTS Info's block sat a few hundred tokens above it. The returned set
    is also what the mechanical guardrail checks the output against
    (CLAUDE.md 7.3), so the prompt and the check agree by construction.
    """
    groups = group_sources([membership.article for membership in story.story_articles])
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


def synthesise_story(
    session: Session,
    story: Story,
    client: LlmClient,
    settings: Settings,
) -> dict[str, int]:
    """Produce and persist up to three syntheses. Never raises on model trouble."""
    built = build_input(story)
    if built is None:
        log.info("synthesis.skipped", story=story.slug, reason="fewer than two outlets")
        return {"skipped": 1}

    snapshot, sources = built
    template, prompt_version = load_prompt(PROMPT)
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
    counts = {"published": 0, "rejected": 0, "failed": 0}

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
        except Exception as exc:
            record(session, purpose="synthesize", model=model, subject_id=story.id, error=str(exc))
            log.warning("synthesis.provider_error", story=story.slug, error=str(exc)[:200])
            counts["failed"] += 1
            continue

        record(session, purpose="synthesize", model=model, subject_id=story.id, result=result)
        report = validate_synthesis(
            output,
            requested_language=language,
            sources=sources,
            foreign_outlet_names=foreign,
            covered_languages=covered_languages,
            quote_max_words=settings.quote_max_words,
        )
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
            input_snapshot=snapshot,
            headline=output.headline,
            sections={
                "shared_facts": output.shared_facts,
                "perspectives": [p.model_dump(mode="json") for p in output.perspectives],
                "blind_spots": output.blind_spots,
            },
            output_md=_as_markdown(output),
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


def _as_markdown(output: StorySynthesis) -> str:
    """Render the structured output into the fixed section order (CLAUDE.md 7.2)."""
    facts, perspectives, blind = HEADINGS[output.language]
    lines = [
        f"# {output.headline}",
        "",
        f"## {facts}",
        "",
        output.shared_facts,
        "",
        f"## {perspectives}",
        "",
    ]
    for paragraph in output.perspectives:
        lines.append(f"**{paragraph.outlet_slug}** — {paragraph.text}")
        if paragraph.quote:
            lines.append(f"> {paragraph.quote}")
        lines.append("")
    lines += [f"## {blind}", "", output.blind_spots]
    return "\n".join(lines).strip()


__all__ = ["build_input", "stories_needing_synthesis", "synthesise_story"]
