"""Writing one synthesis row, and rendering the document a human reads.

Syntheses are append-only: every attempt is a new version, so a prompt change
ships as a backfill and the old version keeps its reviews (docs/ARCHITECTURE.md 7.4).
Nothing here decides whether text is published -- it lands as a draft, or as
`rejected` when the guardrails vetoed it, and a person or the triage decides.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.enums import Language, SynthesisStatus
from unbubble_core.llm.schemas import StorySynthesis
from unbubble_core.models import Story, Synthesis
from unbubble_pipeline.synthesis.prompting import covering_outlets

HEADINGS = {
    Language.DE: ("Worum es geht", "Perspektiven", "Was fehlt"),
    Language.FR: ("De quoi il s'agit", "Perspectives", "Ce qui manque"),
    Language.IT: ("Di cosa si tratta", "Prospettive", "Cosa manca"),
}


def persist(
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
            output_md=as_markdown(output, covering_outlets(snapshot)),
            claims=[claim.model_dump(mode="json") for claim in output.claims],
            # Draft, not published: launch runs in "a human approves
            # everything" mode (docs/ARCHITECTURE.md 7.4). Nothing reaches a reader
            # because a machine liked it.
            status=SynthesisStatus.DRAFT if ok else SynthesisStatus.REJECTED,
            validation_report=report,
        )
    )


def as_markdown(output: StorySynthesis, names: Mapping[str, str] | None = None) -> str:
    """Render the structured output into the fixed section order (docs/ARCHITECTURE.md 7.2).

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
