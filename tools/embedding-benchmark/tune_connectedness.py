"""Derive the connectedness floors from labels instead of from a hunch.

`singleton_connectedness_min` and `commentary_topic_min` were the two thresholds
with no ground truth behind them at all -- picked from a handful of titles I had
just looked at, which is not a measurement. This scores a hand-labelled set of
boilerplate against reported pieces using the *live* vectors, so the number that
comes out is the number the pipeline will use.

The question is a ranking one, not a threshold one: connectedness decides which
candidates are worth a row, so what matters is whether reported work outranks
institutional filler. The floor is then placed where it admits the most reported
pieces while excluding all the boilerplate.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sqlalchemy import select

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.models import Article, StoryArticle
from unbubble_core.vectors import VectorStore

HERE = Path(__file__).parent
LABELS = json.loads((HERE / "substance_labels.json").read_text())
settings = get_settings()
store = VectorStore(settings)

with session_scope() as session:
    member_ids = [r[0] for r in session.execute(select(StoryArticle.article_id).distinct())]
    vectors = [v for i in member_ids if (v := store.vector_of(i)) is not None]
    if not vectors:
        raise SystemExit("no story member vectors; run cluster_stories and story_gate first")
    matrix = np.array(vectors, dtype=np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-12

    scored: dict[str, list[tuple[float, str]]] = {"boilerplate": [], "reported": []}
    for label in scored:
        for title in LABELS[label]:
            art = session.scalar(select(Article).where(Article.title == title))
            vec = store.vector_of(art.id) if art else None
            if vec is None:
                continue
            probe = np.array(vec, dtype=np.float32)
            probe /= np.linalg.norm(probe) + 1e-12
            scored[label].append((float((matrix @ probe).max()), title))

boiler = np.array([s for s, _t in scored["boilerplate"]])
report = np.array([s for s, _t in scored["reported"]])
print(f"labelled and scored: {len(boiler)} boilerplate, {len(report)} reported")
print(f"boilerplate: max {boiler.max():.3f}  mean {boiler.mean():.3f}")
print(f"reported:    min {report.min():.3f}  mean {report.mean():.3f}")
right = sum(1 for r in report for b in boiler if r > b)
print(f"reported above boilerplate in {right}/{len(report) * len(boiler)} comparisons\n")

print(f"{'floor':>6} {'reported kept':>14} {'boilerplate kept':>18}")
print("-" * 42)
for floor in np.arange(0.40, 0.86, 0.02):
    print(
        f"{floor:6.2f} {int((report >= floor).sum()):>10}/{len(report):<3} "
        f"{int((boiler >= floor).sum()):>14}/{len(boiler):<3}"
    )

print("\nevery labelled item, scored:")
for label in ("reported", "boilerplate"):
    for score, title in sorted(scored[label], reverse=True):
        print(f"  {score:.3f}  {label:12s} {title[:52]}")

clean = [f for f in np.arange(0.40, 0.96, 0.01) if (boiler >= f).sum() == 0]
if clean:
    print(
        f"\nlowest floor excluding all boilerplate: {min(clean):.2f} "
        f"-- keeps {int((report >= min(clean)).sum())}/{len(report)} reported"
    )
else:
    print("\nno floor excludes all boilerplate: the ranking is not separable")
