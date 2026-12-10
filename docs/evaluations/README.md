# Evaluations

A measurement that settled a question, written down on the day it was made.

These exist because the writeups had no home and were landing in `CLAUDE.md` by
default, where a dated one-off audit sat beside a standing rule and the reader
could not tell which was which. The rule of thumb:

| the writeup is… | where it goes |
| --- | --- |
| a number that justifies a live threshold, gate or schema choice | the prose in [`../ARCHITECTURE.md`](../ARCHITECTURE.md), [`../product.md`](../product.md) or [`../sources.md`](../sources.md), next to the thing it justifies |
| a decision that was genuinely open, with alternatives | a numbered record in [`../decisions/`](../decisions/) |
| an audit, a benchmark, an A/B, a before-and-after | here |
| how to do something at 3am | [`../runbook.md`](../runbook.md) |

An entry here is **append-only in spirit**. If a later measurement reverses it,
write a new entry and add a line at the top of the old one pointing forward,
the way the decision records do. Deleting an entry destroys the only evidence
that a threshold was ever anything other than obvious.

## What a good entry contains

The corpus it ran against, and how big it was. What was labelled by hand versus
derived from the system under test, because a benchmark graded by the thing it
is grading measures nothing. The numbers before and after. And the part that is
most often missing: what the measurement decided, in one sentence, so that the
next person does not have to rank the rows themselves.

Numbers without a corpus size are not evidence. Neither is a benchmark that
only contains easy cases: the embedding benchmark in
[`../decisions/0002`](../decisions/0002-embedding-model.md) turned entirely on
its hard negatives, and every model scored perfectly until they were added.

## Naming

`YYYY-MM-DD-short-subject.md`, dated for the day the measurement was taken
rather than the day it was written up. Supporting data files share the stem
(`2026-09-06-verifier-models.json` beside `2026-09-06-verifier-models.md`).

[`TEMPLATE.md`](TEMPLATE.md) is the starting point.

## Index

