"""Dump labelled-document embeddings so the entity boost can be scored.

The boost lives in perspekt_pipeline and needs spaCy, which is not in this
tool's environment. So: embed here, score there.
"""

import json
from pathlib import Path

import numpy as np
import torch
from benchmark import MODELS, load_docs
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).parent


def main() -> int:
    docs, labelled = load_docs()
    labelled_docs = docs[:labelled]
    meta = [{"lang": d.lang, "group": d.group, "text": d.text} for d in labelled_docs]
    (HERE / "labelled.json").write_text(json.dumps(meta, ensure_ascii=False))

    device = "cuda" if torch.cuda.is_available() else "cpu"
    for name, cfg in MODELS.items():
        model = SentenceTransformer(name, device=device, trust_remote_code=True)
        vectors = model.encode(
            [cfg["prefix"] + d.text for d in labelled_docs],
            normalize_embeddings=True,
            batch_size=8,
            show_progress_bar=False,
        )
        out = HERE / f"emb_{name.replace('/', '_')}.npy"
        np.save(out, np.asarray(vectors))
        print(f"wrote {out.name}  {np.asarray(vectors).shape}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
