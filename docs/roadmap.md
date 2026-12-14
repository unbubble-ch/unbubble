# Roadmap

What is left, in what order, and what "done" means for each piece.

Companion to `project-status.md` 9, which carries the product reasoning; this
page carries the work. Phases 0 to 4 are substantially complete and are not
repeated here.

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
| Phase 6 (launch) | **Phase 11** |
| — | **Phase 10** — performance and discoverability |

---

## Phase 5 — Restore output, and make failure visible

**Status: substantially done.** Cost logging works and matches a hand
calculation; the headline translator logs; batch sizes raised; an asset that
achieves nothing now fails loudly instead of reporting success; `make health`
gives the standing answer. Error tracking was **deliberately skipped** by the
owner, and `make health` plus the fail-loud assets are the substitute — item 1
stays open. Outstanding: rotate the exposed API key, and the acceptance
criterion "every published story serves a current-prompt synthesis" waits on
human approval rather than on the pipeline.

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
   (0.70 in, 2.50 out) rather than from the provider. `ARCHITECTURE.md` 7.4 requires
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

**Status: instrument built, judgement outstanding.** `make quality` exists and
immediately reordered the priorities — quote handling was 40% of all guardrail
failures, which nobody would have guessed from reading rejects. Acting on it took
acceptance from 60% to 92% on live runs. Item 2 (dead-letter views) is deferred on
purpose — the table has 0 rows, because provider errors deliberately do not
dead-letter and the gateway enforces the JSON schema server-side. What remains is
the part only a human can do: a full week reviewed.

**The faithfulness score was added and then removed, and the removal is the
decision.** An earlier revision of this plan recorded that approval asks for a
1-to-5 score, because all 137 prior reviews carried exactly 4 — the old CLI
default — so the rolling average the auto-publish policy depends on was a
constant. Asking fixed the constant and introduced a worse problem: a reviewer
who does not think a synthesis is good enough does not approve it, so the score
asks the same question twice and doubles the taps on a queue whose only
bottleneck is human attention. Approval is now one tap, the score stays available
for a deliberate grading pass, and the signal governing auto-publish is the
rolling **approval rate**. Which means the acceptance criterion below should be
read as "a week's decisions", not "50 graded scores".

**Four things the review channel needed before it was usable**, each found by
using it rather than by testing it:

- **It has to speak first.** Reply-only meant the queue advanced exactly as often
  as someone remembered it existed, which defeats the point of reviewing on a
  phone. Four hours of silence, clock running from the reviewer's last
  interaction rather than the last nudge, quiet hours 22–08 deferred rather than
  dropped, and a restart earning a full interval so a crash loop cannot ping.
- **It has to count work, not history.** Approving leaves superseded drafts at
  `draft`, so counting any story holding a draft re-queued every story ever
  approved: 54 stories reported where 12 were real, and the draft offered was
  then *older* than the published one.
- **A stale card must not act on fresh text.** A card is a photograph; its
  buttons act on live state. One would have rejected a story that had been
  repaired since, and with two attempts already recorded that would have locked
  it out of re-synthesis permanently.
- **The card must show what the reader will see.** It rendered raw outlet slugs,
  because the website looks display names up itself — so the only rendering with
  slugs in it was the one a human reads before publishing.

**Why.** Launch policy is "a human approves everything" (`ARCHITECTURE.md` 7.4), and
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

**Status, re-checked 2026-09-11: items 1 and 7 have since shipped and are struck
through below.** Items 2 to 6 were not individually re-verified; read them as
written rather than as current.

**Work**

1. ~~**Neutral story slugs** (`docs/decisions/0006`). A story is currently named
   in one outlet's voice, which is exactly the framing bias the product exists
   to surface.~~ **DONE**: the `slug` prompt names the event, `invented_words`
   rejects proper nouns no source wrote, and published slugs read
   `betriebe-bemaengeln-grundkompetenzen-von-lernenden` rather than one
   masthead's headline.
