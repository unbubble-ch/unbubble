"""Compare embedding models on Swiss cross-language news retrieval.

See README.md. Results belong in docs/decisions/0002-embedding-model.md.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).parent

#: E5 models are trained with these prefixes and degrade noticeably without
#: them. BGE-M3 wants no prefix at all. Getting this wrong would make the
#: comparison a test of prompt formatting rather than of the models.
MODELS: dict[str, dict[str, str]] = {
    "BAAI/bge-m3": {"prefix": ""},
    "intfloat/multilingual-e5-large": {"prefix": "query: "},
    "intfloat/multilingual-e5-base": {"prefix": "query: "},
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2": {"prefix": ""},
}


@dataclass(frozen=True)
class Doc:
    text: str
    lang: str
    group: str | None  # None marks a distractor


def load_docs() -> tuple[list[Doc], int]:
    """Labelled documents first, then the full corpus as retrieval distractors.

    Without the corpus every model scored recall@1 = 1.00 against 45
    documents, which measures nothing. Retrieval has to run against a
    realistic haystack -- every article the pipeline has ingested -- or the
    metric is saturated and the decision rests on nothing.
    """
    data = json.loads((HERE / "benchmark.json").read_text(encoding="utf-8"))
    docs: list[Doc] = []
    seen: set[str] = set()
    for group, items in data["groups"].items():
        for item in items:
            docs.append(Doc(_render(item), item["lang"], group))
            seen.add(item["title"])
    for item in data["distractors"]:
        docs.append(Doc(_render(item), item["lang"], None))
        seen.add(item["title"])
    labelled = len(docs)

    pool_path = HERE / "pool.json"
    if pool_path.exists():
        for item in json.loads(pool_path.read_text(encoding="utf-8")):
            if item["title"] in seen:
                continue
            docs.append(Doc(_render(item), item["lang"], None))
    return docs, labelled


def _render(item: dict[str, str]) -> str:
    """What the pipeline will actually embed: headline plus teaser."""
    teaser = item.get("teaser") or ""
    return f"{item['title']}. {teaser}".strip()


def evaluate(name: str, docs: list[Doc], labelled: int) -> dict[str, float]:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    started = time.monotonic()
    model = SentenceTransformer(name, device=device, trust_remote_code=True)
    prefix = MODELS[name]["prefix"]
    vectors = model.encode(
        [prefix + doc.text for doc in docs],
        normalize_embeddings=True,
        batch_size=8,
        show_progress_bar=False,
    )
    elapsed = time.monotonic() - started
    matrix = np.asarray(vectors)
    similarity = matrix @ matrix.T
    max_tokens = int(getattr(model, "max_seq_length", 0) or 0)

    positives: list[float] = []
    negatives: list[float] = []
    hits = {1: 0, 5: 0, 10: 0, 30: 0}
    queries = 0

    # Similarity statistics come from the labelled subset only; retrieval
    # ranks against everything.
    for i, doc in enumerate(docs[:labelled]):
        # Only cross-language comparisons count: same-language retrieval is
        # not the thing that is hard, and including it flatters every model.
        others = [j for j, other in enumerate(docs) if other.lang != doc.lang]
        for j in others:
            if j >= labelled:
                continue  # unlabelled corpus documents are distractors only
            score = float(similarity[i, j])
            same_event = doc.group is not None and docs[j].group == doc.group
            (positives if same_event else negatives).append(score)

        if doc.group is None:
            continue
        truth = {j for j in others if docs[j].group == doc.group}
        if not truth:
            continue  # no cross-language counterpart to find
        queries += 1
        ranked = sorted(others, key=lambda j: -similarity[i, j])
        for k in hits:
            if truth & set(ranked[:k]):
                hits[k] += 1

    pos = np.array(positives)
    neg = np.array(negatives)
    best_f1, best_threshold = 0.0, 0.0
    for threshold in np.arange(0.30, 0.98, 0.005):
        tp = int((pos >= threshold).sum())
        fp = int((neg >= threshold).sum())
        fn = int((pos < threshold).sum())
        if tp == 0:
            continue
        f1 = 2 * tp / (2 * tp + fp + fn)
        if f1 > best_f1:
            best_f1, best_threshold = f1, float(threshold)

    return {
        "recall@1": hits[1] / queries,
        "recall@5": hits[5] / queries,
        # k=30 is what the pipeline actually retrieves from Qdrant, so this is
        # the recall number that matches the architecture.
        "recall@10": hits[10] / queries,
        "recall@30": hits[30] / queries,
        "pos_mean": float(pos.mean()),
        "neg_mean": float(neg.mean()),
        "separation": float(pos.mean() - neg.mean()),
        "neg_p99": float(np.percentile(neg, 99)),
        "pos_p05": float(np.percentile(pos, 5)),
        "best_f1": best_f1,
        "threshold": best_threshold,
        "dim": int(matrix.shape[1]),
        "max_tokens": max_tokens,
        "corpus": len(docs),
        "seconds": elapsed,
        "queries": queries,
    }


def main() -> int:
    docs, labelled = load_docs()
    events = len({d.group for d in docs} - {None})
    print(
        f"{labelled} labelled documents, {events} events, {len(docs)} total in the retrieval corpus"
    )
    print(f"device: {'cuda' if torch.cuda.is_available() else 'cpu'}\n")

    results: dict[str, dict[str, float]] = {}
    for name in MODELS:
        print(f"--- {name}")
        try:
            results[name] = evaluate(name, docs, labelled)
        except Exception as exc:  # noqa: BLE001  # a model that fails to load must not abort the benchmark; the failure is printed
            print(f"    FAILED: {type(exc).__name__}: {exc}\n")
            continue
        r = results[name]
        print(
            f"    r@1 {r['recall@1']:.2f} r@5 {r['recall@5']:.2f} "
            f"r@30 {r['recall@30']:.2f}  "
            f"sep {r['separation']:.3f}  F1 {r['best_f1']:.2f} @ {r['threshold']:.3f}  "
            f"dim {r['dim']}  max_tok {r['max_tokens']}  {r['seconds']:.0f}s\n"
        )

    if results:
        print("\n=== ranked by separation (the room a threshold has to live in) ===")
        header = (
            f"{'model':58} {'r@1':>5} {'r@5':>5} {'r@30':>5} {'sep':>6} "
            f"{'band':>6} {'F1':>5} {'thr':>5} {'dim':>5} {'tok':>5}"
        )
        print(header)
        for name, r in sorted(results.items(), key=lambda kv: -kv[1]["separation"]):
            print(
                f"{name:58} {r['recall@1']:>5.2f} {r['recall@5']:>5.2f} "
                f"{r['recall@30']:>5.2f} {r['separation']:>6.3f} "
                f"{r['pos_p05'] - r['neg_p99']:>+6.3f} "
                f"{r['best_f1']:>5.2f} {r['threshold']:>5.3f} "
                f"{r['dim']:>5} {r['max_tokens']:>5}"
            )
        (HERE / "results.json").write_text(json.dumps(results, indent=1))
        print(f"\nwrote {HERE / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
