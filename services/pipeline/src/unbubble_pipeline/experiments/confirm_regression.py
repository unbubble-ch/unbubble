"""Score the event and attachment prompts against the hand-labelled sets.

The labels in docs/evaluations/2026-09-30-discovery-merges-labels.csv (100
founding clusters) and ...-attachments.csv (112 tracking candidates) are the
regression suite for `prompts/confirm_event.md` and
`prompts/confirm_attachment.md`: a new prompt version is run here before it
replaces the old one, and the numbers are compared with the evaluation's.
docs/evaluations/2026-10-03-same-cycle-reactions.csv adds 39 candidates from
production in three equal groups (`reaction`, `later_step`, `different`),
reported per group, so that a prompt cannot win the reactions by calling
everything `same_event`.

    uv run python -m unbubble_pipeline.experiments.confirm_regression [--events] [--attachments]

Runs against the *local* database (`make sync-prod-db`), which must hold the
labelled articles. Nothing is kept: every verdict and ledger row is rolled
back, so the run asks the model afresh each time. It costs one call per
cluster and one per story, about 140 calls and $0.03 at the rates measured on
2026-09-30.
"""

from __future__ import annotations

import argparse
import csv
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.llm.client import CallResult, LlmClient
from unbubble_core.models import Article, AttachmentCheck, Story
from unbubble_core.paths import find_repo_data_root
from unbubble_pipeline.clustering import confirm

EVALUATIONS = find_repo_data_root() / "docs" / "evaluations"
EVENTS_CSV = EVALUATIONS / "2026-09-30-discovery-merges-labels.csv"
ATTACHMENTS_CSV = EVALUATIONS / "2026-09-30-discovery-merges-attachments.csv"
REACTIONS_CSV = EVALUATIONS / "2026-10-03-same-cycle-reactions.csv"


class CountingClient(LlmClient):
    """The ordinary client, adding up what the run spent."""

    calls = 0
    usd = 0.0

    def structured(self, **kwargs: Any) -> Any:
        answer, result = super().structured(**kwargs)
        assert isinstance(result, CallResult)
        CountingClient.calls += 1
        CountingClient.usd += result.cost_usd or 0.0
        return answer, result


def _articles(session: Any, ids: list[uuid.UUID]) -> list[Article]:
    found = {
        a.id: a
        for a in session.scalars(
            select(Article).options(selectinload(Article.outlet)).where(Article.id.in_(ids))
        )
    }
    return [found[i] for i in ids if i in found]


def run_events(session: Any, client: LlmClient, path: Path) -> Counter[str]:
    settings = get_settings()
    tally: Counter[str] = Counter()
    for row in csv.DictReader(path.open()):
        ids = [uuid.UUID(x) for x in row["member_ids"].split()]
        occurrence = dict(zip(ids, row["member_occurrence"].split(), strict=True))
        articles = _articles(session, ids)
        if len(articles) != len(ids):
            tally["skipped_missing_articles"] += 1
            continue
        partition = confirm.check_cluster(session, client, settings, articles)
        if partition is None:
            tally["no_answer"] += 1
            continue
        pure = all(len({occurrence[a] for a in g}) == 1 for g in partition.groups)
        whole = len(partition.groups) == 1 and not partition.unrelated
        label = row["label"]
        if label == "one":
            tally["one_kept_whole" if whole else "one_split"] += 1
        else:
            tally[f"{label}_separated" if pure and not whole else f"{label}_not_separated"] += 1
    return tally


def run_attachments(
    session: Any, client: LlmClient, path: Path, *, show: bool = False
) -> Counter[str]:
    settings = get_settings()
    rows = list(csv.DictReader(path.open()))
    tally: Counter[str] = Counter()
    for case in dict.fromkeys(r["case"] for r in rows):
        mine = [r for r in rows if r["case"] == case]
        story_id = session.scalar(select(Story.id).where(Story.slug == mine[0]["story"]))
        if story_id is None:
            tally["skipped_missing_story"] += len(mine)
            continue
        anchors = _articles(session, [uuid.UUID(x) for x in mine[0]["anchor_ids"].split()])
        candidates = _articles(session, [uuid.UUID(r["candidate_id"]) for r in mine])
        # A copy synced since check B went live holds production's verdicts,
        # and a stored verdict answers instead of the model. Removed inside
        # the run's transaction, which is rolled back.
        session.execute(
            delete(AttachmentCheck).where(
                AttachmentCheck.story_id == story_id,
                AttachmentCheck.article_id.in_([c.id for c in candidates]),
            )
        )
        relations = confirm.check_attachments(
            session,
            client,
            settings,
            story_id=story_id,
            anchors=anchors,
            candidates=candidates,
        )
        if relations is None:
            tally["no_answer"] += len(mine)
            continue
        for r in mine:
            got = relations.get(uuid.UUID(r["candidate_id"]))
            tally["same_relation" if got == r["relation"] else "other_relation"] += 1
            member_label, member_got = r["relation"] == confirm.MEMBER, got == confirm.MEMBER
            tally["member_agrees" if member_label == member_got else "member_disagrees"] += 1
            if r.get("group"):
                tally[f"{r['group']}_{'right' if got == r['relation'] else 'wrong'}"] += 1
                if member_label != member_got:
                    tally[f"{r['group']}_member_wrong"] += 1
            if show and got != r["relation"]:
                print(f"  {r['relation']:>15} -> {got}: [{case}] {r['candidate_title']}")
    return tally


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", action="store_true")
    parser.add_argument("--attachments", action="store_true")
    parser.add_argument("--show", action="store_true", help="list every candidate judged otherwise")
    args = parser.parse_args()
    both = not (args.events or args.attachments)
    client = CountingClient(get_settings())
    with session_scope() as session:
        try:
            if args.events or both:
                print("events:", dict(run_events(session, client, EVENTS_CSV)))
            if args.attachments or both:
                for path in (ATTACHMENTS_CSV, REACTIONS_CSV):
                    tally = run_attachments(session, client, path, show=args.show)
                    print(f"attachments {path.stem}:", dict(sorted(tally.items())))
        finally:
            session.rollback()
    print(f"calls {CountingClient.calls}, USD {CountingClient.usd:.4f}")


if __name__ == "__main__":
    main()
