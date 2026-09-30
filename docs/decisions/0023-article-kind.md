# 0023 — Every article gets a kind: report, perspective or discard

Date: 2026-09-30
Status: stage 1 accepted and built. Stage 2, which places articles by their
kind, is built on branch `article-kind-stage2` with the owner's answers of
2026-09-30 below; the choices the build made are
[decision 0025](0025-placing-by-kind.md), the measurements
[the stage-2 evaluation](../evaluations/2026-09-30-article-kind-stage2.md).

Refines [0012](0012-opinion-label-and-debates.md): the opinion label stays,
but it no longer decides where an article belongs. Keeps
[0014](0014-two-sided-debates.md)'s newsroom rule for debates. Builds on the
membership rule of [0022](0022-confirm-membership.md).

## Context

`is_opinion` answers two questions with one bit: what kind of article
something is, and where it belongs. The commentary linker links only
`is_opinion = true`, and discovery and tracking see everything else as
possible coverage. Measured on production over the fortnight to 2026-09-30:

- **Republik and the WOZ.** Republik has 41 of 47 articles linked nowhere,
  the WOZ 23 of 36. Their analyses, essays, explainers and interviews are
  rightly not opinion. They report no occurrence either, so they are neither
  members nor commentary.
- **Commentary.** Only 153 of 674 published event stories carry any
  commentary.
- **The reverse leak.** Discovery founded
  `armeechef-suessli-verbreitete-fixpreis-luege` as an event story from two
  opinion pieces, NZZ and Weltwoche. That went round decision 0014.
  0022's check A now refuses such groups, but it rediscovers per cluster, at
  a model call, what a label on each article could already say.

## Decision

### The classes (the owner's, 2026-09-30)

Exactly one per article (`unbubble_core.enums.ArticleKind`):

