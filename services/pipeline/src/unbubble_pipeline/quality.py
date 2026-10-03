"""``python -m unbubble_pipeline.quality`` -- the weekly quality report.

Phase 6's acceptance criterion is one prompt improvement shipped as a backfill
"with before/after acceptance rates from the report rather than an impression"
(docs/ARCHITECTURE.md 7.4 makes the same point: no vibes-based prompt changes). This is that
report.

Its most useful column is the guardrail breakdown, because guardrail failures
are not evenly distributed and the eye is a bad judge of which one dominates.
Run against the corpus on 2026-08-22 it showed quote failures accounting for 265
of 369 rejections -- 72 percent, in four related shapes -- which is not something
anybody would have guessed from reading a handful of rejected syntheses.

Error strings are normalised before counting: the quoted literals inside them
(outlet slugs, language codes) are what make every message unique, and counting
them raw produces a list of 200 one-offs instead of a ranked list of eight
causes.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Float, cast, func, select
from sqlalchemy.orm import Session

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.llm.validation import BUCKETS, shape_of
from unbubble_core.models import LlmCall, Story, Synthesis, SynthesisReview
from unbubble_pipeline.synthesis.policy import current_prompt_version


def _rule(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))


def _acceptance(session: Session, since: datetime) -> None:
    _rule("acceptance by prompt version (newest first)")
    rows = session.execute(
        select(
            Synthesis.prompt_version,
            func.count(),
            func.count().filter(Synthesis.status == SynthesisStatus.PUBLISHED),
            func.count().filter(Synthesis.status == SynthesisStatus.DRAFT),
            func.count().filter(Synthesis.status == SynthesisStatus.REJECTED),
            func.max(Synthesis.created_at),
        )
        .where(Synthesis.created_at >= since)
        .group_by(Synthesis.prompt_version)
        .order_by(func.max(Synthesis.created_at).desc())
    ).all()
    if not rows:
        print("  (no syntheses in the window)")
        return

    current = current_prompt_version()
    print(f"  {'prompt':18} {'n':>4} {'pub':>4} {'draft':>6} {'rej':>4} {'accept':>7}")
    for prompt, total, published, draft, rejected, _last in rows:
        accepted = total - rejected
        marker = "  <- current" if prompt == current else ""
        print(
            f"  {prompt[:18]:18} {total:>4} {published:>4} {draft:>6} {rejected:>4} "
            f"{accepted / total * 100:6.0f}%{marker}"
        )


def _guardrails(session: Session, since: datetime) -> None:
    _rule("guardrail failures, ranked (what to fix next)")
    counts: dict[tuple[str, str], int] = {}
    # Annotated because `Any` inside the JSON column's type makes mypy give up
    # on choosing a `select()` overload, and the result would be inferred empty.
    reports: Sequence[dict[str, Any] | None] = session.scalars(
        select(Synthesis.validation_report).where(
            Synthesis.created_at >= since, Synthesis.validation_report.isnot(None)
        )
    ).all()
    for report in reports:
        if not isinstance(report, dict):
            continue
        for bucket in BUCKETS:
            for message in report.get(bucket) or []:
                key = (bucket, shape_of(str(message)))
                counts[key] = counts.get(key, 0) + 1

    total = sum(counts.values())
    if not total:
        print("  (no guardrail failures in the window)")
        return
    print(f"  {total} failures across {len(reports)} syntheses\n")
    print(f"  {'count':>5} {'share':>6}  {'bucket':18} shape")
    for (bucket, shape), count in sorted(counts.items(), key=lambda kv: -kv[1])[:12]:
        print(f"  {count:>5} {count / total * 100:5.0f}%  {bucket:18} {shape[:70]}")

    # Quote handling has been the dominant failure since the guardrails were
    # tightened, and it is spread across four shapes that read as unrelated.
    quotes = sum(count for (_b, shape), count in counts.items() if "quote" in shape)
    if quotes:
        print(f"\n  quote-related: {quotes} of {total} ({quotes / total * 100:.0f}%)")


def _retries(session: Session, since: datetime) -> None:
    _rule("model calls")
    rows = session.execute(
        select(
            LlmCall.purpose,
            func.count(),
            func.count().filter(LlmCall.ok.is_(True)),
            func.sum(cast(LlmCall.cost_usd, Float)),
        )
        .where(LlmCall.created_at >= since)
        .group_by(LlmCall.purpose)
        .order_by(LlmCall.purpose)
    ).all()
    if not rows:
        print("  (no calls in the window)")
        return
    by_purpose = {purpose: (n, ok, float(cost or 0.0)) for purpose, n, ok, cost in rows}
    spend = sum(cost for _n, _ok, cost in by_purpose.values())
    for purpose, (n, ok, cost) in sorted(by_purpose.items()):
        print(f"  {purpose:20} {ok:>4}/{n:<4} ok   USD {cost:6.3f}")
    print(f"\n  spend: USD {spend:.2f}   (USD {spend * 30.4 / max(1, _days_in(since)):.0f}/month)")

    # A retry is a guardrail failure the model was given a second chance at, so
    # the ratio is a direct measure of how often prompt and guardrails disagree.
    first = by_purpose.get("synthesize", (0, 0, 0.0))[0]
    retried = by_purpose.get("synthesize_retry", (0, 0, 0.0))[0]
    if first:
        print(f"  retry rate: {retried}/{first} = {retried / first * 100:.0f}% of syntheses")


def _days_in(since: datetime) -> int:
    return max(1, (datetime.now(UTC) - since).days)


def _reviews(session: Session, since: datetime) -> None:
    _rule("human review")
    rows = session.execute(
        select(
            SynthesisReview.reviewer,
            func.count(),
            func.avg(cast(SynthesisReview.faithfulness, Float)),
            func.min(SynthesisReview.created_at),
        )
        .group_by(SynthesisReview.reviewer)
        .order_by(func.count().desc())
    ).all()
    if not rows:
        print("  (no reviews recorded)")
    for reviewer, count, mean, first in rows:
        # The rolling signal is the *approval rate*, not a score. A one-click
        # decision records no faithfulness, so a mean over the rows that have
        # one describes only the deliberate grading passes -- printed when it
        # exists and omitted when it does not, rather than shown as 0.00.
        graded = f"   graded mean {float(mean):.2f}" if mean is not None else ""
        print(f"  {reviewer:12} {count:>4} decisions   since {first:%Y-%m-%d}{graded}")
    recent = session.scalar(
        select(func.count()).select_from(SynthesisReview).where(SynthesisReview.created_at >= since)
    )
    print(f"  {recent or 0} in the window")

    # What auto-publish should actually be gated on: of the syntheses a human
    # decided, how many did they accept.
    approved = session.scalar(
        select(func.count())
        .select_from(SynthesisReview)
        .join(Synthesis, Synthesis.id == SynthesisReview.synthesis_id)
        .where(Synthesis.status == SynthesisStatus.PUBLISHED)
    )
    decided = session.scalar(select(func.count()).select_from(SynthesisReview)) or 0
    if decided:
        print(
            f"  approval rate: {approved or 0}/{decided} = {(approved or 0) / decided * 100:.0f}%"
        )


def _coverage(session: Session) -> None:
    _rule("what the site actually serves")
    current = current_prompt_version()
    published = (
        session.scalar(
            select(func.count())
            .select_from(Story)
            .where(
                Story.status == StoryStatus.PUBLISHED,
                Story.published_release_id.is_not(None),
            )
        )
        or 0
    )
    serving_current = (
        session.scalar(
            select(func.count()).select_from(
                select(Synthesis.story_id)
                .join(Story, Story.id == Synthesis.story_id)
                .where(
                    Synthesis.prompt_version == current,
                    Synthesis.status == SynthesisStatus.PUBLISHED,
                    Synthesis.release_id == Story.published_release_id,
                )
                .group_by(Synthesis.story_id)
                .having(func.count(func.distinct(Synthesis.language)) >= 3)
                .subquery()
            )
        )
        or 0
    )
    awaiting = (
        session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.DRAFT)
        )
        or 0
    )
    print(f"  published stories                     : {published}")
    print(f"  serving current prompt in 3 languages : {serving_current}")
    print(f"  syntheses awaiting review             : {awaiting}")


def report(days: int = 7) -> int:
    since = datetime.now(UTC) - timedelta(days=days)

    print(f"unbubble quality report -- last {days} days")
    with session_scope() as session:
        _acceptance(session, since)
        _guardrails(session, since)
        _retries(session, since)
        _reviews(session, since)
        _coverage(session)
    print()
    return 0


if __name__ == "__main__":
    # Kept because the Makefile, docker-compose and the deploy scripts invoke
    # this path; the parsing lives in one place (`unbubble_pipeline.cli`).
    import sys

    from unbubble_pipeline.cli import main as cli

    raise SystemExit(cli(["quality", *sys.argv[1:]]))
