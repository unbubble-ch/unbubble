"""``python -m unbubble_pipeline.review`` -- approve syntheses for publication.

Launch runs in "a human approves everything" mode (CLAUDE.md 7.4). Phase 6
wraps this in a UI; the action itself belongs here, because publishing is a
state change on the data and not a property of the interface.

    review                     list stories awaiting approval
    review show <slug> [--all] the newest draft per language (--all: every version)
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

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.models import Story, Synthesis, SynthesisReview


def _newest_drafts(story: Story) -> dict[str, Synthesis]:
    """The newest draft per language -- the exact set `approve` publishes.

    Shared with `show` on purpose. When the two disagreed, the reviewer read
    v11 and v12 of the same text and approved whichever the other function
    happened to pick.
    """
    newest: dict[str, Synthesis] = {}
    for synthesis in story.syntheses:
        if synthesis.status != SynthesisStatus.DRAFT:
            continue
        key = synthesis.language.value
        if key not in newest or synthesis.version > newest[key].version:
            newest[key] = synthesis
    return newest


def _drafts_by_story() -> None:
    """The queue, counted the way `approve` will actually act on it.

    Two things used to make this list a poor use of the scarce resource
    (CLAUDE.md 9: human review time). It counted every draft version, so a story
    re-synthesised twelve times advertised twelve drafts when `approve` only
    ever takes the newest per language -- one story showed 12 where the real
    work was 3. And it listed retracted stories, which nobody should be asked to
    read: a retraction is a decision already taken.

    Published stories come first, because a candidate has not passed the
    newsroom gate and approving it would publish a story that never qualified.
    """
    with session_scope() as session:
        rows = session.execute(
            select(Story.slug, Story.status, Story.newsroom_count, Synthesis.language)
            .join(Synthesis, Synthesis.story_id == Story.id)
            .where(
                Synthesis.status == SynthesisStatus.DRAFT,
                Story.status != StoryStatus.RETRACTED,
            )
            .group_by(Story.slug, Story.status, Story.newsroom_count, Synthesis.language)
        ).all()
        if not rows:
            print("nothing awaiting review")
            return

        # One unit of work per (story, language): that is what approve publishes.
        per_story: dict[str, dict[str, Any]] = {}
        for slug, status, newsrooms, _language in rows:
            entry = per_story.setdefault(
                slug, {"status": status, "newsrooms": newsrooms, "languages": 0}
            )
            entry["languages"] += 1

        ordered = sorted(
            per_story.items(),
            key=lambda item: (
                item[1]["status"] != StoryStatus.PUBLISHED,
                -int(item[1]["newsrooms"]),
            ),
        )
        print(f"{'newsrooms':>9} {'langs':>6} {'status':10} slug")
        for slug, entry in ordered:
            print(
                f"{entry['newsrooms']:>9} {entry['languages']:>6} {entry['status'].value:10} {slug}"
            )
        ready = sum(1 for _s, e in ordered if e["status"] == StoryStatus.PUBLISHED)
        print(f"\n{ready} published stories awaiting review, {len(ordered) - ready} candidates")
        rejected = session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.REJECTED)
        )
        print(f"\n{rejected} syntheses were rejected by the mechanical guardrails")


def _show(slug: str, show_all: bool = False) -> None:
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return
        print(f"/{story.slug}  {story.article_count} Artikel, {story.newsroom_count} Redaktionen")
        print(f"languages: {story.language_coverage}  status: {story.status.value}\n")

        # Exactly what `approve` would publish: the newest draft per language.
        # Printing the whole history meant reading v12 and v11 of the same
        # German text back to back and working out which one approving would
        # actually take.
        newest = _newest_drafts(story)
        if not newest:
            print("no drafts awaiting review (pass --all to read every version)")
        superseded = sum(
            1
            for candidate in story.syntheses
            if candidate.status == SynthesisStatus.DRAFT
            and newest.get(candidate.language.value) is not candidate
        )
        if superseded and not show_all:
            print(f"({superseded} older draft versions hidden; --all to see them)\n")

        shown = (
            sorted(story.syntheses, key=lambda s: (s.language.value, -s.version))
            if show_all
            else sorted(newest.values(), key=lambda s: s.language.value)
        )
        for synthesis in shown:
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
        if story.status == StoryStatus.RETRACTED:
            # A retraction is a decision already taken; approving would quietly
            # republish it, and CLAUDE.md 6 forbids a re-run changing a
            # published story out from under its URL.
            print(f"/{slug} is retracted; approving would republish it. Refusing.")
            return
        # Only the newest draft per language: approving an older version would
        # publish text a later run already improved on.
        newest = _newest_drafts(story)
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
        _show(positional[1], show_all="all" in options)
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
