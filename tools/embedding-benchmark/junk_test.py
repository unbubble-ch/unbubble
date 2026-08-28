"""Can a reranker tell a real story from a junk cluster?

The embedding benchmark scored cross-language pairs. The actual failure is
same-language: three unrelated short German briefs grouped because they share
generic phrasing. This scores within-cluster pairs from the real run, labelled
by reading the headlines, and asks whether the reranker separates them where
cosine similarity does not.

Rerankers are trained for query->passage relevance and are asymmetric, so each
pair is scored in both directions and averaged: "same event" is symmetric.
"""

import json
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import CrossEncoder

HERE = Path(__file__).parent


def report(name: str, real: np.ndarray, junk: np.ndarray) -> None:
    lo, hi = float(min(real.min(), junk.min())), float(max(real.max(), junk.max()))
    best_f1, best_t, best_acc = 0.0, lo, 0.0
    for t in np.linspace(lo, hi, 500):
        tp = int((real >= t).sum())
        fp = int((junk >= t).sum())
        fn = int((real < t).sum())
        tn = int((junk < t).sum())
        if tp:
            f1 = 2 * tp / (2 * tp + fp + fn)
            if f1 > best_f1:
                best_f1, best_t, best_acc = f1, float(t), (tp + tn) / (tp + tn + fp + fn)
    overlap = float(np.percentile(real, 5) - np.percentile(junk, 95))
    print(
        f"{name:34} real {real.mean():+7.3f}  junk {junk.mean():+7.3f}  "
        f"gap {real.mean() - junk.mean():+7.3f}  p05-p95 {overlap:+7.3f}  "
        f"F1 {best_f1:.2f}  acc {best_acc:.2f}  thr {best_t:+.3f}"
    )


def main() -> int:
    pairs = json.loads((HERE / "story_pairs.json").read_text())
    real_mask = np.array([p["real_story"] for p in pairs])
    cosine = np.array([p["cosine"] for p in pairs])

    print(f"{len(pairs)} within-cluster pairs ({real_mask.sum()} real, {(~real_mask).sum()} junk)")
    print(f"device: {'cuda' if torch.cuda.is_available() else 'cpu'}\n")
    report("cosine (current)", cosine[real_mask], cosine[~real_mask])

    texts = [(p["a"], p["b"]) for p in pairs]
    flipped = [(p["b"], p["a"]) for p in pairs]
    for name in ("BAAI/bge-reranker-v2-m3", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"):
        try:
            model = CrossEncoder(name, trust_remote_code=True, max_length=512)
            forward = np.asarray(model.predict(texts, batch_size=16, show_progress_bar=False))
            backward = np.asarray(model.predict(flipped, batch_size=16, show_progress_bar=False))
        except Exception as exc:  # noqa: BLE001  # a model that fails to load must not abort the benchmark; the failure is printed
            print(f"{name:34} FAILED: {type(exc).__name__}")
            continue
        symmetric = (forward + backward) / 2
        report(name.split("/")[-1], symmetric[real_mask], symmetric[~real_mask])
        report(f"{name.split('/')[-1]} (one-way)", forward[real_mask], forward[~real_mask])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
