"""Does a cross-encoder reranker separate same-event pairs better than embeddings?

Same labelled set as benchmark.py, same metrics, so the numbers are directly
comparable. The question is not retrieval -- every embedding model already
retrieves perfectly at k=30 -- but whether a model that sees both texts
*together* can tell "same event" from "both are short German news briefs".
"""

import json
import time
from pathlib import Path

import numpy as np
import torch
from benchmark import load_docs
from sentence_transformers import CrossEncoder

HERE = Path(__file__).parent

RERANKERS = [
    "BAAI/bge-reranker-v2-m3",
    "jinaai/jina-reranker-v2-base-multilingual",
    "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
]


def metrics(pos: np.ndarray, neg: np.ndarray) -> dict[str, float]:
    best_f1, best_threshold = 0.0, 0.0
    lo, hi = float(min(pos.min(), neg.min())), float(max(pos.max(), neg.max()))
    for threshold in np.linspace(lo, hi, 400):
        tp = int((pos >= threshold).sum())
        fp = int((neg >= threshold).sum())
        fn = int((pos < threshold).sum())
        if tp == 0:
            continue
        f1 = 2 * tp / (2 * tp + fp + fn)
        if f1 > best_f1:
            best_f1, best_threshold = f1, float(threshold)
    return {
        "pos_mean": float(pos.mean()),
        "neg_mean": float(neg.mean()),
        "pos_p05": float(np.percentile(pos, 5)),
        "neg_p99": float(np.percentile(neg, 99)),
        "best_f1": best_f1,
        "threshold": best_threshold,
    }


def main() -> int:
    docs, labelled = load_docs()
    docs = docs[:labelled]

    pairs: list[tuple[str, str]] = []
    labels: list[bool] = []
    for i, a in enumerate(docs):
        for b in docs[i + 1 :]:
            if a.lang == b.lang:
                continue  # cross-language only, as in the embedding benchmark
            pairs.append((a.text, b.text))
            labels.append(a.group is not None and a.group == b.group)

    truth = np.array(labels)
    print(f"{len(pairs)} cross-language pairs: {truth.sum()} positive, {(~truth).sum()} negative")
    print(f"device: {'cuda' if torch.cuda.is_available() else 'cpu'}\n")

    results: dict[str, dict[str, float]] = {}
    for name in RERANKERS:
        print(f"--- {name}")
        try:
            started = time.monotonic()
            model = CrossEncoder(name, trust_remote_code=True, max_length=512)
            scores = np.asarray(model.predict(pairs, batch_size=32, show_progress_bar=False))
            elapsed = time.monotonic() - started
        except Exception as exc:  # noqa: BLE001  # a model that fails to load must not abort the benchmark; the failure is printed
            print(f"    FAILED: {type(exc).__name__}: {exc}\n")
            continue

        r = metrics(scores[truth], scores[~truth])
        r["seconds"] = elapsed
        r["pairs_per_second"] = len(pairs) / max(elapsed, 1e-6)
        results[name] = r
        print(
            f"    pos {r['pos_mean']:+.3f}  neg {r['neg_mean']:+.3f}  "
            f"band {r['pos_p05'] - r['neg_p99']:+.3f}  F1 {r['best_f1']:.2f} "
            f"@ {r['threshold']:+.3f}  {r['pairs_per_second']:.0f} pairs/s\n"
        )

    if results:
        print(f"\n{'model':50} {'band':>8} {'F1':>6} {'thr':>8} {'pairs/s':>9}")
        for name, r in sorted(
            results.items(), key=lambda kv: -(kv[1]["pos_p05"] - kv[1]["neg_p99"])
        ):
            print(
                f"{name:50} {r['pos_p05'] - r['neg_p99']:>+8.3f} {r['best_f1']:>6.2f} "
                f"{r['threshold']:>+8.3f} {r['pairs_per_second']:>9.0f}"
            )
        (HERE / "rerank_results.json").write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
