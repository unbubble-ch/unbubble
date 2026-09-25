# Tagged prompts and quoted terms, against the prompts they replace — 24–25 September 2026

## What it settled

Whether [decision 0018](../decisions/0018-quoted-terms-and-tagged-prompts.md)
could ship: the rewritten, XML-tagged prompts, and letting the synthesis quote
a newsroom's own words («belle» (schön)) once Stage 1 has proved them against
the article. It can, but only in the shape the measurement forced. The first
version cleared a paragraph for any bad quotation and cut the insights that
reached a reader from 87% to 55%. What ships instead deletes the one sentence
with an unprovable quotation, does so *before* the retry when enough of the
text survives, and teaches the model with contrastive examples. That version
put «Was auffällt» on 60 of 60 story-languages against 57 for the old
prompts in the same run, lost no card against 6, translated 92% of the
foreign words it quoted, and cost 16% more, with insights about a fifth
shorter (median 840 characters against 1028).

## Method

The production database copied locally on 2026-09-23 (`make sync-prod-db`).
Twenty published stories, chosen by a fixed query rather than by hand:

- 16 event stories from 14 September onwards with 3–8 outlets in at least two
  languages, at most 10 members, every member's full text still retained,
  ordered by `md5(story_id)`;
- the 2 newest single-outlet stories and 2 debate stories, the two shapes the
  prompts handle differently.

