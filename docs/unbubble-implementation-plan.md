# unbubble.ch — implementation plan, Phases 5 to 10

Companion to `CLAUDE.md` §9, which carries the product reasoning. This document
carries the work: what is left, in what order, and what "done" means for each
piece. Phases 0 to 4 are substantially complete and are not repeated here.

**Renumbering note.** The original plan had a Phase 5 (quality loop) and a
Phase 6 (hardening plus launch). Phase 6 was doing two unrelated jobs — sizing a
server and talking to lawyers — and a new phase has jumped the queue, so:

| Was | Is now |
|---|---|
| — | **Phase 5** — restore output, make failure visible |
| Phase 5 (quality loop) | **Phase 6** |
| — | **Phase 7** — content correctness backlog |
| Phase 6 (hardening) | **Phase 8** — production readiness |
| Phase 6 (legal, publishers) | **Phase 9** |
| Phase 6 (launch) | **Phase 10** |

---

## Phase 5 — Restore output, and make failure visible

**Why first.** On 2026-08-21/22 the scheduled pipeline sent 1392 model calls
that all failed on an absent credential, and nobody noticed for over a day. The
config bug is fixed (`env_ignore_empty`, plus the client now refuses to call
without a key). What is *not* fixed is the reason it survived: there is no error
tracking, so a silently failing asset is only visible by querying `llm_call` by
hand, and "stories stopped updating" looks exactly like a quiet news day.

Everything downstream of this phase depends on the pipeline actually producing
output, so nothing else should start first.

**Work**

1. **Decide error tracking and wire it up** (open item 6, blocking). Sentry free
   tier is faster; self-hosted GlitchTip keeps data in Switzerland, which is
   part of the product pitch, and costs roughly 1 GB of RAM on the box that
   Phase 8 has to size anyway. The hooks already exist and no-op without a DSN.
2. **Alert on the shape of failure we actually had**: an asset whose calls all
   fail, and a feed whose `consecutive_failures` is climbing. A run that
   completes having achieved nothing must be loud.
3. **Fix cost logging.** `llm_call` has 2333 rows and **zero** recorded costs —
   litellm cannot price the Apertus models on this gateway, so it silently
   stores nothing. Price from a small config table of CHF-per-million rates
   (0.70 in, 2.50 out) rather than from the provider. CLAUDE.md §7.4 requires
   this and it is also the only way the estimates below stay honest.
4. **Log the headline translator.** `translate_headline` writes no `llm_call`
   row at all, so a few hundred calls a day are invisible to cost and latency
   reporting.
5. **Rotate the Public AI API key.** It was exposed in a session transcript.
   Independent of everything else here.
6. **Drain the extract backlog** (761 story members) and raise
   `extract_batch_size`. The current 40 was tuned against a limit we were
   misreading as a token quota; it is 30 requests/minute, and the client now
   paces itself to it. A day's real work is ~630 calls, so the ceiling is not
   close.
7. **Backfill Stage 2** at the current prompt so every published story has the
   4-to-8-sentence abstract and the lean/region-grouped insight. Today 13 of 49
   served syntheses are at the current prompt and 3 of 49 meet the abstract
   target.

**Acceptance**

- Every published story serves a current-prompt synthesis in all three
  languages, with a non-empty insight naming at least two newsrooms.
- Deliberately breaking one asset raises an alert within one run, without
  anyone querying the database.
- `llm_call` shows a non-null cost for every call, and the day's total matches
  a hand calculation to within ~10%.
- No story member older than 24h is left unextracted.

**Estimate** 3–4 days.

---

## Phase 6 — Quality loop

**Why.** Launch policy is "a human approves everything" (CLAUDE.md §7.4), and
that policy currently has no interface. Approvals happen through
`make review`, which is why `synthesis_review` holds 67 rows under reviewer
`cli` against 70 under `joel` — and the first thing this phase must establish is
which of those are genuine faithfulness judgements, because Phase 10 leans on
that number.

**Work**

1. Review UI behind auth: queue of drafts, the synthesis beside its input
   snapshot, faithfulness 1–5, notes, approve/reject.
2. Dead-letter views. Note that provider errors deliberately do *not*
   dead-letter — an outage is not a per-article fault — so this view needs to
   sit beside the run-health signal from Phase 5, not replace it.
3. Weekly quality report: acceptance rate by prompt version, mean faithfulness,
   guardrail failures by type, cost per story.
4. Audit the existing 137 reviews and label their provenance honestly.
5. **Attack the retry rate.** 129 retries against 356 synthesis calls is 36%,
   which is ~18% of all inference spend and, more importantly, a signal that
   the guardrails and the prompt still disagree about something. The weekly
   report should make the dominant failure type obvious.

**Acceptance**

- One full week of stories reviewed, 50+ genuine faithfulness scores.
- One prompt improvement shipped as a backfill, with before/after acceptance
  rates from the report rather than an impression.
