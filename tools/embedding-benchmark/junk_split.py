"""Does the reranker hold up on cross-language pairs, or only same-language?

Cross-language clustering is the product. A reranker that kills junk clusters
but also kills DE/FR pairs would be a bad trade.
"""

import json
from pathlib import Path

import numpy as np
from sentence_transformers import CrossEncoder

HERE = Path(__file__).parent
pairs = json.loads((HERE / "story_pairs.json").read_text())
model = CrossEncoder("BAAI/bge-reranker-v2-m3", max_length=512)
texts = [(p["a"], p["b"]) for p in pairs]
flipped = [(p["b"], p["a"]) for p in pairs]
scores = (
    np.asarray(model.predict(texts, batch_size=16, show_progress_bar=False))
    + np.asarray(model.predict(flipped, batch_size=16, show_progress_bar=False))
) / 2

real = np.array([p["real_story"] for p in pairs])
same = np.array([p["same_lang"] for p in pairs])
cos = np.array([p["cosine"] for p in pairs])

print(f"{'slice':28} {'n':>4} {'reranker':>10} {'cosine':>9}")
for label, mask in [
    ("real, cross-language", real & ~same),
    ("real, same-language", real & same),
    ("junk, cross-language", ~real & ~same),
    ("junk, same-language", ~real & same),
]:
    n = int(mask.sum())
    if not n:
        print(f"{label:28} {n:>4}         --        --")
        continue
    print(f"{label:28} {n:>4} {scores[mask].mean():>10.3f} {cos[mask].mean():>9.3f}")

print("\nweakest real cross-language pairs (a threshold would drop these first):")
idx = np.nonzero(real & ~same)[0]
for i in sorted(idx, key=lambda i: scores[i])[:4]:
    print(f"  {scores[i]:+.3f}  {pairs[i]['a'][:64]}")
    print(f"          {pairs[i]['b'][:64]}")

print("\nstrongest junk pairs (a threshold would keep these last):")
idx = np.nonzero(~real)[0]
for i in sorted(idx, key=lambda i: -scores[i])[:3]:
    print(f"  {scores[i]:+.3f}  {pairs[i]['a'][:64]}")
    print(f"          {pairs[i]['b'][:64]}")
