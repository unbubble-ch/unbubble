"""Pick the clustering thresholds from a curve, not from a hunch.

Every threshold in the pipeline was set incrementally against mpnet on title and
teaser, several by eye. Switching to bge-m3 on bodies invalidates all of them --
the measured best same-event cut alone moves 0.560 to 0.610 -- so this sweeps each
one against the 72 hand-labelled pairs in `threshold_labelled.json` and prints the
curve rather than a single number.

Read against *live* vectors from Qdrant, not re-encoded here, so what is tuned is
exactly what the pipeline will use. Run after `embed`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sqlalchemy import select

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.models import Article
from unbubble_core.vectors import VectorStore

HERE = Path(__file__).parent
PAIRS = json.loads((HERE / "threshold_labelled.json").read_text())
settings = get_settings()
store = VectorStore(settings)

with session_scope() as session:
    scores: list[tuple[float, bool]] = []
    missing = 0
    for pair in PAIRS:
        rows = []
        for side in ("a", "b"):
            art = session.scalar(select(Article).where(Article.title == pair[side]["title"]))
            vec = store.vector_of(art.id) if art else None
            rows.append(vec)
        if rows[0] is None or rows[1] is None:
            missing += 1
            continue
        a = np.array(rows[0], dtype=np.float32)
        b = np.array(rows[1], dtype=np.float32)
        a /= np.linalg.norm(a) + 1e-12
        b /= np.linalg.norm(b) + 1e-12
        scores.append((float(a @ b), bool(pair["same_event"])))

pos = np.array([s for s, same in scores if same])
neg = np.array([s for s, same in scores if not same])
print(f"pairs scored: {len(scores)} ({missing} not in the corpus)")
print(f"positives: n={len(pos)} mean={pos.mean():.3f} p5={np.percentile(pos, 5):.3f}")
print(f"negatives: n={len(neg)} mean={neg.mean():.3f} p99={np.percentile(neg, 99):.3f}")
print(f"usable band: {np.percentile(pos, 5) - np.percentile(neg, 99):+.3f}\n")

print(f"{'cut':>6} {'recall':>7} {'prec':>7} {'F1':>7}   what it costs")
print("-" * 64)
best = (0.0, 0.0)
for cut in np.arange(0.30, 0.86, 0.02):
    tp = int((pos >= cut).sum())
    fp = int((neg >= cut).sum())
    fn = int((pos < cut).sum())
    if tp == 0:
        continue
    prec, rec = tp / (tp + fp), tp / (tp + fn)
    f1 = 2 * prec * rec / (prec + rec)
    if f1 > best[1]:
        best = (float(cut), f1)
    print(
        f"{cut:6.2f} {rec:7.3f} {prec:7.3f} {f1:7.3f}   {fn:2d} true pairs lost, {fp:2d} false kept"
    )
print(f"\nbest F1 {best[1]:.3f} at {best[0]:.2f}")
print("\nRetrieval floor must sit below the edge cut, or a real pair is never")
print("offered to the reranker. Candidate recall at each floor:")
for floor in (0.30, 0.35, 0.40, 0.45, 0.50):
    print(f"  floor {floor:.2f}: retains {(pos >= floor).sum()}/{len(pos)} true pairs")