| Date | Entry | What it settled |
| --- | --- | --- |
| 2026-08-24 | [Ingestion completeness](2026-08-24-ingestion-completeness.md) | Eight of fifteen sources were losing articles; four rules for judging any feed |
| 2026-08-24 | [Clustering recall](2026-08-24-clustering-recall.md) | Why the WOZ barely clusters, and how many newsrooms the clustering actually misses |
| 2026-08-27 | [Operations audit](2026-08-27-operations-audit.md) | Four days of a wedged scheduler behind green health checks |
| 2026-09-06 | [Framing verification](2026-09-06-framing-verification.md) | The lens-based framing checker stays experimental |
| 2026-09-06 | [Verifier models](2026-09-06-verifier-models.md) | Which model to pilot as a verifier, and which not to |
| 2026-09-06 | [Multilingual Qwen verifier](2026-09-06-multilingual-qwen-verifier.md) | The same screening across the three output languages |
| 2026-09-06 | [Typed review repair](2026-09-06-typed-review-repair.md) | Structured-output repair for review calls |
| 2026-09-10 | [Front-page sections](2026-09-10-frontpage-sections.md) | Rotation off, `public_only` removed, scarce sections stop ageing out |
| 2026-09-12 | [Photo credits on publisher pages](2026-09-12-image-credit-availability.md) | Which outlets state a credit a machine can read, and what "no credit, no image" costs |
| 2026-09-14 | [Track-then-discover replay](2026-09-14-track-then-discover-replay.md) | One production week replayed through decision 0011 at seven settings: threshold 0.20, open 3 d, max age 7 d chosen; no article in two stories, bus crash one story, mixed stories 32 → 24 |
| 2026-09-14 | [Opinion-label methods](2026-09-14-opinion-label-methods.md) | URL rule, title rule, embedding probe and zero-shot reranker against Stage 1 labels: none carries a reader-facing label alone; decision 0012 takes a light model call |
| 2026-09-15 | [Why the triage raised almost every story](2026-09-15-triage-raise-rate.md) | 13 076 blocking entries bucketed: the reviewer never saw the framing findings, misread its coverage rule and filed «kein Problem» as a block; grounding a block in a quoted sentence took 25/25 raises to 16/25 on the same drafts |
| 2026-09-15 | [Ingest lane duration](2026-09-15-ingest-lane-duration.md) | Why every second ingest tick was skipped: the commentary linker re-scored 447 frozen pools per run with no cache, and the symmetric cache would have dropped 78 of 170 links; it gets a directed cache, closed windows are skipped, 5xx are retried |
| 2026-09-15 | [Triage second pass](2026-09-15-triage-second-pass.md) | The grounded reviewer's first day: 29 of 32 raised; the same 40 drafts re-reviewed with the work-package-2 prompt fall from 36 to 29 raises; the 31 surviving coverage blocks split into writer miscounts, permitted «dünn» wording, and eight self-cancelling entries now demoted mechanically |
| 2026-09-15 | [Revision loop sample](2026-09-15-revision-loop-sample.md) | Decision 0013 run on the 19 stories raised that afternoon: 11 approved after at most two revision rounds, 7 left for a person, 62 cards revised, 10 revisions discarded by the contract |
| 2026-09-15 | [Synthesis spend](2026-09-15-synthesis-spend.md) | Two weeks of the ledger: $5.70 a day, 87 % writing, cards and review; 2325 of 3328 re-writes within six hours of the last at $0.019 each; 19 % of calls in peak hours cost 24 % of synthesis spend; cards 53k of 71k calls, rewritten every version |
| 2026-09-16 | [Debate floor sweep](2026-09-16-debate-floor-sweep.md) | On the fully labelled pool the three-newsroom rule forms no new debate at any sensible floor; eleven two-newsroom pairs across measured sides or languages wait; decision 0014 admits two newsrooms on different sides |
| 2026-09-23 | [Front-page age anchor](2026-09-23-frontpage-age-anchor.md) | Why the White House press ban was missing: every age rule dated a story by its first article, so growing stories aged off at 72 h; dated by coverage, stories with 3+ active newsrooms per page 9.0 → 14.9, dead ones 16.6 → 12.9, turnover unchanged; decision 0017 |
| 2026-09-29 | [Story coherence audit](2026-09-29-story-coherence-audit.md) | Why a factory fire became a Super League round-up: tracking's anchors drifted to early-dated attachments (269 of 738 pre-release attachments fail against the founders, 103 never scored against them), 256 attachments preceded their story by more than a day, boilerplate bodies made unrelated videos "copies"; four mechanical fixes, the rest to decision 0021 |
| 2026-09-30 | [Founder-anchor rescore](2026-09-30-founder-anchor-rescore.md) | Cached-score rescore before merging decision 0021's founder anchors: 261 of 833 pre-release attachments refused, 13 of 14 sampled were drift; 89 of 2329 post-release refused, about 4 of 14 sampled genuine follow-ups; 305 never scored stay unmeasured |
| 2026-09-30 | [Discovery merges](2026-09-30-discovery-merges.md) | Why a third of published stories were founded on two events: the cross-encoder cannot tell two occurrences of one kind apart on headline and teaser, no cut or linkage rule fixes it without splitting a quarter of genuine stories, and a language-model check separates 30 of 32 mixed clusters while splitting 1 of 56 genuine ones; decision 0022 |
| 2026-09-30 | [Attachment window](2026-09-30-attachment-window.md) | Check B refused a three-day debate's own decisions because it was timed from the debate's opening; timed from both ends of the founding coverage, with the address section and a rule for multi-day occasions, the case is same_event 3/3 (was new_event 3/3); suite 86 → 88.5 exact, 100.5 → 102.5 attach decisions over two runs; runs vary by up to 5 at temperature 0 |
| 2026-09-30 | [Report, perspective or discard](2026-09-30-article-kind.md) | One model call sorts articles into the owner's three kinds at 54 of 60 on a blind holdout, $0.13 a day; Republik and the WOZ become mostly perspective and discard; but only reports founding stories would leave about a quarter of published stories below the gate after 48 h; decision 0023 |
| 2026-09-30 | [Placing articles by kind](2026-09-30-article-kind-stage2.md) | Stage 2 of decision 0023 replayed on a fortnight: 86 of 642 published stories not founded after 48 h (stage 1 estimated 142), similarity alone links 7 wrong of 30, so check B confirms every link: 23 of 30 good, stories with commentary 173 → at least 243; the question check by controversy forms 6 debates a run and keeps 4 to 6 of today's 23 without the topic dumps; new checks about $0.03 to $0.07 a day; decision 0025 |
| 2026-10-02 | [Front-page payload and methodology latency](2026-10-02-frontpage-payload-and-methodology.md) | The front page repeated the full outlet on every card (650 of 697 KB); cards now name outlets and the page serves each once: 697 → 50 KB, HTML 752 → 549 KB, 77 → 45 KB gzipped, same rendered markup. `/v1/methodology` parsed 51,811 validation reports per call; counted hourly by the pipeline instead, 1071 → 4 ms. Lighthouse mobile unchanged within noise, bound by script, fonts and the publisher's LCP photo |
| 2026-10-02 | [Story fragmentation](2026-10-02-story-fragmentation.md) | The Parmelin resignation became five live stories and its 31-article core was written eight times and never published: every founding report of the four duplicates had been called commentary on the open story by check B, and the :12 synthesis tick fell inside every :07 ingest run, so drafts were stale before review. Since stage 2: 5 occurrences in 17 live stories (12 surplus of 94), the four largest events all split; neither `cluster_max_size` nor check A caused any; 112 of 143 re-writes of released stories inside the 6 h cooldown; decision 0027 |
| 2026-10-02 | [The opinion flag in the kind call](2026-10-02-opinion-flag.md) | Whether `classify_kind` can produce the «Meinung» mark and let `classify_opinion` go (decision 0023): short prompt variants keep the kind (239 and 238 of 260, against 240 and 239), but on a fresh sample the flag agrees with Stage 1's full-text label at kappa 0.77, against 0.85 for the classifier it would replace, and would change about a third of today's marks; nothing retired; showing «Meinung» only on perspectives takes the intended 10 % without a model change |
| 2026-10-02 | [Mobile page speed](2026-10-02-mobile-page-speed.md) | Three measured changes: warming the page cache on deploy (first `/de` after a restart 546 → 7 ms locally, ~1.1 s on production); one shared set of region-map shapes (`/de` 606 → 228 KB, 46.9 → 37.8 KB gzip, parse −29 % but layout +11 %, main thread about even); hydrating front-page sections near the viewport (Lighthouse mobile 79 → 83, TBT 159 → 73 ms, longest task 359 → 223 ms). Interaction-only prefetch (tap +0.7 s) and font preload (wrong faces in @nuxt/fonts 0.14) measured and left out. SWR-cached pages carry `http://localhost` in canonical, og:image and JSON-LD |
| 2026-10-03 | [Reviews are not «Meinung»](2026-10-03-reviews-not-opinion.md) | A review rule in `classify_opinion.md` and Stage 1's `extract.md`. On 2,228 primaries, two runs each: reviews marked by the classifier 27 → 2, Stage 1's marked reviews 25 → 4 or 5 of 27; kappa against Stage 1 unchanged (0.867 to 0.874 holdout, 0.842 to 0.858 final, as before); 615 of 630 non-review opinion pieces keep the mark in both runs, with churn in both directions; about 16 stale review marks from the past 14 days, none on a published story, so no re-run; $0.61 |
| 2026-10-03 | [Same-cycle reactions in check B](2026-10-03-same-cycle-reactions.md) | Check B called a third party's reaction within 48 h a `new_event`, the decisive cause in 3 of 5 split occurrences; the prompt now separates what someone says (`same_event` within about 48 h) from what someone does (decision, vote, filing, arrest, finding: `new_event`), as contrasting pairs. On 39 new production cases, reactions 3–5 → 13 of 13, later steps and different events 13 of 13 in every run; old suite exact 87–89 → 91–95, member 101–102 → 102–105 of 112; Rubio still `new_event`; tuned on the scored cases, so a holdout after deploy is the real test; check A unchanged; $0.10 |
| 2026-12-10 | [Front-page cost against corpus size](2026-12-10-frontpage-corpus.md) | The front page loaded every published story with its articles per request: 206 ms at 96 stories, 13.8 s and 704 MB at 3,295, and the API hit its 1 GiB limit and hung. Summaries are kept between requests and rebuilt only where a story, its release or an article changed: 0.4 s, 156 MB peak, six response bodies byte-identical. An age limit was left alone: the page showed blind spots 38 to 52 days old that day. Kept summaries cost 8.3 KB a story |
| 2026-12-10 | [An age limit for the scarce front-page sections](2026-12-10-frontpage-age-limit.md) | With no limit the page showed blind spots 38 to 52 days old and a debate of 74 days. At 30 days every such story leaves, the page goes from 33 section stories to 32, and the right-blind-spot column holds one story (four candidates in 83 days). 14 days would retire debates as they form. The API holds 1,680 of 3,300 stories; requests are no faster; decision 0036 |
| 2026-12-10 | [Why old stories were chosen over new ones](2026-12-10-frontpage-old-stories.md) | The right-only class had no story from three days and took 8 of 44 places from the archive (13 to 69 days, all at relevance 0.77), while 24 blind spots from that week went unshown and three old ones sat in regional rows. With old stories entering only through floors: 1 story older than three days in the sections instead of 9, blind-spot row 1 and 1 days old. Cost: stories with left coverage 13 → 9 of 33; decision 0037 |
