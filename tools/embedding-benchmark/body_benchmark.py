"""The comparison `docs/decisions/0002` deferred: does body text change the answer?

That record chose mpnet on title + teaser and said so provisionally:

    The dismissal was correct for what is embedded today and wrong as a
    permanent judgement. If body text enters the embedding input, bge-m3's
    8192-token window stops being theoretical and becomes the deciding feature.

    Open, and the first thing Phase 2 tuning should settle: re-run this
    benchmark embedding title + teaser + extracted body, comparing mpnet
    (truncated at 128 tokens) against bge-m3 (untruncated). At the time of
    writing only ~100 of 1666 articles had full text.

3440 of 5005 now do, averaging about 790 tokens, so the experiment is possible.

Four combinations, so model and input are separated rather than confounded --
mpnet on bodies it must truncate is the control that says whether any gain comes
from the longer window or just from the different model.

Scored on the metric that decided it last time: **usable band**, the gap between
the weakest true pair and the strongest false one, which is the room a threshold
actually has to live in. Mean separation is reported too, but a large mean with
overlapping tails is what made the e5 models unusable.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).parent
PAIRS = json.loads((HERE / "threshold_labelled.json").read_text())
CORPUS = {r["title"]: r for r in json.loads((HERE / "corpus_bodies.json").read_text())}

COMBOS = [
    (
        "mpnet          title+teaser",
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
        False,
    ),
    (
        "mpnet          +body (trunc)",
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
        True,
    ),
    ("bge-m3         title+teaser", "BAAI/bge-m3", False),
    ("bge-m3         +body        ", "BAAI/bge-m3", True),
]


def text_for(title: str, with_body: bool) -> str | None:
    row = CORPUS.get(title)
    if row is None:
        return None
    base = f"{row['title']}. {row['teaser']}".strip()
    if not with_body:
        return base
    body = row["body"].strip()
    return f"{base}\n\n{body}" if body else base


def band(pos: np.ndarray, neg: np.ndarray) -> tuple[float, float, float, float]:
    """Mean separation, usable band, best F1 and the threshold that achieves it."""
    separation = float(pos.mean() - neg.mean())
    usable = float(np.percentile(pos, 5) - np.percentile(neg, 99))
    best_f1, best_t = 0.0, 0.0
    for t in np.arange(0.20, 0.96, 0.005):
        tp = int((pos >= t).sum())
        fp = int((neg >= t).sum())
        fn = int((pos < t).sum())
        if tp == 0:
            continue
        prec, rec = tp / (tp + fp), tp / (tp + fn)
        f1 = 2 * prec * rec / (prec + rec)
        if f1 > best_f1:
            best_f1, best_t = f1, float(t)
    return separation, usable, best_f1, best_t


device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"device: {device}   labelled pairs: {len(PAIRS)}\n")
print(f"{'combination':30s} {'sep':>7} {'band':>8} {'F1':>6} {'thr':>6}  {'n':>4}")
print("-" * 68)

for label, model_name, with_body in COMBOS:
    wanted: list[str] = []
    usable_pairs: list[tuple[int, int, bool]] = []
    index: dict[str, int] = {}
    for pair in PAIRS:
        ta = text_for(pair["a"]["title"], with_body)
        tb = text_for(pair["b"]["title"], with_body)
        if ta is None or tb is None:
            continue
        for t in (ta, tb):
            if t not in index:
                index[t] = len(wanted)
                wanted.append(t)
        usable_pairs.append((index[ta], index[tb], bool(pair["same_event"])))

    model = SentenceTransformer(model_name, device=device)
    vectors = model.encode(wanted, batch_size=8, normalize_embeddings=True, show_progress_bar=False)
    del model
    if device == "cuda":
        torch.cuda.empty_cache()

    scores = np.array([float(vectors[a] @ vectors[b]) for a, b, _ in usable_pairs])
    labels = np.array([same for _a, _b, same in usable_pairs])
    sep, usable, f1, thr = band(scores[labels], scores[~labels])
    print(f"{label:30s} {sep:7.3f} {usable:8.3f} {f1:6.3f} {thr:6.3f}  {len(usable_pairs):4d}")
