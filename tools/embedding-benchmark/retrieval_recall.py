"""The failure we actually diagnosed: retrieval, not scoring.

The WOZ piece on the Neutralitätsinitiative is the same event as two published
stories -- the reranker says so at 0.747 in *both* directions -- and it was never
clustered, because `_candidate_pairs` never proposed the pair. The reranker never
saw it. That is a recall@k problem, and the pair-separation benchmark cannot see
it: a model can score a pair perfectly and still never retrieve it.

So: for each labelled same-event pair, embed the whole corpus, take each side's
k nearest neighbours, and ask whether its partner is in there. `cluster_neighbours`
is 30 in production, which is the k that matters.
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

SIMILARITY = "Retrieve news articles that report the same event as the given article"
RUNS = [
    ("bge-m3            (control)", "BAAI/bge-m3", None),
    ("F2LLM-v2-0.6B     instructed", "codefuse-ai/F2LLM-v2-0.6B", SIMILARITY),
]
KS = (10, 30, 50)


def text_for(row: dict, instruction: str | None) -> str:
    base = f"{row['title']}. {row['teaser']}".strip()
    body = (row.get("body") or "").strip()
    text = f"{base}\n\n{body}" if body else base
    return f"Instruct: {instruction}\nQuery: {text}" if instruction else text


titles = sorted(CORPUS)
truth: list[tuple[str, str]] = [
    (p["a"]["title"], p["b"]["title"])
    for p in PAIRS
    if p["same_event"] and p["a"]["title"] in CORPUS and p["b"]["title"] in CORPUS
]

device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"device: {device}   corpus: {len(titles)}   same-event pairs: {len(truth)}\n")
print(f"{'run':30s} " + "  ".join(f"R@{k:<3}" for k in KS))
print("-" * 60)

for label, name, instruction in RUNS:
    model = SentenceTransformer(name, device=device, trust_remote_code=True)
    model.max_seq_length = min(getattr(model, "max_seq_length", 1024) or 1024, 1024)
    vectors = model.encode(
        [text_for(CORPUS[t], instruction) for t in titles],
        batch_size=4,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    del model
    if device == "cuda":
        torch.cuda.empty_cache()

    index = {t: i for i, t in enumerate(titles)}
    sims = np.asarray(vectors) @ np.asarray(vectors).T
    np.fill_diagonal(sims, -1.0)
    order = np.argsort(-sims, axis=1)

    cells = []
    for k in KS:
        hits = 0
        for a, b in truth:
            top_a = set(order[index[a], :k])
            top_b = set(order[index[b], :k])
            # Either direction retrieving the other is enough: the candidate
            # graph is undirected, so one hit puts the pair in front of the
            # reranker.
            if index[b] in top_a or index[a] in top_b:
                hits += 1
        cells.append(f"{hits / len(truth):.3f}")
    print(f"{label:30s} " + "  ".join(f"{c:<5}" for c in cells))
