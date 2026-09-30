"""Score the article-kind prompt against its labels, and backfill a local copy.

The labels in docs/evaluations/2026-09-30-article-kind-labels.csv (200
articles, stratified by outlet) are the regression suite for
`prompts/classify_kind.md`: a new prompt version is run here before it
replaces the old one, and the numbers are compared with the evaluation's.

    uv run python -m unbubble_pipeline.experiments.article_kind regression [--out FILE]
    uv run python -m unbubble_pipeline.experiments.article_kind backfill --days 14 --budget 3

`regression` runs against the local database, which must hold the labelled
articles (`make sync-prod-db`), and keeps nothing: every kind and ledger row
is rolled back. It costs 200 calls, about USD 0.03.

`backfill` writes kinds into the local database, for measuring what placing
articles by kind would change. It refuses any database that is not on this
machine, because a production backfill is the pipeline's job, not a script's.
"""

from __future__ import annotations

import argparse
import csv
import threading
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.db import get_session_factory
from unbubble_core.enums import ArticleKind
from unbubble_core.llm.client import CallResult, LlmClient
from unbubble_core.models import Article
from unbubble_core.paths import find_repo_data_root
from unbubble_pipeline import article_kind

LABELS_CSV = find_repo_data_root() / "docs" / "evaluations" / "2026-09-30-article-kind-labels.csv"
KINDS = [kind.value for kind in ArticleKind]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class MeteredClient(LlmClient):
    """The ordinary client, adding up what the run spent, across threads."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.lock = threading.Lock()
        self.calls = 0
        self.usd = 0.0
        self.prompt_tokens = 0
        self.cached_tokens = 0
        self.completion_tokens = 0

    def structured(self, **kwargs: Any) -> Any:
        answer, result = super().structured(**kwargs)
        assert isinstance(result, CallResult)
        with self.lock:
            self.calls += 1
            self.usd += result.cost_usd or 0.0
            self.prompt_tokens += result.prompt_tokens or 0
            self.cached_tokens += result.cached_prompt_tokens or 0
            self.completion_tokens += result.completion_tokens or 0
        return answer, result

    def summary(self) -> str:
        n = max(self.calls, 1)
        return (
            f"calls {self.calls}, USD {self.usd:.4f} ({self.usd / n:.6f} per call), "
            f"tokens per call: {self.prompt_tokens / n:.0f} in "
            f"({self.cached_tokens / n:.0f} cached), {self.completion_tokens / n:.0f} out"
        )


def _classify(
    article_id: uuid.UUID, client: LlmClient, settings: Settings, *, keep: bool
) -> tuple[str | None, str | None]:
    """One article through the production code path, in its own session."""
    session = get_session_factory()()
    try:
        article = session.scalars(
            select(Article)
            .options(selectinload(Article.outlet), selectinload(Article.content))
            .where(Article.id == article_id)
        ).one()
        if not keep:
            # Scored afresh every run, whatever the local copy already holds.
            article.kind = None
        article_kind.classify_one(session, article, client, settings)
        kind, reason = (article.kind.value if article.kind else None), article.kind_reason
        if keep:
            session.commit()
        else:
            session.rollback()
        return kind, reason
    finally:
        session.close()


def confusion(pairs: Iterable[tuple[str, str | None]]) -> str:
    """Rows are the labels, columns the model; then precision and recall per class."""
    matrix: Counter[tuple[str, str]] = Counter((gold, got or "none") for gold, got in pairs)
    columns = [*KINDS, "none"]
    lines = ["label \\ model | " + " | ".join(columns)]
    for gold in KINDS:
        lines.append(f"{gold} | " + " | ".join(str(matrix[(gold, c)]) for c in columns))
    for kind in KINDS:
        tp = matrix[(kind, kind)]
        predicted = sum(matrix[(g, kind)] for g in KINDS)
        actual = sum(matrix[(kind, c)] for c in columns)
        precision = tp / predicted if predicted else float("nan")
        recall = tp / actual if actual else float("nan")
        lines.append(
            f"{kind}: precision {precision:.2f} ({tp}/{predicted}), "
            f"recall {recall:.2f} ({tp}/{actual})"
        )
    total = sum(matrix.values())
    right = sum(matrix[(k, k)] for k in KINDS)
    lines.append(f"accuracy {right / total:.3f} ({right}/{total})")
    return "\n".join(lines)


def regression(path: Path, out: Path | None) -> None:
    settings = get_settings()
    client = MeteredClient(settings)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    ids = [uuid.UUID(r["article_id"]) for r in rows]
    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        answers = list(pool.map(lambda i: _classify(i, client, settings, keep=False), ids))
    # `main` is the set the prompt was revised against, `holdout` one labelled
    # after the revision; only the second is an unbiased estimate.
    for part in dict.fromkeys(r["set"] for r in rows):
        print(f"== {part}")
        print(
            confusion(
                (r["label"], got)
                for r, (got, _reason) in zip(rows, answers, strict=True)
                if r["set"] == part
            )
        )
    opinion: Counter[tuple[str, str]] = Counter(
        (r["is_opinion"] or "unlabelled", got or "none")
        for r, (got, _reason) in zip(rows, answers, strict=True)
    )
    print("is_opinion x model kind:", dict(sorted(opinion.items())))
    by_outlet: dict[str, Counter[str]] = defaultdict(Counter)
    for r, (got, _reason) in zip(rows, answers, strict=True):
        by_outlet[r["outlet"]]["right" if got == r["label"] else "wrong"] += 1
    print("per outlet:", {o: dict(c) for o, c in sorted(by_outlet.items())})
    if out is not None:
        with out.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["article_id", "outlet", "label", "model", "model_reason"])
            for r, (got, reason) in zip(rows, answers, strict=True):
                writer.writerow([r["article_id"], r["outlet"], r["label"], got or "", reason or ""])
    print(client.summary())


def backfill(days: int, budget: float) -> None:
    settings = get_settings()
    host = make_url(str(settings.database_url)).host
    if host not in LOCAL_HOSTS:
        raise SystemExit(f"refusing to backfill a database on {host!r}: local copies only")
    client = MeteredClient(settings)
    session = get_session_factory()()
    try:
        ids = [
            a.id for a in article_kind.pending_articles(session, limit=100_000, window_days=days)
        ]
    finally:
        session.close()
    print(f"{len(ids)} articles without a kind")
    stop = threading.Event()
    tally: Counter[str] = Counter()

    def one(article_id: uuid.UUID) -> None:
        if stop.is_set():
            return
        if client.usd >= budget:
            stop.set()
            return
        kind, _reason = _classify(article_id, client, settings, keep=True)
        with client.lock:
            tally[kind or "failed"] += 1
            done = sum(tally.values())
        if done % 500 == 0:
            print(done, dict(tally), f"USD {client.usd:.3f}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        list(pool.map(one, ids))
    if stop.is_set():
        print(f"stopped at the budget of USD {budget:.2f}")
    print(dict(tally))
    print(client.summary())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    reg = sub.add_parser("regression")
    reg.add_argument("--labels", type=Path, default=LABELS_CSV)
    reg.add_argument("--out", type=Path)
    fill = sub.add_parser("backfill")
    fill.add_argument("--days", type=int, default=14)
    fill.add_argument("--budget", type=float, required=True)
    args = parser.parse_args()
    if args.command == "regression":
        regression(args.labels, args.out)
    else:
        backfill(args.days, args.budget)


if __name__ == "__main__":
    main()
