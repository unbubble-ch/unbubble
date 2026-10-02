# Reviews are not «Meinung» — 3 October 2026

## What it settled

The owner decided on 2026-10-02 that film, book, music, game, theatre and
restaurant reviews are a genre of their own and do not carry «Meinung».
`prompts/classify_opinion.md` now has a review rule, with contrasting pairs
and no specimen answer. `prompts/extract.md` (Stage 1) gets the same rule in
its `is_opinion` item. That second change is needed: Stage 1's label wins
where both exist, and Stage 1 wrote 27 of the 45 review marks found in the
samples.

With both changes, the marks on reviews nearly disappear: from 25 to 4 or 5 of
27 in Stage 1, and from 27 to 2 in the classifier. Agreement with Stage 1's
full-text label stays where it was. Opinion pieces that are not reviews keep
their mark at the rate the classifier already varies between runs. Stored
labels were not re-classified, and a one-off re-run is not worth doing (see
the last section).

## Method

**Corpus.** Headline, teaser and the first 1,500 characters of the text, read
from production on 2026-10-03 and used only locally. 2,228 syndication
primaries in four groups:
- 1,364 from the [opinion-flag evaluation](2026-10-02-opinion-flag.md) of
  2026-10-02, with its strata and population sizes (holdout and final);
- 260 from the [article-kind labels](2026-09-30-article-kind-labels.csv);
- 400 of 420 fresh "review candidates" from the 14 days to 2026-10-02, not in
  either CSV. A candidate's kind reason names a review or a rating, or its
  address has a culture or food section;
- all 245 other stored opinion pieces from the same 14 days.

**Raters.** `classify_opinion` with the `main` prompt ("old") and with this
branch's prompt ("new"). Each ran twice on every article, at temperature 0,
on the production model (`UNBUBBLE_MODEL_EXTRACTION`). Stage 1 was run on a
smaller set, old and new `extract.md` twice each, on 97 articles that Stage 1
had labelled:
- the 27 reviews it had marked;
- 20 reviews it had not marked;
- 50 random non-review opinion pieces.

54 of the 97 no longer have full text, because of retention. Both variants
then read the teaser, so the comparison is still like for like, but it is not
the input the stored label came from.

**What counts as a review.** An article counts as a review when any of the
four classifier runs gave it the genre `review`: 208 articles. The agent read
the 48 of them that were marked in at least one run or in the stored label.
All 48 are reviews or tests of a work, a venue or a product. Two of them use
the work to argue politics: the ZDF series «Inside CDU» in the Weltwoche,
and arguably the costs of the Cologne opera house. A review that every run
called commentary is not in the 208. Its mark is counted under the opinion
pieces below.

**Agreement.** The bar is the one from 2026-10-02: Cohen's kappa against
Stage 1's stored label, weighted by stratum population, on the articles
Stage 1 labelled.

## Results

**Agreement with Stage 1 holds.** Kappa, two runs each:

| sample | Stage 1 labels | old | new | old, reviews excluded | new, reviews excluded |
|---|---:|---:|---:|---:|---:|
| holdout | 298 | 0.874, 0.869 | 0.867, 0.874 | 0.892, 0.892 | 0.889, 0.897 |
| final | 318 | 0.854, 0.858 | 0.855, 0.842 | 0.878, 0.883 | 0.892, 0.879 |

The 2026-10-02 re-run scored 0.874 and 0.849 on the same articles. On the
260 labelled articles, the old prompt agrees with the stored label on 258
in both runs and the new one on 255. Two of the new disagreements are the
two reviews in that set. The others are a WOZ letters page and run-to-run
noise.

**Reviews lose the mark.**

| of the 208 reviews | stored | old | new |
|---|---:|---:|---:|
| marked by the classifier, either run | | 27 | 2 |
| marked by the classifier, both runs | | 20 | 2 |
| marked in the stored label | 45 (27 by Stage 1) | | |

25 reviews lose the classifier's mark in both runs. The two that keep it are
the «Inside CDU» piece and a watson take-down of an AI sitcom. Both argue in
their own voice, and the first is about a party, so the "uses a work as the
occasion" rule applies to it.

Stage 1 on its 27 marked reviews: the old prompt marks 25 in each run, the
new one 4 and 5. It still marks a Tom Cruise review, two book reviews, a
first-novels round-up, and once a TV-series review. It marks none of the 20
reviews it had not marked (the old prompt marked 1).

**Non-review opinion keeps its mark.**

