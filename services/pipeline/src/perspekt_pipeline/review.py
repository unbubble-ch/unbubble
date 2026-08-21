"""``python -m perspekt_pipeline.review`` -- approve syntheses for publication.

Launch runs in "a human approves everything" mode (CLAUDE.md 7.4). Phase 5
wraps this in a UI; the action itself belongs here, because publishing is a
state change on the data and not a property of the interface.

    review                     list stories awaiting approval
    review show <slug>         read every draft synthesis for one story
    review approve <slug> [--reviewer NAME] [--faithfulness 1-5]
    review reject <slug> --note "..."

Approving records a ``synthesis_review`` row, so the rolling faithfulness
average that later governs auto-publish is built from real judgements rather
than reconstructed afterwards.
"""

import sys
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from perspekt_core.db import session_scope
from perspekt_core.enums import StoryStatus, SynthesisStatus
from perspekt_core.models import Story, Synthesis, SynthesisReview


def _drafts_by_story() -> None:
    with session_scope() as session:
        rows = session.execute(
            select(Story.slug, Story.status, Story.newsroom_count, func.count(Synthesis.id))
            .join(Synthesis, Synthesis.story_id == Story.id)
            .where(Synthesis.status == SynthesisStatus.DRAFT)
            .group_by(Story.slug, Story.status, Story.newsroom_count)
            .order_by(Story.newsroom_count.desc())
        ).all()
        if not rows:
            print("nothing awaiting review")
            return
        print(f"{'newsrooms':>9} {'drafts':>7} {'status':10} slug")
        for slug, status, newsrooms, drafts in rows:
            print(f"{newsrooms:>9} {drafts:>7} {status.value:10} {slug}")
        rejected = session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.REJECTED)
        )
        print(f"\n{rejected} syntheses were rejected by the mechanical guardrails")


def _show(slug: str) -> None:
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return
        print(f"/{story.slug}  {story.article_count} Artikel, {story.newsroom_count} Redaktionen")
        print(f"languages: {story.language_coverage}  status: {story.status.value}\n")
        for synthesis in sorted(story.syntheses, key=lambda s: (s.language.value, -s.version)):
            print("=" * 72)
            print(
                f"[{synthesis.language.value}] v{synthesis.version} "
                f"{synthesis.status.value}  prompt={synthesis.prompt_version}"
            )
            if synthesis.validation_report and not synthesis.validation_report.get("ok"):
                print(f"  guardrails: {synthesis.validation_report.get('errors')}")
            print(synthesis.output_md)
            print()


def _approve(slug: str, reviewer: str, faithfulness: int) -> None:
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return
        # Only the newest draft per language: approving an older version would
        # publish text a later run already improved on.
        newest: dict[str, Synthesis] = {}
        for synthesis in story.syntheses:
            if synthesis.status != SynthesisStatus.DRAFT:
                continue
            key = synthesis.language.value
            if key not in newest or synthesis.version > newest[key].version:
                newest[key] = synthesis
        if not newest:
            print(f"/{slug}: no drafts to approve")
            return
        for synthesis in newest.values():
            synthesis.status = SynthesisStatus.PUBLISHED
            session.add(
                SynthesisReview(
                    synthesis_id=synthesis.id,
                    reviewer=reviewer,
                    faithfulness=faithfulness,
                    notes="approved via CLI",
                )
            )
        story.status = StoryStatus.PUBLISHED
        print(
            f"/{slug}: published {len(newest)} syntheses "
            f"({', '.join(sorted(newest))}) and the story"
        )


def _reject(slug: str, reviewer: str, note: str) -> None:
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return
        count = 0
        for synthesis in story.syntheses:
            if synthesis.status != SynthesisStatus.DRAFT:
                continue
            synthesis.status = SynthesisStatus.REJECTED
            session.add(
                SynthesisReview(
                    synthesis_id=synthesis.id, reviewer=reviewer, faithfulness=1, notes=note
                )
            )
            count += 1
        # The story is held, not retracted: the next prompt version gets a go.
        story.status = StoryStatus.HELD
        print(f"/{slug}: rejected {count} syntheses, story held")


def main() -> int:
    args: list[str] = sys.argv[1:]
    options: dict[str, Any] = {}
    positional: list[str] = []
    index = 0
    while index < len(args):
        if args[index].startswith("--"):
            options[args[index][2:]] = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        else:
            positional.append(args[index])
            index += 1

    command = positional[0] if positional else "list"
    reviewer = str(options.get("reviewer", "cli"))
    if command == "list":
        _drafts_by_story()
    elif command == "show" and len(positional) > 1:
        _show(positional[1])
    elif command == "approve" and len(positional) > 1:
        _approve(positional[1], reviewer, int(options.get("faithfulness", 4)))
    elif command == "reject" and len(positional) > 1:
        _reject(positional[1], reviewer, str(options.get("note", "rejected via CLI")))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