2. **Evaluate clustering over a full news week** (Phase 2 leftover). Tuning used
   72 hand-labelled pairs across two days. Report precision and recall on a
   week, and confirm the reranker's non-monotonic score band (0.10–0.20 is 78%
   same-event, 0.20–0.35 only 56%) has not moved. Re-label after the symmetry
   fix: scores are now the *minimum* of both directions, so every threshold in
   `docs/decisions/0002` was calibrated against a different distribution.
3. **`factuality` has no data — and no affordances either.** Resolved: it
   appears only in the enum and the initial migration. Nothing filters, sorts or
   renders it, so there was nothing to delete; the item was written from a
   warning in `sources.md` rather than from the code. MQR does not publish a
   factuality measure — its dashboard has Berichterstattungsqualität,
   Gesamtqualität and Qualitätswahrnehmung, and Gesamtqualität is already seeded
   as `quality`. The enum value stays, documented as unbacked, so a future study
   has somewhere to go and nobody wires up a control before one exists.
4. **RSI has no quality score** from either study. Keep it explicit in the UI
   and record the absence as a data gap, not a low mark.
5. **The two untranslatable headlines**, where the model returns the original
   verbatim. Currently degrade honestly to the original with a language tag.
   Decide whether to retry them forever (3 calls/hour) or mark them settled.
6. **A mobile-overflow guard.** The 903px-column bug was invisible until someone
   looked at a phone, and there is no frontend test harness to hang an assertion
   on. Either add one narrow check or accept the risk knowingly.
7. ~~**No way to un-merge a published story.**~~ **PARTLY DONE**: the first of
   the two paths below exists as `unbubble-pipeline prune [slug]`, which
   surveys every story or drops the members the current clustering no longer
   supports, dry-run unless `--apply`. Retract-and-re-split does not exist.
   The opposite operation, folding two live stories about one event into one,
   exists since decision 0011 as `ops merge`, with the merged slug redirecting
   to the keeper; new duplicates should no longer form because an article is
   assigned to one story before any cluster is built. The
   original note: `story_article` is a snapshot that
   only ever grows, deliberately, so that a re-clustering can never silently
   change what a published story shows (`ARCHITECTURE.md` 6). The cost is that a story
   merged *in error* cannot heal: one published story held a Thusis restaurant
   fire, a Neuwilen barn fire and a fire in Spain, and after the clustering bug
   behind it was fixed it still held all six wrong members. Retracting by hand is
   the only move today. Needs a deliberate path -- prune members the current
   clustering no longer supports, or retract and re-split into the stories the
   clusters now say exist -- with the slug rules respected either way.

8. ~~**Commentary is starved by the opinion label.**~~ **DONE** (decision
   0012): every fetched primary is labelled by `classify_opinion`; the linker's
   pool was 98% unlabelled before. To measure after a week: commentary links
   per published story against 81 of 417, and the supplier skew.
9. ~~**A debate without an event is not a story.**~~ **DONE** (decision 0012):
   opinion pieces that fit no event form a debate story from three newsrooms
   within 14 days, synthesised by `prompts/debate.md`, shown under «Meinungen
   im Vergleich», which replaced «Am weitesten auseinander». To measure:
   debates formed per week and which newsrooms carry them.

**Acceptance**

- Slugs are language-neutral and no published slug changes (`ARCHITECTURE.md` 6).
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
     `docs/decisions/0002` and `product.md` 1.5 rest on.
   Whichever wins, write it up as an ADR — this is a load-bearing decision.
3. **Restore drill** on a scratch VPS from a nightly `pg_dump`, with a written
   runbook, plus one Qdrant rebuild via backfill to prove vectors really are
   derived data.
4. Container resource limits, healthchecks, external uptime monitoring on `/`
   and `/api/health`.