- Retry rate measured per guardrail type, and the top cause either fixed or
  documented as a deliberate trade-off.

**Estimate** 5–6 days.

---

## Phase 7 — Content correctness backlog

**Why.** These are known-wrong or unmeasured things that a reader or a
journalist could reasonably challenge. None of them blocks the pipeline, all of
them are credibility.

**Work**

1. **Neutral story slugs** (`docs/decisions/0006`). A story is currently named
   in one outlet's voice, which is exactly the framing bias the product exists
   to surface.
2. **Evaluate clustering over a full news week** (Phase 2 leftover). Tuning used
   72 hand-labelled pairs across two days. Report precision and recall on a
   week, and confirm the reranker's non-monotonic score band (0.10–0.20 is 78%
   same-event, 0.20–0.35 only 56%) has not moved.
3. **`factuality` has no data at all.** Either source it or delete the
   dimension's remaining affordances. An empty filter that looks shippable is
   how an unsourced badge eventually ships.
4. **RSI has no quality score** from either study. Keep it explicit in the UI
   and record the absence as a data gap, not a low mark.
5. **The two untranslatable headlines**, where the model returns the original
   verbatim. Currently degrade honestly to the original with a language tag.
   Decide whether to retry them forever (3 calls/hour) or mark them settled.
6. **A mobile-overflow guard.** The 903px-column bug was invisible until someone
   looked at a phone, and there is no frontend test harness to hang an assertion
   on. Either add one narrow check or accept the risk knowingly.

**Acceptance**

- Slugs are language-neutral and no published slug changes (CLAUDE.md §6).
- A week's clustering labelled, with precision/recall written down.
- No UI control exists for a dimension with no data.

**Estimate** 4–5 days.

---

## Phase 8 — Production readiness

**Why.** The plan budgets one 8 GB / 4 vCPU VPS. The stack as it runs today
does not fit: the two self-hosted inference servers alone hold **10 GiB
resident** (embeddings 5.1, reranker 4.9), and the whole stack is ~11.5 GiB.
Those are GPU images on a GPU host, so the CPU footprint will be smaller — but
"smaller" is a guess, and the throughput question is real: the reranker scored
**20,773 pairs in the last 24 hours**, and `bge-reranker-v2-m3` is a 568M-param
cross-encoder. On a GPU that is ~4 minutes. On 4 shared vCPUs it is tens of
minutes to hours, competing with Postgres, Qdrant, the API and Nuxt.

This is the largest open technical risk and the largest open cost question, and
it must be answered by measurement, not by choosing a VPS and hoping.

**Work**

1. **Measure the CPU path**: run TEI CPU images for both models on a
   4-vCPU box and record RAM and pairs/second. Then compute the real hourly
   reranking window at 20k pairs/day.
2. **Decide the inference topology** from that measurement:
   - CPU on a larger VPS (16 GB) if throughput allows;
   - a GPU instance, which changes the cost picture by an order of magnitude
     and needs a quote from Infomaniak;
   - or a hosted reranker, which reopens the sovereignty argument that
     `docs/decisions/0002` and CLAUDE.md §1.5 rest on.
   Whichever wins, write it up as an ADR — this is a load-bearing decision.
3. **Restore drill** on a scratch VPS from a nightly `pg_dump`, with a written
   runbook, plus one Qdrant rebuild via backfill to prove vectors really are
   derived data.
4. Container resource limits, healthchecks, external uptime monitoring on `/`
   and `/api/health`.
5. Verify the `unbubble_dagster` database separation survives a fresh deploy.

**Acceptance**

- A documented restore on a fresh box, timed, by someone following only the
  runbook.
- The stack runs a full day's load inside the chosen spec, with the reranking
  window fitting inside the hourly schedule and headroom recorded.
- An ADR states the inference topology and its monthly cost.

**Estimate** 4–6 days, plus procurement lead time.

---

## Phase 9 — Legal and publisher relations

**Why.** CLAUDE.md §2 is research, not advice, and one specific limitation is
now measured rather than theoretical: **197 of 970 story members are
teaser-only, and NZZ is 55 of 55.** For a measured pole of the political
spectrum, the bias analysis is reading a teaser. That cannot be engineered
around — circumventing a paywall is a hard no — so it is a licensing
conversation or a permanent, disclosed limitation.

**Work**

1. **Swiss IP lawyer session.** Bring: the two-store schema as evidence that
   full text has no API path; the retention window (open item 4, default 30
   days); the Art. 24d reliance question; the quote caps; and the publishers'
   own robots.txt carve-outs quoted verbatim — RTS and RSI ban training crawlers
   but explicitly permit retrieval-augmented access with attribution, and
   Le Temps serves `use=reference`.
2. **SRG API request** to `partnermanagement@srgssr.ch`. One credentialed API
   covers SRF, RTS, RSI and SWI — three of our newsrooms — and is the single
   highest-value ask available.
