"""Does body text fix the inversion `0002` warned about?

That record measured, on title + teaser, a junk cluster of short German briefs
scoring 0.817 against a genuine trilingual story at 0.757 -- "the embedding of a
headline plus a 200-character teaser simply does not carry enough to tell three
short news briefs from three articles about one event".

The same weakness corrupts the connectedness ranking that now selects
single-article stories: it puts "Aktuelles Angebot - Freikarten" at 0.850 and a
WOZ policy essay at 0.730, i.e. exactly the wrong way round.

Scored as a ranking problem rather than a threshold one, because that is how
connectedness is used: substance should outrank boilerplate. Reported as the
mean margin between the two groups, plus how many of the 12 pairwise comparisons
come out the right way.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).parent
CORPUS = {r["title"]: r for r in json.loads((HERE / "corpus_bodies.json").read_text())}

# Chosen before any scores were looked at, from titles that appeared in the
# selection experiments: boilerplate and listings on one side, reported pieces on
# the other. No outlet appears on only one side.
JUNK = [
    "Aktuelles Angebot - Freikarten",
    "WOZ-Hausmitteilungen",
    "Politour",
    "Fotokolumne: Heimspiel",
]
SUBSTANCE = [
    "Migrationsrecht: Der Normalfall im Einzelfall",
    "Bundesverwaltungsgericht: Ein Richter macht Politik",
    "Drogenpolitik: Seit Jahrzehnten die falschen Fragen",
]

# The haystack: everything with a body, standing in for established coverage.
HAYSTACK = [r for r in CORPUS.values() if r["body"]][:400]


def text_for(row: dict, with_body: bool) -> str:
    base = f"{row['title']}. {row['teaser']}".strip()
    body = row["body"].strip()
    return f"{base}\n\n{body}" if with_body and body else base


device = "cuda" if torch.cuda.is_available() else "cpu"
for label, name, with_body in (
    ("mpnet  title+teaser", "sentence-transformers/paraphrase-multilingual-mpnet-base-v2", False),
    ("bge-m3 +body       ", "BAAI/bge-m3", True),
):
    probes = [t for t in JUNK + SUBSTANCE if t in CORPUS]
    texts = [text_for(CORPUS[t], with_body) for t in probes]
    hay = [text_for(r, with_body) for r in HAYSTACK if r["title"] not in probes]

    model = SentenceTransformer(name, device=device)
    # 1024 tokens, not bge-m3's 8192 default: the corpus averages ~790 tokens, and
    # attention at 8192 exhausts a 7.6 GiB card already hosting the embedding and
    # reranker services. Capping keeps the comparison honest about the input the
    # production pipeline would actually give it.
    model.max_seq_length = min(model.max_seq_length, 1024)
    hv = model.encode(hay, batch_size=2, normalize_embeddings=True, show_progress_bar=False)
    pv = model.encode(texts, batch_size=2, normalize_embeddings=True, show_progress_bar=False)
    del model
    if device == "cuda":
        torch.cuda.empty_cache()

    scores = {t: float((np.asarray(hv) @ np.asarray(pv[i])).max()) for i, t in enumerate(probes)}
    junk = [scores[t] for t in JUNK if t in scores]
    good = [scores[t] for t in SUBSTANCE if t in scores]
    right = sum(1 for g in good for j in junk if g > j)
    total = len(good) * len(junk)
    print(f"\n{label}   substance above boilerplate in {right}/{total} comparisons")
    print(f"    mean margin: {np.mean(good) - np.mean(junk):+.3f}")
    for t in sorted(scores, key=lambda k: -scores[k]):
        tag = "junk     " if t in JUNK else "substance"
        print(f"      {scores[t]:.3f}  {tag}  {t[:48]}")
