# Report, perspective or discard — 30 September 2026

## What it settled

One model call per article sorts Swiss news into the three kinds the owner
defined on 2026-09-30 well enough to collect on production: 90 % agreement
(54 of 60) on a holdout labelled after the prompt was fixed, 95 % (190 of
200) on the set the prompt was revised against. It costs about $0.00012 a
call, which comes to $0.13 a day at 884 articles. The classifier runs
beside the opinion label, and nothing reads the kind yet
([decision 0023](../decisions/0023-article-kind.md)).

Applied to a fortnight of production, the kind moves Republik and the WOZ
out of "report": Republik 2 report, 24 perspective, 19 discard of 45; the
WOZ 2, 23 and 11 of 36. Today both sit mostly in "linked nowhere".

The same fortnight shows the risk of stage 2. If only reports founded
stories, about a third of today's published event stories (202 of 600) would
not clear the gate at founding. After 48 hours of tracked reports, about a
quarter (142) still would not. Most of these stories count a perspective
piece towards their three newsrooms.

**The labels were made by the agent that ran the analysis, not by a
person.** They were read from the address, headline, teaser and, where the
analysis store holds one, the first 700 characters of the text. They are in
[`2026-09-30-article-kind-labels.csv`](2026-09-30-article-kind-labels.csv),
with a reason on every row and a `borderline` flag where the labeller
hesitated, for the owner to spot-check. The agreement figures below measure
two readers of the same material, so they are an upper bound until a person
has read a sample.

## Method

- **Corpus.** A production copy synced on 2026-09-30 at about 12:11 UTC
  (23,785 articles). The fortnight is every syndication primary with a
  headline published after 2026-09-16 12:12 UTC: 11,647 articles from 16
  outlets.
- **Main set, 200 articles.** Stratified at random by outlet (seed
  20260930). There are 8 per outlet, with more for the outlets the problem is
  about: Republik 25, WOZ 20, P.S. 15, Le Courrier 18, Weltwoche 20. A further
  14 were drawn from headlines matching ticker, live, briefing, newsletter,
  «Ausserdem», «Zudem», «en bref», «🛋» and similar.
  - Result: 91 report, 77 perspective, 32 discard.
  - The article was read before the classifier ever ran on it.
- **Holdout, 60 articles.** A second draw (seed 20261001) that excludes the
  main set: Republik 8, WOZ 8, P.S. 4 (all that were left), Le Courrier 6,
  Weltwoche 6, and 3 per other outlet.
  - It was labelled after the prompt was final and before the classifier ran
    on it.
  - Result: 30 report, 23 perspective, 7 discard.
- **Classifier.** DeepSeek V4 Flash (`deepseek-flash`, production's
  extraction model) at temperature 0, called exactly as the opinion
  classifier is called.
  - JSON object mode on DeepSeek, validated by Pydantic
    (`ArticleKindLabel`), one retry on a validation failure, every call in
    `llm_call`.
  - It reads the newsroom, the language, the URL path, the headline, the
    teaser and the first 1,500 characters of the stored text. A paywalled
    article has no stored text, so the model is told the opening is not
    available.
  - Prompt `prompts/classify_kind.md`: rules and contrasts, no specimen
    answer. A test asserts this.
- **Prompt history.** The first version scored 182 of 200 on the main set.
  Its errors were mostly analyses and commentary hooked to a fresh
  occurrence, which it called reports. Rules were added on judging a
  restated occurrence, on trends, on episodes of a series, and on reviews and
  previews. Then the holdout was drawn and labelled. Only the holdout number
  is an unbiased estimate.
- **Backfill.** The same code path over the local copy: 11,558 calls for the
  fortnight, then 2,086 more reaching back to about 19 days, so that founders
  of stories created early in the fortnight have a kind. Budget $3, spent
  $1.61. No call failed. Of the fortnight, 90 articles had no kind: those at
  the window's edge and those still waiting for their text.

## Results

### Accuracy, final prompt

Rows are the labels, columns the model.

| holdout (60) | report | perspective | discard |
|---|---:|---:|---:|
| report (30) | 28 | 2 | 0 |
| perspective (23) | 2 | 21 | 0 |
| discard (7) | 2 | 0 | 5 |

| | precision | recall |
|---|---:|---:|
| report | 0.88 (28/32) | 0.93 (28/30) |
| perspective | 0.91 (21/23) | 0.91 (21/23) |
| discard | 1.00 (5/5) | 0.71 (5/7) |

| main set (200, prompt revised against it) | report | perspective | discard |
|---|---:|---:|---:|
| report (91) | 89 | 1 | 1 |
| perspective (77) | 7 | 70 | 0 |
| discard (32) | 0 | 1 | 31 |

Main set: report precision 0.93 and recall 0.98, perspective 0.97 and
0.91, discard 0.97 and 0.97. First prompt on the same set: 0.910 accuracy,
with perspective recall at 0.82.

**Reproducibility.** A second run of the final prompt changed 5 of 260
answers: main set 188 of 200, holdout 53 of 60. Temperature 0 on this
provider is not deterministic.