5. Verify the `unbubble_dagster` database separation survives a fresh deploy.
6. **Prune what is only derived.** Measured after five days: 59 MB total, of
   which `pair_score` is 27 MB and growing ~200 MB/month -- two thirds of all
   growth, in a cache that is only meaningful inside the 7-day cluster window.
   7629 of 85223 rows were already dead when measured. It is derived data the
   reranker recomputes on demand, exactly as Qdrant is (`ARCHITECTURE.md` 5: vectors
   are not backed up). Done 2026-09-15: `retention_purge` deletes `pair_score`
   and `directed_score` rows older than the full-text retention; the table had
   reached 117 MB in eight days by then.

   Second: **rejected synthesis versions**. Most of a synthesis row is
   `input_snapshot`, kept so a *published* synthesis stays reproducible. A
   rejected one needs it only until someone has read why it failed; after that
   the validation report is the useful part. Rejects outnumber publishes, so
   this is most of the ~66 MB/month the `synthesis` table adds.

   Together these take steady growth from ~300 MB/month to ~40 MB, which is the
   number the box should be sized against rather than the raw one. Explicitly
   *not* pruned: articles (~34 MB/month is noise against a 16 GB box) and the
   syntheses of old stories (a story page without its synthesis is a broken
   page).

**Acceptance**

- A documented restore on a fresh box, timed, by someone following only the
  runbook.
- The stack runs a full day's load inside the chosen spec, with the reranking
  window fitting inside the hourly schedule and headroom recorded.
- An ADR states the inference topology and its monthly cost.
- Growth measured over a week after pruning, and the VPS sized against that
  figure rather than against un-pruned cache.

**Estimate** 4–6 days, plus procurement lead time.

---

## Phase 9 — Legal and publisher relations

**Why.** `legal.md` 2 is research, not advice, and one specific limitation is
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
5. **Ask about images specifically.** Today a publisher's preview image is
   hotlinked and never rehosted, which is the conservative position. Phase 10
   wants to proxy, resize and cache them for performance, and that is a
   different act: a stored, transformed copy on our server rather than a link to
   theirs. Do not let a Lighthouse score decide this. Bring the two options and
   the reason each is wanted.

**Acceptance**

- Retention window confirmed in writing and enforced in config.
- Letters sent to every covered publisher; responses or documented attempts on
  file.
- The teaser-only limitation either resolved for NZZ or disclosed on the
  methodology page in all three languages.

**Estimate** 2 days of our work, plus weeks of waiting. **Start the letters
during Phase 6** — the lead time is the constraint, not the effort.

---

## Phase 10 — Performance and discoverability

**Why.** Story pages are the entire acquisition channel: no marketing budget, and
the press hook is a one-off. Search has to find them, and a reader arriving from
search on mobile data has to get a page that renders immediately.

**Measure first, because the obvious assumption is wrong here.** Warm numbers on
the current stack:

| | measured |
|---|---:|
| API, story detail | **10 ms** |
| API, feed (20 items) | 21–26 ms |
| Nuxt SSR TTFB, story page | **1.5–4 ms** |

So response time is not a problem today and a cache would not fix a measured
one.

**Re-measured on 2026-10-02, and two things had changed**
([evaluation](evaluations/2026-10-02-frontpage-payload-and-methodology.md)).
The front page's API response had grown to 670 KB, 650 KB of it the full outlet
shape repeated on every card; cards now carry slugs and the page serves each
outlet once (697 → 50 KB, SSR HTML 752 → 549 KB, 77 → 45 KB gzipped). And
`/v1/methodology` cost about two seconds on every call, parsing 51,811
validation reports per request; the pipeline now counts them hourly and the API
reads the stored set (1071 → 4 ms). Neither moved Lighthouse mobile beyond its
run-to-run noise: the home page is bound by 281 KB of script, 103 KB of fonts
and a publisher's photograph as LCP, not by the document. **Valkey earns its place as load insurance, not as a latency fix**, and the
distinction matters for how it is built: correctness under a traffic spike, not
milliseconds. The expensive path is the feed, which `selectinload`s every story's
articles → outlets → ratings → newsroom → owner and runs a `COUNT` beside it;
at `limit=50` under concurrency the database is the bottleneck long before the
app is. Invalidation is easy and that is the whole reason this is cheap to do:
content only changes when a pipeline run publishes something, hourly, so a
5–15 minute TTL is trivially safe and already matches the `staleTime` guidance in
`ARCHITECTURE.md` 5. Valkey rather than Redis because Redis is no longer BSD, and a
project whose pitch is an inspectable sovereign stack should not ship its one
proprietary-licensed dependency at the cache layer.