| | articles |
|---|---:|
| marked by the old prompt in both runs, not a review | 630 |
| still marked by the new prompt in both runs | 615 |
| still marked in at least one run | 627 |
| non-review articles marked less often by new than old | 19 |
| non-review articles marked more often by new than old | 35 |

The changes go both ways, and the new prompt adds marks more often than it
removes them. 17 of the 19 losses and 25 of the 35 gains are articles the
stored label marks. The runs vary too: old 1 and old 2 disagree on 16
articles, new 1 and new 2 on 27.

In Stage 1, 46 and 45 of the 50 opinion pieces were marked under the old
prompt, 43 and 45 under the new one. 42 are marked in both new runs. The
losses are «Die Nati-Noten» (player ratings, which the rule arguably reaches),
an SRF analysis of the neutrality vote, and pieces where the old prompt was
itself split between runs. Old and new each differ between their own two runs
on 7 of 97.

**Spot-read of 20 non-review changes.** The agent read headline, teaser and
opening of 10 losses and 10 gains:

| | new is right | new is wrong | unclear | no effect (a discard, unmarked by kind anyway) |
|---|---:|---:|---:|---:|
| 10 losses | 2 (a portrait, a report on a protest) | 4 («la dignité ne se négocie pas», «Imposition individuelle à défendre», a Weltwoche column, an NZZ «Zugabe» column) | 2 | 2 |
| 10 gains | 4 (Keller-Sutter, F-35 fixed price, «ungeduldige Wähler», Midterms) | 1 (a Republik podcast trailer) | 4 | 1 |

Six right, five wrong, six unclear. That is churn at a boundary that was
already unstable, not a loss of opinion pieces.

**Cost.** $0.45 for the eight classifier runs (8,912 calls; the old prompt
cost $0.04 per 1,000 calls, the new one $0.04 to $0.07 depending on the cache)
and $0.16 for the 388 Stage 1 calls. $0.61 in all, of a $2 budget.

## Stored labels

Nothing is re-classified automatically. `classify_opinion` labels only rows
where `is_opinion IS NULL`. Stage 1 re-extracts on an input hash, not on the
prompt version, so changing `extract.md` marks the `extract_article` asset
unsynced in Dagster and re-runs nothing.

- **Stale marks.** In the 14 days to 2026-10-02, 14 of the 400 sampled review
  candidates and 1 of the other 245 opinion pieces are reviews with a stored
  mark. Scaled to the 420 candidates, that is about 16 articles, 9 of them
  Stage 1's. None of the 45 marked reviews in any sample is on a published
  story. Of the 54 marks on published stories on 2026-10-03, the agent reads
  none as a review.
- **A one-off re-run is not worth it today.**
  - Re-running the new `classify_opinion` on all 1,294 stored opinion
    primaries would cost about $0.10. But it would change only the
    classifier's own labels, since Stage 1's label wins.
  - Re-extracting the reviews Stage 1 marked is cheaper still, at about
    $0.0005 a call. But most of them have lost their full text to
    retention, and Stage 1 refuses to replace a full-text analysis with a
    teaser.
  - No reader sees a stale mark now. A new link to an old review is the only
    way one would appear. If that is ever seen, the fix is to set
    `is_opinion = false` on the few rows by hand.

## What it does not show

- "Review" means what the classifier called a review, confirmed by one
  agent's reading of the 48 that carried a mark. A review that every run
  called commentary is counted as opinion here.
- The fresh sample is enriched for reviews on purpose and is not weighted.
  Only the two 2026-10-02 samples are weighted by population.
- The Stage 1 comparison covers 97 articles, mostly without their full text.
  It shows the direction of the change, not Stage 1's rate on full texts.
- Neither the kind call nor `classify_kind.md` changed. A review stays a
  perspective, so it can still stand beside a story as commentary, just
  without «Meinung».

## Reproducing it

- Every article, its stored labels, and each run's answer and genre are in
  [`2026-10-03-reviews-not-opinion-samples.csv`](2026-10-03-reviews-not-opinion-samples.csv),
  keyed by `article_id` on production. So are the Stage 1 answers for the 97.
  The file holds no article text.
- The runs came from a scratch script that is not committed. It renders
  `classify_opinion.md` exactly as `opinion.classify_one` does, with
  `lead_text(..., chars=1500)`, the module's `SYSTEM` and
  `client.structured(..., temperature=0.0)`. It renders `extract.md` as
  `stage1.extract_one` does, at temperature 0.1. Nothing was written to any
  database.
- The old prompts are `main` at `503446b`.