### Where it errs

- **Report against perspective for pieces hooked to a fresh occurrence.**
  This is the unreliable boundary, and the errors lean one way: the model
  calls a perspective a report.
  - A WOZ assessment of the inclusion counter-proposal.
  - A Weltwoche analysis of the Greenland agreement.
  - A watson explainer occasioned by a pharma open letter.
  - A WOZ media column that retells a Tamedia staff meeting.
  - A Le Courrier interview whose headline is the interviewee's sentence.
  - Culture previews, and a P.S. background piece written around a panel.

  The prompt's own tie-break says "report" when the material cannot decide,
  because a misplaced report still meets check B of decision 0022, which
  names commentary as such. Several of these errors could be argued either
  way. Four of the seven main-set cases were flagged borderline, or the model
  read an occurrence in the opening that the labeller had not.
- **Discard at its edges.** Event notices (a balloon ride at a run, a
  festival programme), an empty live-ticker shell, and a press review on one
  subject. These go both ways.
- **Two decisions the model makes consistently and the owner may want
  otherwise:**
  - SRF's rolling single-subject pages («Krieg im Nahen Osten – …»,
    «Herbstsession 2026 – …») are discarded as multi-item tickers. They
    carry one subject but many occurrences.
  - Weltwoche Daily episodes («Inside CDU», «Amthors Strandkorb …»), which
    bundle several items, are discarded. Today 33 of them carry
    `is_opinion = true`.

### Agreement with `is_opinion`

On the backfilled fortnight (11,558 articles with both labels):

| `is_opinion` | report | perspective | discard |
|---|---:|---:|---:|
| true (612) | 15 | 564 | 33 |
| false (10,946) | 7,845 | 2,158 | 943 |

- **Perspective.** 2,158 articles that are not opinion become perspective,
  20 % of the non-opinion articles. That is the analysis, explainer,
  interview and portrait gap:
  - NZZ 392, Blick 355, SRF 250, Tages-Anzeiger 203, watson 155,
    Le Temps 146, watson Romandie 122, Corriere del Ticino 117, RTS 97,
    Le Courrier 79, Blick Romandie 78, Weltwoche 68, RSI 57;
  - Republik 16, WOZ 15, P.S. 8.
- **Opinion that is not perspective.** Of the 48 cases, 33 are discard:
  Weltwoche Daily bundles, a paid «Publireportage», an IWP advertisement
  headed «Meinung», WOZ letters pages, advice columns. The 15 reports include
  some clear commentary, such as the Tages-Anzeiger's «… wird damit zum
  Sesselkleber». These are this classifier's errors, not the opinion
  label's.
- **Labelled sets.** Of the 36 labelled articles with `is_opinion = true`,
  35 are perspective by label and 1 discard. Of the 224 with
  `is_opinion = false`, 65 are perspective by label, 29 %.

### Kind per outlet, the fortnight

| outlet | articles | report | perspective | discard |
|---|---:|---:|---:|---:|
| Blick | 2,382 | 1,730 | 388 (16 %) | 247 (10 %) |
| watson | 1,392 | 1,063 | 182 (13 %) | 133 (10 %) |
| Tages-Anzeiger | 1,251 | 887 | 253 (20 %) | 98 (8 %) |
| SRF | 1,195 | 674 | 264 (22 %) | 245 (21 %) |
| NZZ | 986 | 358 | 519 (53 %) | 100 (10 %) |
| Blick Romandie | 835 | 728 | 90 (11 %) | 15 (2 %) |
| Corriere del Ticino | 812 | 640 | 143 (18 %) | 23 (3 %) |
| watson Romandie | 729 | 551 | 148 (20 %) | 23 (3 %) |
| Le Temps | 475 | 252 | 216 (45 %) | 7 (1 %) |
| RTS | 454 | 341 | 102 (22 %) | 7 (2 %) |
| Weltwoche | 435 | 198 | 194 (45 %) | 42 (10 %) |
| RSI | 377 | 312 | 57 (15 %) | 3 (1 %) |
| Le Courrier | 225 | 115 | 107 (48 %) | 3 (1 %) |
| Republik | 45 | 2 | 24 (53 %) | 19 (42 %) |
| WOZ | 36 | 2 | 23 (64 %) | 11 (31 %) |
| P.S. | 19 | 7 | 12 (63 %) | 0 |
| **all** | **11,648** | **7,860** | **2,722 (23 %)** | **976 (8 %)** |

The NZZ's 53 % includes its paywalled majority, judged on headline and
teaser. SRF's 21 % discard is session and war tickers, sport round-ups,
children's quizzes, recipes and competitions; sampled 25 of them, all 25
read as such.

### Republik and WOZ, where they are placed today

| | kind | articles | linked nowhere today |
|---|---|---:|---:|
| Republik | report | 2 | 2 |
| | perspective | 24 | 20 |
| | discard | 19 | 18 |
| WOZ | report | 2 | 2 |
| | perspective | 23 | 12 |
| | discard | 11 | 9 |