Each arm ran every stage the private-alpha policy runs, through the real stage
functions, inside a transaction that was rolled back: Stage 1 extraction with
its headline fill, the framing analysis, then Stage 2 in all three languages
with its per-newsroom cards and the guardrail cascade. 92 articles, 60
story-languages, one model throughout (`deepseek/deepseek-v4-flash` via
OpenRouter, production's). Card reuse was switched off in every arm, or the
old arm would have copied production's cards. The small prompts ran on 40
recent articles (opinion label), 30 headlines (translation) and the 20 stories
(slug).

The **old** arm is the committed code and prompts (`929a806`) run from a git
worktree, so each arm pairs its prompts with the code that renders them. Every
number below comes from the pipeline's own checks; nothing was graded by hand,
so this measures what the checks let through, not whether a reader finds the
text better.

## Results

Retries are model calls (`synthesize_retry` in the ledger). Cost is the whole
arm, all stages. The first four columns ran on 24 September; **old** and
**shipped** were run again together on the morning of 25 September, when the
provider charged about half as much for the same calls, so cost compares only
within one day. The shipped column's baseline is that second old run:

| same run, 25 September | old | shipped |
|---|---|---|
| «Was auffällt» present | 57/60 | 60/60 |
| median insight, chars / sentences | 1028 / 7 | 840 / 5 (shortest 3) |
| cards (dropped) | 210 (6) | 228 (0) |
| framing analysis ready | 85/92 | 92/92 |
| first attempt clean | 48/60 | 15/60 |
| synthesis retries | 12 | 20 |
| insights / cards quoting a word | 0/60 · 52/210 | 50/60 · 162/228 |
| foreign words with a translation | — | 80/87 |
| sentences deleted for a quotation | — | 30 |
| cost of the arm, USD | 0.079 | 0.092 |

How the version evolved, on 24 September against the first old run:

| | old | first version | + salvage after retry | + translation check | shipped (25 Sept) |
|---|---|---|---|---|---|
| «Was auffällt» present | 52/60 | 33/60 | 60/60 | 60/60 | 60/60 |
| median insight length, chars | 1064 | — | 924 | — | 840 |
| cards (dropped) | 218 (4) | 161 (67) | 221 (1) | 225 (0) | 228 (0) |
| syntheses rejected | 0 | 3 | 0 | 0 | 0 |
| first attempt clean | 41/60 | 17/60 | 16/60 | 17/60 | 15/60 |
| synthesis retries | 18 | — | — | 40 | 20 |
| insights quoting a word | 0/60 | 31/60 | 55/60 | 53/60 | 50/60 |
| foreign words with a translation | — | — | 79/96 | 95/108 | 80/87 |
| sentences deleted for a quotation | — | — | 34 | 19 | 30 |
| cost of the arm, USD | 0.144 | 0.156 | 0.160 | 0.149 | — |

The extraction, headline-translation and opinion prompts came out level in
every arm: 0 untranslated headline slots in any, 30/30 translations usable,
the opinion label agreeing with the stored one on 38–40 of 40.

What the first-attempt quotation failures were, in the "+ salvage" arm (66
problems over the 44 story-languages that had one): a word that is not a
verified term 27 (names such as «Emil» or «Le Constellation», headline
fragments, and one verified term written without its accents), the right term
in a sentence that does not name its newsroom 18, a phrase longer than four
words 15, more than two terms from one newsroom 5, an unpaired mark 1. In 40
of the 44 the quotation was the only fault, and the retry removed it in about
10.

## What changed because of it

- **Deleting, not clearing.** An unprovable quotation costs its sentence
  (`strip_unverified_terms`), for the insight and for cards; clearing the text
  had cost most of the story-languages it touched.
- **Deleting before the retry,** when at least three sentences survive,
  because the retry rarely fixed a quotation and cost a full second call.
- **An empty insight is flagged.** The rewritten prompt stopped naming
  `insight` as a required key and got it back empty in 5 of 11 calls on one
  story; nothing had caught it, because every insight check reads the text.
- **The headline is paragraph 0.** The framing analysis cited it as 0 whether
  or not it was numbered, and 11 of 92 analyses were discarded for it.
- **Two terms per article, not four,** and contrastive wrong/right examples
  for the three commonest failures.
- **Accent-blind matching** of a quoted span against the verified terms.

One arm was discarded rather than reported: an edit that replaced the
`<quoting_words>` section also deleted the `<fields>` section of
`synthesis_alpha.md`, because the regex began at an in-text mention of the
tag. The files still loaded and the arm ran. A test now pins each writing
prompt's sections (`test_every_writing_prompt_keeps_its_sections`).

## What it does not show

- Twenty stories, one model, one day of news. The old arm was run twice, and
  between those two runs «Was auffällt» present moved from 52 to 57, a clean
  first attempt from 41 to 48, retries from 18 to 12 and cards from 218 to
  210: a difference of five or so between arms is noise. Measured against
  that, the shipped version's three extra insights are inside the noise, its
  18 extra cards and 7 extra framing analyses beyond it, its 8 extra retries
  at the edge, and its shorter insights (188 characters, two sentences at the
  median) clearly real.
- Whether readers find a quoted, glossed insight more useful than a
  paraphrased one. That needs people, not checks.
- The production cards quote today too, unchecked: 51 of the old arm's 218
  cards contain «…», none of it verified against the article or translated.
  The new version checks every one; the old number is what it replaces.
- The slug fallback rate is only comparable from the "+ translation check" arm
  on: the detector counted every call as a fallback before it was fixed.

## Reproducing it

```sh
git worktree add ~/unbubble-ab/old 929a806
export UNBUBBLE_RELEASE_POLICY=private_alpha UNBUBBLE_LLM_DAILY_SPEND_CAP_USD=1000
H=services/pipeline/src/unbubble_pipeline/experiments/prompt_ab.py
PYTHONPATH=~/unbubble-ab/old/packages/core/src:~/unbubble-ab/old/services/pipeline/src \
  UNBUBBLE_PROMPTS_DIR=~/unbubble-ab/old/prompts \
  uv run --no-sync python $H run old sample.txt old.jsonl
uv run --no-sync python $H run new sample.txt new.jsonl
uv run --no-sync python $H compare old.jsonl new.jsonl
```

The sample's story ids and every arm's summary are in
[`2026-09-24-tagged-prompts-ab.json`](2026-09-24-tagged-prompts-ab.json). The
per-article output is not committed: it holds newsroom headlines and verbatim
terms, and it is regenerated by the command above.