**Work**

1. ~~**Sitemaps.** There are none: `/sitemap.xml` is a 404. Hundreds of trilingual
   story pages exist and nothing tells a crawler they do. A sitemap index plus
   per-language sitemaps with `<xhtml:link rel="alternate" hreflang>` between the
   three versions of each story, and `lastmod` from `story.last_activity_at` so a
   story that gained a newsroom gets recrawled. This is the single largest gap
   in the whole plan relative to its cost.~~ **DONE**: `/sitemap.xml` is an
   index of `/sitemap-pages.xml` (static pages, outlets, publishers, archive)
   and one `/sitemap-stories-YYYY-MM.xml` per Swiss calendar month, all at the
   root because a sitemap may list only URLs below its own directory, each URL in
   all three locales with its hreflang set. Split by month rather than by
   language, because each `<url>` already carries its three alternates; on
   2026-12-14 the four month files held all 3,290 dated stories, the largest
   month 1,473 of them in 3.1 MB. An unreadable API is a 503, never a partial
   list. Why each choice: `apps/web/server/utils/sitemap.ts`.
2. ~~**`robots.txt`.** Also a 404. We hold publishers to theirs and require
   `UnbubbleBot` to honour it as a licence condition (`legal.md` 2.1); serving
   none ourselves is a poor look on a transparency page. Point it at the sitemap
   index.~~ **DONE**: served, everything allowed but the Nuxt payload files,
   and its `Sitemap:` line names the index.
3. **Structured data.** No JSON-LD anywhere today. A story page is unusual and
   the markup should say so honestly: it is not a `NewsArticle` we wrote, it is a
   page *about* coverage. `CollectionPage` carrying the synthesis, with each
   member article as a `NewsArticle` under its own `publisher` `Organization`, is
   the accurate description and the one that lets Google understand the
   story-to-source relationship. Plus `Organization` for unbubble itself and
   `BreadcrumbList`. Never mark up our synthesis as a publisher's article.
4. **Finish the social metadata.** `og:url` and `og:locale` are present;
   `og:title`, `og:description`, `og:image`, `og:type` and the whole Twitter card
   are missing, so every share renders as a bare link.
5. **Valkey in front of the read API.** Cache the feed, the home payload and
   story detail per `(route, language)`; invalidate on publish rather than
   guessing, with the TTL as a backstop. One more Compose service, ~64 MB.
   Do **not** cache the review or approval paths.
6. **The image problem, which is the real Lighthouse ceiling.** The LCP element
   on a story page is a **2000-pixel PNG hotlinked from `img.blick.ch`**
   (`imwidth=2000`), with no `width`/`height` attributes, so it costs both LCP
   and CLS. We cannot resize it, cannot serve AVIF or WebP, cannot set cache
   headers, and its TTFB is on the publisher's server. Below it, nine publisher
   favicons come from nine different hosts, each paying its own DNS and TLS
   handshake.

   Hotlinking is a deliberate legal position, not an oversight: we never rehost
   a publisher's asset. Optimising these images means proxying, transforming and
   caching them, which is a **different legal posture** and belongs in the
   Phase 9 lawyer session rather than being decided by whoever wants a better
   score.

   **Layout shift is already solved and needs nothing.** An earlier draft of this
   plan called for intrinsic `width`/`height` on every image, written from a grep
   for `width=` attributes. Measured with a `layout-shift` PerformanceObserver on
   a real story page, **CLS is 0**: `PreviewImage` reserves its box with an
   `aspect-*` class and `OutletFavicon` sets pixel dimensions on its wrapper,
   which does the same job. Kept here as a warning against grepping for one
   implementation of a property instead of measuring the property.

   That leaves one free win: `<link rel="preconnect">` for the image hosts that
   actually appear, since the favicons alone come from nine origins, each paying
   its own DNS and TLS handshake. Fonts are already self-hosted via
   `@nuxt/fonts`, for a stated privacy reason.