| kind | what it is |
|---|---|
| `report` | reports an occurrence with its own time and actors: a decision, statement, finding or incident. This includes an interview whose statement is itself the news («Blocher räumt Niederlage ein»), and a live ticker about one occurrence. |
| `perspective` | argues about, explains or analyses something without reporting a new occurrence of its own: commentary, opinion, analysis, essay, background, explainer, portrait, review, an interview about a subject. |
| `discard` | comparable with nothing: newsletter and briefing entries (Republik's «… Ausserdem: …», «Zudem: …», «🛋️ …»), multi-topic tickers and digests, service pieces (switching insurer, recipes, travel tips), promotions, comment-policy and subscription pages. |

### Stage 1: collect the kind (built)

1. **Storage.** `article.kind` (enum `article_kind`, NULL until read) and
   `article.kind_reason`, the model's one-sentence reason, for audit
   (migration `a7c3e91d4b20`).
2. **Classification.** One DeepSeek V4 Flash call per syndication primary,
   at temperature 0, with JSON validated by `ArticleKindLabel`, one retry, and
   every call in `llm_call` under purpose `classify_kind`.
   - It reads the newsroom, the language, the URL path, the headline, the
     teaser, and the opening where the fetch stored one lawfully.
   - Paywalled articles are judged without an opening, and the model is told
     so.
   - Prompt `prompts/classify_kind.md`, in English under decision 0015:
     rules and contrasting pairs, no specimen answer, asserted by a test.
3. **Placement in the pipeline.** Asset `classify_kind` in the ingest lane,
   after `fetch_fulltext`, beside `classify_opinion`. It has the same batch,
   window and lead length, is switched by `classify_kind`, and turns red
   when every call fails. No clustering asset depends on it, so an outage
   delays nothing.
4. **The opinion label is untouched.** `is_opinion` is still written by
   `classify_opinion` and Stage 1, and is still read by commentary, debates
   and the «Meinung» mark.

### Beside the opinion classifier, not instead of it, for now

One call yielding both labels would save about $0.09 a day, the cost of the
opinion call. Merging now would put a new producer behind the reader-facing
«Meinung» mark and the pool that commentary and debates read, in the same
change that is meant to change nothing downstream. The two labels do
disagree:

- 48 of 612 opinion pieces are not perspective. 33 of those are discard,
  mostly Weltwoche Daily bundles and two advertisements headed «Meinung».
- 2,158 non-opinion articles are perspective.

So stage 1 keeps the calls separate for $0.13 a day. Stage 2 should fold the
opinion bit into the kind call as a flag that exists only on `perspective`,
measure it against today's labels, and then retire `classify_opinion`. One
call then gives both answers, and they cannot contradict each other.

### Stage 2: place articles by kind (built, see decision 0025)

- **Reports found and grow stories.** A story needs at least one founding
  report. Perspectives that check B classes `commentary` on the occurrence
  count towards the story gate's newsrooms (point 1 below), but a cluster
  without a report is not a story. A published story keeps its members
  (rule 7), and the rule applies to what is placed from then on.
- **Perspectives become commentary, and feed debates.**
  - A perspective is linked to up to three stories of distinct occurrences.
    Once the `related` chain of 0022 exists, the three are chosen along it,
    so that one occurrence split into two stories does not use two slots.
  - It feeds debates anchored on a question, not on a topic cluster. 0014's
    rule holds: three newsrooms, or two on different measured sides.
- **Discard goes nowhere.** It is not a member, not commentary and not a
  debate voice. It stays in the display store like any article.
- **The «Meinung» mark** becomes the opinion flag on a perspective.

The code change is small by design: the candidate queries swap
`is_opinion` for `kind`, and a per-article cap is added to the commentary
selection. `cluster_stories` gains `classify_kind` as a dependency.

## Measured trade-off

On a production copy of 2026-09-30, with the classifier's labels checked
against labels the agent made. Details, CSV and caveats are in
[the evaluation](../evaluations/2026-09-30-article-kind.md).

| | |
|---|---|
| agreement, holdout labelled after the prompt was final | 54 of 60 (report P 0.88 / R 0.93, perspective 0.91 / 0.91, discard 1.00 / 0.71) |
| agreement, set the prompt was revised against | 190 of 200 |
| run-to-run change at temperature 0 | 5 of 260 answers |
| cost per call, measured | $0.00012 off-peak, $0.00024 peak, $0.00065 uncached ceiling |
| cost per day at 884 articles | about $0.13 ($3.80 a month) |
| fortnight backfilled, 11,558 primaries | 67 % report, 23 % perspective, 8 % discard |
| Republik, 45 | 2 report, 24 perspective, 19 discard |
| WOZ, 36 | 2 report, 23 perspective, 11 discard |

**Estimated stage-2 effect.** These are estimates, not replays of stage 2.

- **Founders.**
  - 245 of 600 published event stories of the fortnight have a founder that
    is not a report, and 38 have no report founder at all.
  - On report founders alone, 202 would not clear the gate when founded.
  - With the reports tracked in their first 48 hours, 142 still would not.
    That is about a quarter of the stories, and most of them reach three
    newsrooms today only because an analysis or a commentary counts as
    coverage.
  - This is an upper bound: classifier errors and later reports are not
    accounted for.
- **Commentary.** A cosine-only approximation of the linker, uncalibrated
  and overstating today's links threefold, moves stories with a perspective
  link from 153 to about 160 (floor 0.56) or about 200 (floor 0.62). It
  roughly doubles the articles placed, with Republik and Le Courrier gaining
  most.

## The boundary that is not reliable

- **Report against perspective, for a piece hooked to a fresh occurrence.**
  An assessment of a vote, an analysis of an agreement announced days
  earlier, a column retelling a meeting, an interview whose headline is the
  interviewee's sentence. The errors lean one way: perspective read as
  report, by the prompt's own tie-break. That is the safer error, because
  check B of 0022 names commentary as such before it attaches. Stage 2 should
  still not treat a single `report` as proof.
- **Discard at the edges**: event notices, culture previews, empty ticker
  shells, a press review of one subject.

## Alternatives considered

- **URL and title rules.** Measured in the 0012 evaluation for opinion: 0.70
  precision at 0.21 recall. The address is given to the model as evidence
  instead.
- **One call replacing the opinion classifier now.** See above: cheaper by
  $0.09 a day, and not yet measured against the label it would replace.
- **Letting check A and B carry the distinction.** They see clusters and
  candidates, not every article. They cannot keep a discard out of the pool,
  or place a perspective nobody proposed, and they pay per question.

## Decided by the owner, 2026-09-30

1. **The founder loss: perspectives count towards the gate but never found
   alone.** A story needs at least one founding report, which defines the
   occurrence. A perspective counts towards the three newsrooms only when
   check B has classed it `commentary` on that occurrence, never a
   perspective on the general topic. This keeps the stories that reach three
   newsrooms today only through commentary, and it still refuses a story made
   of commentary alone (`armeechef-suessli-verbreitete-fixpreis-luege`).
2. **Single-subject rolling pages are discarded.** They carry one subject but
   many occurrences, and in the coherence audit they bridged unrelated events.
   Individual articles on the same subjects stay reports.
3. **Weltwoche Daily and similar bundles are discarded,** and they are no
   longer debate voices.

## Open

4. **Culture previews and reviews.** They are perspective by the prompt.
   Should they be commentary on anything, or discard?

## Consequences

- From deployment on, every new primary has a kind within an ingest run,
  for about $0.13 a day. The distribution per outlet is a query away and is
  the input to deciding stage 2.
- A prompt change is measured with
  `python -m unbubble_pipeline.experiments.article_kind regression` against
  the labelled CSV before it ships.
- The `/ai` page lists the prompt, and says in DE, FR and IT that the kind
  is collected but decides nothing yet. That sentence changes with stage 2.
- Switching off: `UNBUBBLE_CLASSIFY_KIND=false`. The column stays, and
  nothing downstream notices.