3. **Publisher letters** to all covered houses. CH Media and SRF are the
   plausible first movers. Ask NZZ specifically about full-text access for
   analysis, given the 55-of-55 finding.
4. **UnbubbleBot transparency page**: what it fetches, how often, how to contact
   us, how to opt out.

**Acceptance**

- Retention window confirmed in writing and enforced in config.
- Letters sent to every covered publisher; responses or documented attempts on
  file.
- The teaser-only limitation either resolved for NZZ or disclosed on the
  methodology page in all three languages.

**Estimate** 2 days of our work, plus weeks of waiting. **Start the letters
during Phase 6** — the lead time is the constraint, not the effort.

---

## Phase 10 — Launch

**Work**

1. **A test reader per language region** walks the whole flow on a phone:
   browse, understand, click through, switch languages. This is the Phase 4
   leftover and it is the acceptance criterion that matters most, because it is
   the only one measuring the product rather than the pipeline.
2. Two weeks of seed content including one strong cross-language story.
3. Analytics decision (open item 7): none, or self-hosted Plausible.
4. Verify Pinia Colada SSR on the feed and story routes (open item 3), with the
   documented per-route `useAsyncData` fallback ready.
5. Announcement in Swiss tech and media circles. The sovereign-stack angle is
   the press hook.

**Acceptance** CLAUDE.md §11, unchanged.

**Estimate** 3–4 days plus the seed-content window.

---

## Running costs

### Inference, from measured token counts

Apertus pricing: **CHF 0.70 per million input tokens, CHF 2.50 per million
output.** Volumes are the observed steady state — ~30 stories/day, ~170 story
members/day, three synthesis calls per story — and token counts are measured
averages from `llm_call`, not estimates.

| Call | Per day | Avg in | Avg out | CHF/day |
|---|---:|---:|---:|---:|
| Stage 1 extract | 170 | 2 370 | 269 | 0.40 |
| Stage 2 synthesis (×3 languages) | 90 | 5 025 | 661 | 0.47 |
| Synthesis retries (36% observed) | 32 | 6 909 | 659 | 0.21 |
| Headline translation (upper bound) | ~340 | ~250 | ~40 | 0.09 |
| **Total** | **~630** | **~1.16 M** | **~0.14 M** | **≈ 1.17** |

**≈ CHF 1.20/day, ≈ CHF 35/month.** Two observations worth carrying:

- **Backfills are cheap.** Re-synthesising all 181 stories in three languages
  is ~540 calls, about **CHF 3**. The "prompt improvements ship as backfills"
  design in CLAUDE.md §7.4 costs essentially nothing to exercise, which is the
  best possible news for the quality loop.
- **The 36% retry rate is ~CHF 0.21/day.** Not worth optimising for money;
  worth fixing because it means the prompt and the guardrails still disagree.
- Extraction currently runs on members of *candidate* stories too — 14 of 181
  stories are published — so ~85% of extract spend is on stories that never
  publish. At CHF 0.40/day that is not a cost problem, but it is why the
  backlog is 761 articles. The constraint is throughput, not francs.

### Infrastructure

| Item | CHF/month | CHF/day |
|---|---:|---:|
| VPS (8 GB — **does not currently fit**, see Phase 8) | 30–60 | 1.00–2.00 |
| VPS (16 GB, likely) | 60–90 | 2.00–3.00 |
| Backup object storage | 1–3 | 0.05 |
| Domain and DNS | ~1 | 0.03 |
| Error tracking (Sentry free, or GlitchTip = RAM) | 0 | 0 |

### Total

| Scenario | CHF/day | CHF/month |
|---|---:|---:|
| 8 GB VPS — *the plan's assumption, but the stack does not fit today* | 2.20–3.30 | 67–99 |
| **16 GB VPS — the realistic case if CPU inference works** | **3.20–4.25** | **97–129** |
| GPU required for the reranker | needs a quote; expect several times the above | |

So: **around CHF 100 to 130 per month**, of which inference is a quarter to a
third and the server is the rest.

Volume growth is cheap. Doubling the outlet count roughly doubles the CHF
1.20/day of inference, not the fixed CHF 60–90/month of hosting — the marginal
cost of another newsroom is a few rappen a day.

The one number that could break this is the reranker. If Phase 8 concludes it
needs a GPU, the monthly cost changes by an order of magnitude and the honest
options are a paid reranking API or a cheaper discrimination stage — and per
CLAUDE.md §4.4 we do not degrade to cosine, because cosine cannot tell a story
from a junk cluster (0.845 vs 0.843). Answer this early; it is the difference
between a CHF 100/month product and a CHF 500/month one.

### Not included

Human review time, which CLAUDE.md §9 correctly names as the scarce resource:
30–60 minutes a day during Phase 6 calibration.