**Acceptance**

- Lighthouse ≥ 95 on mobile for the home page and a story page, run against the
  deployed site rather than localhost, with the LCP element named and its
  remaining cost explained.
- `/robots.txt` and `/sitemap.xml` serve, and Search Console reports the
  trilingual alternates without hreflang errors.
- Structured data passes the Rich Results test on a story page, and does not
  claim we authored anyone's article.
- Feed and story detail served from cache under a load test, with a documented
  invalidation path and a stale-content window no longer than one pipeline run.
- CLS stays at 0 (it already is) and is asserted rather than assumed.

**Estimate** 4–5 days, of which the sitemap and metadata are the first day and
carry most of the value.

---

## Phase 11 — Launch

**Work**

1. **A test reader per language region** walks the whole flow on a phone:
   browse, understand, click through, switch languages. This is the Phase 4
   leftover and it is the acceptance criterion that matters most, because it is
   the only one measuring the product rather than the pipeline.
2. Two weeks of seed content including one strong cross-language story.
3. **Age the feed, and build an archive.** The feed is already paginated -- 20 by
   default, capped at 50 -- so the front page does not grow without bound. What
   is missing is the distinction between *live* and *record*, and there is a
   principled cutoff rather than a matter of taste: a story cannot gain members
   once its articles leave the 7-day cluster window (`ARCHITECTURE.md` 4.4), so that is
   exactly when it stops being news. The feed shows the rolling window, ordered
   by `story.last_activity_at` rather than `first_published_at` -- a story that
   gained a newsroom yesterday is still live -- and everything older is reachable
   through date routes (`/de/archiv/2026-08`) alongside the topic-tag and outlet
   listings that already exist.

   **A story is never deleted.** Three reasons in order: `ARCHITECTURE.md` 6 forbids
   changing a published story's slug or URL and deletion is the extreme case;
   the stories are the evidence base for every framing claim the product makes;
   and story pages are the SEO surface, which for a site with no marketing budget
   is the whole acquisition channel. Ageing is a display decision, not a storage
   one -- the storage side is Phase 8 item 6, and it prunes only derived data.

   Wanted before launch rather than after: a launch feed that accumulates is a
   bad first impression, and archive routes are the first thing in this frontend
   with no existing route to copy.
4. Analytics decision (open item 7): none, or self-hosted Plausible.
5. Verify Pinia Colada SSR on the feed and story routes (open item 3), with the
   documented per-route `useAsyncData` fallback ready.
6. Announcement in Swiss tech and media circles. The sovereign-stack angle is
   the press hook.

**Acceptance** `project-status.md` 11, unchanged.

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
| Stage 2 overview (×3 languages) | 90 | 5 025 | 661 | 0.47 |
| Synthesis retries | ~70 | 6 909 | 659 | 0.45 |
| **Perspectives (per newsroom ×3 languages)** | **~450** | ~700 | ~130 | **0.37** |
| Headline translation (upper bound) | ~340 | ~250 | ~40 | 0.09 |
| **Total** | **~1 120** | **~1.6 M** | **~0.25 M** | **≈ 1.78** |

