"""The `review` subcommand: read the queue, read a story, decide.

Printing only. Every state change goes through `unbubble_pipeline.review`,
which the Telegram bot and the triage asset also call, so a decision taken at a
terminal and the same decision taken on a phone are the same decision.
"""

import argparse
import json

from sqlalchemy import func, select

from unbubble_core.db import session_scope
from unbubble_core.enums import SynthesisStatus
from unbubble_core.models import Story, Synthesis, SynthesisReview
from unbubble_pipeline.review import (
    approve_story,
    newest_drafts,
    reject_story,
    review_queue,
    unpublish_story,
)


def add_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("review", help="approve syntheses for publication")
    parser.add_argument(
        "--reviewer",
        default="cli",
        help="recorded on the synthesis_review row, so a decision has an author",
    )
    actions = parser.add_subparsers(dest="action")

    def with_reviewer(name: str, help_text: str) -> argparse.ArgumentParser:
        """A state-changing action, accepting --reviewer on either side of it.

        The hand-rolled parser this replaced read options positionally-blind,
        and the Makefile and the alpha runbook pass them after the verb. SUPPRESS
        keeps the parent's value when the action does not carry one, rather than
        overwriting it with a second default.
        """
        action: argparse.ArgumentParser = actions.add_parser(name, help=help_text)
        action.add_argument("slug")
        action.add_argument("--reviewer", default=argparse.SUPPRESS)
        return action

    actions.add_parser("list", help="stories awaiting approval (the default)")
    show = actions.add_parser("show", help="the newest draft per language")
    show.add_argument("slug")
    show.add_argument("--all", action="store_true", help="every version, not only the newest")
    approve = with_reviewer("approve", "publish the newest draft per language")
    # Optional, and no default. The old default of 4 is why all 137 early
    # reviews carried exactly 4 -- a constant that looked like evidence.
    # Absent means "approved, ungraded", which is the honest record of a
    # one-click decision.
    approve.add_argument("--faithfulness", type=int, choices=range(1, 6), default=None)
    reject = with_reviewer("reject", "hold the story for the next prompt version")
    reject.add_argument("--note", default="rejected via CLI")
    unpublish = with_reviewer("unpublish", "retract a published story")
    unpublish.add_argument("--note", required=True, help="why; recorded with the retraction")
    actions.add_parser("feedback", help="what alpha readers reported")
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    action = args.action or "list"
    if action == "list":
        return _print_queue()
    if action == "show":
        return _print_story(args.slug, show_all=args.all)
    if action == "feedback":
        return _print_feedback()
    if action == "approve":
        print(approve_story(args.slug, args.reviewer, args.faithfulness))
    elif action == "reject":
        print(reject_story(args.slug, args.reviewer, args.note))
    elif action == "unpublish":
        print(unpublish_story(args.slug, args.reviewer, args.note))
    return 0


def _print_queue() -> int:
    """Print the queue. The counting rules live in `review_queue`."""
    with session_scope() as session:
        entries = review_queue(session)
        if not entries:
            print("nothing awaiting review")
            return 0
        print(f"{'newsrooms':>9} {'langs':>6} {'status':10} {'triage':8} slug")
        for entry in entries:
            print(
                f"{entry.newsrooms:>9} {len(entry.languages):>6} "
                f"{entry.status.value:10} {entry.verdict or '-':8} {entry.slug}"
            )
            if entry.verdict == "raise" and entry.reason:
                print(f"{'':37} -> {entry.reason}")
        ready = sum(1 for entry in entries if entry.ready)
        print(f"\n{ready} published stories awaiting review, {len(entries) - ready} candidates")
        rejected = session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.REJECTED)
        )
        print(f"{rejected} syntheses were rejected by the mechanical guardrails")
    return 0


def _print_story(slug: str, show_all: bool = False) -> int:
    from sqlalchemy.orm import selectinload

    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return 0
        print(f"/{story.slug}  {story.article_count} Artikel, {story.newsroom_count} Redaktionen")
        print(f"languages: {story.language_coverage}  status: {story.status.value}\n")

        # Exactly what `approve` would publish: the newest draft per language.
        # Printing the whole history meant reading v12 and v11 of the same
        # German text back to back and working out which one approving would
        # actually take.
        newest = newest_drafts(story)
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
    return 0


def _print_feedback() -> int:
    """What alpha readers reported, newest first, one JSON object per line."""
    with session_scope() as session:
        rows = session.execute(
            select(Story.slug, Synthesis.language, Synthesis.version, SynthesisReview.notes)
            .join(Synthesis, Synthesis.story_id == Story.id)
            .join(SynthesisReview, SynthesisReview.synthesis_id == Synthesis.id)
            .where(SynthesisReview.reviewer == "alpha:feedback")
            .order_by(SynthesisReview.created_at.desc())
            .limit(50)
        )
        for slug, language, version, notes in rows:
            print(
                json.dumps(
                    {
                        "slug": slug,
                        "language": language.value,
                        "version": version,
                        "feedback": notes,
                    },
                    ensure_ascii=False,
                )
            )
    return 0
