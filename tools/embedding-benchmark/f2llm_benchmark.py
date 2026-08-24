"""Is our task retrieval, or is it matching?

bge-m3 is untasked: one representation for every purpose. Our comparison is
article against article -- symmetric -- while retrieval models are trained on
short-query-against-long-document, which is not the same shape. F2LLM-v2 is
Apache-2.0, 1024-dimensional (so Qdrant needs no schema change) and takes a task
instruction, which makes the question testable instead of arguable.

Three runs, so model and instruction are separated rather than confounded:
bge-m3 as the production control, F2LLM untasked, and F2LLM told what the task
is. If the instruction buys nothing, the model change is not worth a retune.

Scored the way `docs/decisions/0002` decided it: **usable band**, the gap between
the weakest true pair and the strongest false one, because that is the room a
threshold has to live in. A large mean separation with overlapping tails is what
made the e5 models unusable.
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

#: The instruction F2LLM's card documents for this family of tasks. Applied to
#: *both* sides on purpose: the card says to prompt queries and not documents,
#: which is the asymmetric convention, and our task has no query side.
SIMILARITY = "Retrieve news articles that report the same event as the given article"

RUNS = [
    ("bge-m3            (control)", "BAAI/bge-m3", None),
    ("F2LLM-v2-0.6B     untasked ", "codefuse-ai/F2LLM-v2-0.6B", None),
    ("F2LLM-v2-0.6B     instructed", "codefuse-ai/F2LLM-v2-0.6B", SIMILARITY),
]


def text_for(title: str, instruction: str | None) -> str | None:
    row = CORPUS.get(title)
    if row is None:
        return None
    base = f"{row['title']}. {row['teaser']}".strip()
    body = (row.get("body") or "").strip()
    text = f"{base}\n\n{body}" if body else base
    if instruction:
        return f"Instruct: {instruction}\nQuery: {text}"
    return text


def band(pos: np.ndarray, neg: np.ndarray) -> tuple[float, float, float, float]:
    separation = float(pos.mean() - neg.mean())
    usable = float(np.percentile(pos, 5) - np.percentile(neg, 99))
    best_f1, best_t = 0.0, 0.0
    for t in np.arange(0.05, 0.99, 0.005):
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
print(f"{'run':30s} {'sep':>7} {'band':>8} {'F1':>6} {'thr':>6}  {'n':>4}")
print("-" * 68)

for label, model_name, instruction in RUNS:
    wanted: list[str] = []
    pairs: list[tuple[int, int, bool]] = []
    index: dict[str, int] = {}
    for pair in PAIRS:
        ta = text_for(pair["a"]["title"], instruction)
        tb = text_for(pair["b"]["title"], instruction)
        if ta is None or tb is None:
            continue
        for t in (ta, tb):
            if t not in index:
                index[t] = len(wanted)
                wanted.append(t)
        pairs.append((index[ta], index[tb], bool(pair["same_event"])))

    model = SentenceTransformer(model_name, device=device, trust_remote_code=True)
    model.max_seq_length = min(getattr(model, "max_seq_length", 1024) or 1024, 1024)
    vectors = model.encode(wanted, batch_size=4, normalize_embeddings=True, show_progress_bar=False)
    del model
    if device == "cuda":
        torch.cuda.empty_cache()

    scores = np.array([float(vectors[a] @ vectors[b]) for a, b, _ in pairs])
    labels = np.array([same for _a, _b, same in pairs])
    sep, usable, f1, thr = band(scores[labels], scores[~labels])
    print(f"{label:30s} {sep:7.3f} {usable:8.3f} {f1:6.3f} {thr:6.3f}  {len(pairs):4d}")