**≈ CHF 1.80/day, ≈ CHF 55/month** — revised upward from CHF 35 once the
per-newsroom paragraphs moved into their own calls. Measured on a real
nine-newsroom story: CHF 0.078 against ~CHF 0.02 before, so roughly 4× for the
largest stories and less for the typical one. The alternative was paragraphs
written alongside each other, which referred to each other ("nennt die gleichen
Zahlen") and therefore said nothing once the page rendered them as independent
cards. Worth every rappen of the difference.

The retry rate also went the wrong way and is the open item here: 78% observed
after the quote failures were removed from the retry trigger, so what remains is
insight and blind-spot failures buying a second attempt. Phase 6's report should
say which of the two dominates before anyone touches it.

**Re-measured 2026-09-15** over two production weeks
(`docs/evaluations/2026-09-15-synthesis-spend.md`): $5.70 a day, 87 % of it
writing, cards and review; 2325 of 3328 re-writes came within six hours of the
previous one at about two cents each, and cards were three quarters of all
calls, rewritten on every version. PR #23 raised the cooldown to six hours,
defers re-writes of released stories out of DeepSeek's peak hours and copies
cards whose prompt did not change; the same three ledger queries are the
follow-up after a week.

Two observations worth carrying:

- **Backfills are cheap.** Re-synthesising all 181 stories in three languages
  is ~540 calls, about **CHF 3**. The "prompt improvements ship as backfills"
  design in `ARCHITECTURE.md` 7.4 costs essentially nothing to exercise, which is the
  best possible news for the quality loop.
- **A retry costs as much as the call it repeats.** Quote failures were removed
  from the retry trigger for exactly this reason: routing them out of the veto
  bucket had briefly taken the retry rate from 30% to 100%, doubling Stage 2
  spend to buy a second attempt at a garnish whose fallback is to omit it.
- Extraction currently runs on members of *candidate* stories too — 14 of 181
  stories are published — so ~85% of extract spend is on stories that never
  publish. At CHF 0.40/day that is not a cost problem, but it is why the
  backlog is 761 articles. The constraint is throughput, not francs.

### Storage

Measured after five days of real operation: **59 MB**, and two thirds of the
growth is worthless.

| Table | Size | Growth | Note |
|---|---:|---|---|
| `pair_score` | 27 MB | ~200 MB/month | a cache, valid only inside the 7-day window; purged past 30 days since 2026-09-15, with `directed_score` beside it |
| `synthesis` | 6 MB | ~66 MB/month | append-only; most of it rejected versions |
| `article` | 6 MB | ~34 MB/month | keep |
| `article_content` | 7.4 MB | plateaus | 30-day purge works (105 purged) |
| `story` | 240 kB | negligible | never deleted, by design |

Pruning the first two (Phase 8 item 6) takes steady growth from ~300 MB/month to
~40 MB. That is the figure the VPS should be sized against.

### Infrastructure

| Item | CHF/month | CHF/day |
|---|---:|---:|
| VPS (8 GB — **does not currently fit**, see Phase 8) | 30–60 | 1.00–2.00 |
| VPS (16 GB, likely) | 60–90 | 2.00–3.00 |
| Backup object storage | 1–3 | 0.05 |
| Domain and DNS | ~1 | 0.03 |
| Error tracking (Sentry free, or GlitchTip = RAM) | 0 | 0 |
| Valkey (one Compose service, ~64 MB) | 0 | 0 |

### Total

| Scenario | CHF/day | CHF/month |
|---|---:|---:|
| 8 GB VPS — *the plan's assumption, but the stack does not fit today* | 2.85–3.90 | 87–119 |
| **16 GB VPS — the realistic case if CPU inference works** | **3.85–4.85** | **117–148** |
| GPU required for the reranker | needs a quote; expect several times the above | |

So: **around CHF 120 to 150 per month**, of which inference is roughly a third
and the server is the rest.

Volume growth is cheap, and this is where the per-newsroom paragraphs change the
shape slightly: inference now scales with *newsrooms per story*, not just with
stories. Doubling the outlet count roughly doubles the CHF 1.80/day of inference
and leaves the CHF 60–90/month of hosting alone, so the marginal newsroom is
still a few rappen a day — it is simply a larger few than before.

The one number that could break this is the reranker. If Phase 8 concludes it
needs a GPU, the monthly cost changes by an order of magnitude and the honest
options are a paid reranking API or a cheaper discrimination stage — and per
`ARCHITECTURE.md` 4.4 we do not degrade to cosine, because cosine cannot tell a story
from a junk cluster (0.845 vs 0.843). Answer this early; it is the difference
between a CHF 100/month product and a CHF 500/month one.

### Not included

Human review time, which `project-status.md` 9 correctly names as the scarce resource:
30–60 minutes a day during Phase 6 calibration.
