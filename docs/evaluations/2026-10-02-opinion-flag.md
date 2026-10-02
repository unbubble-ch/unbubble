# The opinion flag in the kind call — 2 October 2026

## What it settled

Decision 0023 plans to fold the «Meinung» mark into `classify_kind` as a flag
on perspectives, then retire `classify_opinion`. This was measured first, and
the answer is not yet. Three short prompt variants kept the kind accuracy.
None of them reached the opinion classifier's agreement with the labels it would
replace. On a fresh sample, the best variant agrees with Stage 1's full-text
label at Cohen's kappa 0.77, against 0.85 for `classify_opinion` on the same
articles. It would change about one in three of today's marks.

Nothing was removed. `classify_opinion`, `opinion.py`, `OpinionLabel`, its
prompt and Stage 1's `is_opinion` are unchanged, and `extract.md` is not
re-versioned.

**What "agrees well" meant.** Today's label has two producers:
- Stage 1 reads the full text, for story members.
- `classify_opinion` reads headline, teaser and opening, for everything else.

The flag reads what `classify_opinion` reads. So the fair bar is the
classifier it replaces, measured against the label neither of them wrote,
Stage 1's. Agreeing well meant a kappa within 0.05 of `classify_opinion`'s
and at least 0.80 on that subset, with the disagreements no more often the
flag's fault than the label's. The bar was set after the development and
holdout samples. The final sample was drawn and run only after the bar was
fixed, and it misses both numbers.

## Method

**Kind accuracy.** `python -m unbubble_pipeline.experiments.article_kind
regression` on the 260 labelled articles of
[the kind evaluation](2026-09-30-article-kind.md). The `main` set has 200
articles and is the one the kind prompt was revised against. The `holdout`
set has 60 articles labelled after that revision. The production prompt
(the baseline), v3, v5, v6 and v7 were run twice, the others once. Every write was
rolled back.

**Opinion agreement.** The production copy of 2026-10-02, on local
Postgres. Three stratified samples of syndication primaries that have a kind
and a stored `is_opinion`:
- every stored opinion piece in the window (or 250 of them);
- 250 perspectives stored as not opinion;
- 200 reports and discards stored as not opinion.

Each article was classified by the candidate kind call through
`article_kind.classify_one`. It was also labelled again by
`classify_opinion` as a second rater, so that the old classifier's own
agreement is the baseline. All writes were rolled back. Agreement is
population-weighted by stratum.

| sample | window | articles | used for |
|---|---|---:|---|
| development | last 10 days | 700 | reading disagreements; v3 and v5 |
| holdout | last 10 days, none of the development set | 693 | v5, v6 and the one-line variant side by side; agent adjudication of v6 |
| final | 10 to 17 days old | 671 | v7, run once, after the bar was set |

**Who labelled what.** The kind labels are the agent's, from the 2026-09-30
evaluation. Every `is_opinion` label is the pipeline's: Stage 1 where it ran
(`extraction IS NOT NULL`), `classify_opinion` otherwise. The adjudication
below is the agent's own reading of headline, teaser and address. It is one
reader, not a gold standard.

**The candidates.** Each changes `prompts/classify_kind.md` and adds
`is_opinion: bool` to `ArticleKindLabel`. `classify_one` keeps the flag
only when the kind is `perspective`. None carries a specimen answer.
- **v1 to v4** each had a full section on the flag, with rules, contrasting
  pairs and a tie-break. Every one cost the kind 3 to 8 articles on `main`:
  perspectives such as interviews and P.S. pieces slid to `report`.
- **one-line**: today's prompt, plus one clause in the output section.
- **v5**: a single paragraph before the output section.
- **v6**: v5 with reviews moved out of opinion, and a headline rule whose
  examples came from the development sample.
