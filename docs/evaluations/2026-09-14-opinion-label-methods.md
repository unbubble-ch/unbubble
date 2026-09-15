# Opinion-label methods — 14 September 2026

## What it settled

Whether the label "this is an opinion piece" can come from a model unbubble
already runs for free — the embedding vectors or the cross-encoder — instead
of a language-model call per article. It cannot, at the precision a
reader-facing label needs. Decision 0012 takes the light model call.

## Method

Reference labels: the 3116 story members Stage 1 had classified on production
as of 2026-09-14 (177 opinion, 5.7 %), all with bge-m3 vectors in the copied
Qdrant collection. Members only, so the population leans towards event
reports; the poles are thin (WOZ 14, Republik 12 labelled).

- **URL section rule**: path contains `meinung`, `kommentar`, `opinion`,
  `editorial`, `debatte`, `kolumne`, `chronique`, `tribune`, `commento`,
  `opinione` and variants.
- **Title prefix rule**: headline starts with «Kommentar», «Meinung»,
  «Editorial», «Leitartikel», «Kolumne», «Chronique», «Commento» …
- **Linear probe**: logistic regression on the normalised vectors, balanced
  class weights, 5-fold stratified cross-validation.
- **Reranker zero-shot**: BAAI/bge-reranker-v2-m3 scoring each article
  (title and teaser) against an "opinion piece" and a "news report" prototype
  sentence in the article's language; the opinion score alone and the
  log-odds of the two.

## Results

| Method | AUC | Precision / recall | Notes |
| --- | --- | --- | --- |
| URL section rule | — | 0.70 / 0.21 | 53 hits, 37 right |
| Title prefix rule | — | 1.00 / 0.07 | 12 hits, all right |
| Linear probe, threshold 0.5 | 0.933 | 0.36 / 0.79 | 384 flagged |
| Linear probe, threshold 0.7 | 0.933 | 0.51 / 0.59 | 206 flagged |
| Linear probe, threshold 0.9 | 0.933 | 0.82 / 0.20 | 44 flagged |
| Reranker, opinion score | 0.734 | 0.16 / 0.57 at top 20 % | |
| Reranker, log-odds | 0.586 | 0.10 / 0.36 at top 20 % | |

As a prefilter the probe is good: below 0.1 it drops 50 % of articles and
3 of 177 opinion pieces; below 0.2, 67 % and 11. Per outlet at threshold 0.7
it finds 34 of 52 Weltwoche and 5 of 9 WOZ opinion pieces, with 19 and 1
false positives.

## What it does not show

The reference labels are themselves a model's judgement, and on members only;
a non-member population (the one the classifier will actually see) may differ.
One reranker prompt pair per language was tried, not many. The light model
call chosen instead is not measured here at all; its first evaluation is
against Stage 1 on the members both have seen.

## Reproducing it

Against a database and vectors copied with `make sync-prod-db ARGS="--with-vectors"`:
the labelled set is `select id, is_opinion from article where is_opinion is not null`;
the probe is scikit-learn `LogisticRegression(C=2, class_weight="balanced")`
on `fetch_vectors`; the reranker run posts to a TEI `/rerank` endpoint. The
scripts were run ad hoc from the session that produced decision 0012 and are
not kept.