Republik's discards are its daily newsletter entries («… Ausserdem: …»,
«Zudem: …», «🛋️ …») and briefings. The WOZ's are letters pages, «Politour»,
«Diese Woche», house notices and the photo column. The 20 and 12 unlinked
perspective pieces are what stage 2 is for.

### Cost

| | tokens in (cached) / out, mean | USD per call |
|---|---|---:|
| measured, backfill (off-peak) | 2,023 (1,416) / 38 | 0.000118 |
| same cache share at the peak tariff | | 0.00024 |
| uncached, peak | | 0.00065 |
| the opinion classifier, production, 14 days | 1,059 (574) / 14 | 0.00010 |

At 884 articles a day, with the peak tariff on 35 of 168 weekly hours, that
is about $0.13 a day ($3.80 a month), and at most $0.58 a day uncached. The
whole measurement cost $1.68 in 14,424 calls.

### Stage 2, estimated, not built

**(a) Founders.** Each published event story created in the fortnight was
replayed through `gate.decide` with only its `report` founders kept. There
are 600 such stories whose founders all have a kind; 76 more were left out
because a founder had none.

| | stories |
|---|---:|
| a founder that is not a report | 245 |
| no report founder at all (the `armeechef-suessli…` case) | 38 |
| survive on report founders | 43 |
| **fail the gate on report founders** | **202** (34 %) |
| … because of perspective founders only | 143 |
| … because of discard founders only | 36 |
| … because of both | 23 |
| … but pass on reports tracked within 48 h of founding | 60 |
| **still failing after 48 h** | **142** (24 %) |

This is an upper bound on the loss, and the replay leaves several things out:

- a report the classifier mislabels (report recall 0.93 on the holdout)
  removes a founder;
- tracked reports after 48 h are not counted;
- the singleton path is not replayed;
- the 0022 checks, which already split or refuse some of these clusters, are
  not replayed.

It is still the largest number in this evaluation. Many published stories
reach three newsrooms only because a commentary or an analysis is counted
as coverage.

**(b) Commentary links.** The linker was approximated without the
cross-encoder:

- a candidate is any pool article with cosine at or above the floor to a
  member, published within the story's member dates ± 7 days;
- each story takes three candidates, outside newsrooms first;
- stage 2 also caps each article at its three best stories.

| floor | pool | stories with ≥ 1 link, of 674 | articles placed | Republik / WOZ / Le Courrier placed |
|---|---|---:|---:|---|
| 0.56 | today: `is_opinion` | 465 | 387 | 7 / 15 / 22 |
| 0.56 | stage 2: perspective, 3 stories each | 488 | 920 | 13 / 15 / 35 |
| 0.62 | today: `is_opinion` | 272 | 278 | 5 / 8 / 16 |
| 0.62 | stage 2: perspective, 3 stories each | 351 | 617 | 9 / 12 / 19 |

The approximation overstates today threefold: production has 153 stories
with a link, against 465 approximated. It leaves out the cross-encoder
floor, the clustering-miss ceiling and the per-run request cap. Scaled by
that ratio, **stage 2 would take the stories with a perspective link from
153 to about 160 (floor 0.56) or 200 (floor 0.62). That is an estimate
resting on an uncalibrated approximation.** The firmer effect is on articles
rather than stories: roughly twice as many pieces placed, with Republik and
Le Courrier gaining most. The 3-story cap is taken as "the three nearest
stories". Without the `related` chain those may be one occurrence split
three ways, which flatters the count.

## What it does not show

- **One labeller, who is an agent**, who also wrote the prompt. The main set
  was labelled before the classifier ran on it, and the prompt was then
  revised against it. The holdout, 60 articles, is the only unbiased
  estimate, and at that size a 90 % rate has an interval of roughly ±8
  points.
- **Paywalled articles are judged on headline, teaser and address.** That is
  most of the NZZ, the Tages-Anzeiger's Abo pieces and all of Republik. The
  labeller saw the same material.
- **The stage-2 estimates are replays on founding sets and a cosine-only
  approximation of the linker.** The shifts in the pool are not simulated.
  Neither is check B of decision 0022 calling a mislabelled report
  commentary, nor debates anchored on a question.
- **One provider, one day.** The off-peak rate was measured; the peak rate
  is derived from the pricing table.

## Reproducing it

Branch `article-kind`, against a local copy
(`make sync-prod-db ARGS="--with-vectors"`):

- The labels and the regression runner:
  `uv run python -m unbubble_pipeline.experiments.article_kind regression`
  (260 calls, about $0.03; everything is rolled back). It prints the
  confusion matrix per set and the cross-tabulation against `is_opinion`.
- The backfill: `uv run python -m unbubble_pipeline.experiments.article_kind
  backfill --days 14 --budget 3`. It refuses any database not on localhost.
- The founder replay and the commentary approximation were scratch scripts
  and are not kept. The method above is complete enough to rebuild them from
  `story_article`, `gate.decide` and the Qdrant vectors.