- **v7**: v5 plus a headline rule with generic examples. Its whole section
  reads:

  > Readers see `is_opinion` as the mark «Meinung». It is true only for a
  > perspective that argues a position in its own voice: commentary,
  > editorial, column, op-ed, a guest contribution, a review that rates a
  > work. It is false for every report and discard, and for a perspective
  > that explains, analyses, portrays or interviews without taking a side of
  > its own. A standing label ("Kommentar", "Meinung", "Editorial",
  > "Chronique", "Commento") or a section such as `/meinung/` is strong
  > evidence of opinion; a polemical tone alone is not, and neither is an
  > interviewee's view. Without an opening, the headline and teaser often
  > settle it: one that passes a verdict or makes a demand ("… hat versagt",
  > "Il faut …", "… sollte …") argues; one that asks or explains ("Wie …
  > funktioniert", "Pourquoi …") does not, unless the teaser takes a side.
  > The flag never changes the kind.

## Results

**Kind accuracy holds for the short variants.** Correct kinds of 260, two
runs each:

| prompt | main (200) | holdout (60) | total |
|---|---:|---:|---:|
| production (baseline) | 188, 187 | 52, 52 | 240, 239 |
| v3 (full section) | 184, 183 | 53, 52 | 237, 235 |
| one-line | 187 | 53 | 240 |
| v5 | 185, 185 | 53, 54 | 238, 239 |
| v6 | 182, 182 | 54, 52 | 236, 234 |
| v7 | 185, 185 | 54, 53 | 239, 238 |

The production prompt varies by 1 between runs. v5 and v7 lose 2 to 3 on
`main`, the set the old prompt was revised against, and gain 1 to 2 on the
holdout. The articles that move are the ones decision 0023 names as the
unreliable boundary. On the labelled CSV, the flag agrees with the stored
`is_opinion` on 248 of 260 for v5 and v7, and on 249 for the one-line
variant.

**Opinion agreement falls short.** Cohen's kappa, population-weighted:

| sample | rater | vs stored label, all | vs Stage 1 (full text) only |
|---|---|---:|---:|
| holdout | `classify_opinion` re-run | 0.92 | **0.87** |
| holdout | one-line | 0.78 | 0.81 |
| holdout | v5 | 0.76 | 0.81 |
| holdout | v6 | 0.79 | 0.80 |
| final | `classify_opinion` re-run | 0.85 | **0.85** |
| final | v7 | 0.70 | **0.77** |

The first column flatters `classify_opinion`, since it partly scores the
classifier against its own earlier answers. The second column does not.
There, the flag trails by 0.06 to 0.08 in every sample.

**What would change for readers.** Final sample, 4,772 primaries in the
window, 221 of them marked «Meinung» today:

| of today's 221 marks | |
|---|---:|
| kept | 154 (70 %) |
| dropped, because the kind is report or discard | 23 (10 %) |
| dropped, a perspective the flag does not call opinion | 44 (20 %) |
| new marks on today's unmarked perspectives, estimated | about 58 |
| marked in total, estimated | 212, against 221 |

The 10 % dropped by kind are the change decision 0023 wants: Weltwoche Daily
bundles, quizzes, polls and satire listicles. Two separate labels let these
carry the mark.

**Who is right when they disagree.** The agent read the 42 holdout
perspectives where v6 and the stored label disagree:
- **Reviews and ratings (12), a policy split, not an error.** All 12 carry
  the mark today. Stage 1 gave it to 8 of them. `classify_opinion` gave it
  to the other 4, but on re-running it gives it to only 3 of the 12. v6
  does not mark reviews. v5 and v7 do.
- **Stored label right: 14.** Paywalled columns and commentary known only
  by a judging headline, such as «Frankreichs Präsident wirkt machtlos» and
  «… belohnen die Falschen».
- **Flag right: 9.** Among them are two Corriere del Ticino pieces filed
  under `/opinioni/editoriali/` and stored as not opinion, an advice column,
  and a reportage.
- **Unclear: 7.**

On the development sample, v5 lost about 30 stored opinion pieces that the
agent read as genuine. They were mostly paywalled Weltwoche and NZZ columns.
v6 and v7 added the headline rule for those cases. On the final sample, v7
still drops 44 marked perspectives, and the gap to the classifier stayed.

**Cost.** `classify_opinion` cost $0.084 a day on production over the 7 days
to 2026-10-02: 6,698 calls at $0.000089, with 23 errors. That is what
retiring it would save. This measurement spent about $0.97 of DeepSeek calls.

**What `extract.md` would have cost.** Nothing was changed, but the figure
was asked for.
- Changing the file changes `extract_prompt`'s data version, so Dagster
  marks `extract_article` unsynced.
- Stage 1 picks articles by an input hash, not by prompt version
  (`stage1.needs_basic_extraction`). So nothing is re-extracted, and
  production already holds 10,703 extractions under three prompt versions
  side by side.
- A forced re-extraction would cost about $6.30 for all 10,703 at the
  measured $0.00059 per `extract` call, or about $3.20 for the 5,458 of the
  last 14 days. Framing calls are separate and would not be affected.
- Synthesis versions do not include `extract.md`, so no story would be
  rewritten.
- The cost is acceptable whenever the flag is ready. It is not a reason to
  wait.

## What it does not show

- The stored label is not ground truth. Stage 1 and `classify_opinion`
  agree with each other only at kappa 0.85 to 0.87. The adjudication is one
  agent reading 42 articles.
- The development and holdout samples cover the same 10 days, and the
  holdout's disagreements were read before v7 was written. Only the final
  sample is untouched, and it is older (2026-09-15 to 2026-09-22), from
  before `classify_kind` ran live.
- Only articles with a stored label were sampled, not what readers see. The
  mark is visible on story members and commentary, which are a minority of
  primaries.
- Run-to-run variation of the flag was not measured on production samples.
  On the labelled CSV, two runs of v7 differed in 4 of 260 flags.

## Recommendation

- **Keep `classify_opinion` for now.** Retiring it saves $0.08 a day, and on
  this evidence it would change about a third of the marks readers see,
  with the replacement measurably less in line with the full-text label.
- **Take the good half without a model change.** Show «Meinung» only when
  the kind is `perspective`. That removes the 10 % of marks on bundles,
  quizzes and polls, the contradiction decision 0023 set out to end. The
  rule belongs in one place, where `ArticleTeaser.is_opinion` is mapped.
- **Settle reviews first.** Whether a film or book review carries «Meinung»
  is an owner decision, and today's two producers answer it differently. It
  was 12 of the 42 disagreements read.
- **Measure again after that.** The next attempt would start from v7, with
  the review rule decided. It needs a fresh sample from a window with live
  `classify_kind` labels, and the same bar: within 0.05 of
  `classify_opinion` against Stage 1.

## Reproducing it

- The kind regression is the committed command above. To score a flag, it
  needs the same `ArticleKindLabel` change as the candidates.
- The opinion samples came from a scratch script that is not committed. It
  draws the strata with `setseed()` and `random()` on the local copy, then
  calls `article_kind.classify_one` and `opinion.classify_one` and rolls
  both back.
- The articles, the strata sizes, the stored labels, the re-run and every
  variant's answers are in
  [`2026-10-02-opinion-flag-samples.csv`](2026-10-02-opinion-flag-samples.csv),
  keyed by `article_id` on production.
- Re-running a variant needs `is_opinion` on `ArticleKindLabel`, the flag
  line in `classify_one`, and the prompt section quoted above.
