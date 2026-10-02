# One occurrence, five stories, and the biggest never published — 2 October 2026

## What it settled

On the day Guy Parmelin announced his resignation, the occurrence became five
stories, and a sixth formed that afternoon. The largest, 31 articles from ten newsrooms, was written eight times
in eight hours, reviewed never, and published never. Meanwhile four smaller
stories of the same occurrence went public. Two separate faults caused this,
and both are fixed on branch `one-story-per-occurrence`:

- **The duplicates.** Check B called a report `commentary` on the open story.
  That was the right verdict, but it left the report free, and discovery
  founded a new story on it. Perspectives found beside it lifted it over the
  gate. Every founding report of all four duplicates had been called
  commentary on an open Parmelin story minutes before, in the same run. Such
  reports are now kept out of discovery. Where they should appear instead is
  [decision 0027](../decisions/0027-one-story-per-occurrence.md).
- **The missing release.** The synthesis lane ticked at :12 on the
  assumption that the :07 ingest had finished by then. It had not: the ingest
  runs took 11 to 18 minutes and attached their articles at :12 to :15. Every
  synthesis round of the core story therefore described sources that had
  moved on before the review read them. A review refuses such drafts, so the
  next hour started again from nothing. Validation, budget and the reviewer
  played no part. Synthesis now starts in the gap after an ingest run, and a
  candidate whose first draft set is waiting for review takes no new members
  for one run.

The same evidence turned up a third fault, also fixed. The six-hour re-write
cooldown never applied to a released story whose sources had grown: 112 of
143 such re-writes came inside it.

Since stage 2 went live (2026-10-01 06:25 UTC), 5 occurrences were split
into 17 live stories, which is 12 surplus stories out of 94. The four
largest occurrences of the period are all among them. Of the hypotheses
tested, the size bound and check A caused none of the splits.

## Method

- **Corpus.** Production, read-only (`BEGIN TRANSACTION READ ONLY` over
  ssh and psql), on 2026-10-02 between 15:50 and 16:30 UTC.
  - `story`, `story_article`, `attachment_check`, `founding_check`,
    `cluster_check`, `synthesis`, `synthesis_review`, `story_release`,
    `pair_score` and `llm_call`.
  - From Dagster's own database, `runs` and the per-run asset metadata in
    `event_logs`.
  - 94 event stories founded since 2026-10-01 06:25 UTC: 89 published and 5
    candidates.
- **No replay and no model call.** Every counterfactual below is read off
  verdicts and scores the pipeline had already stored. It is an estimate
  that shows which founders a rule would have removed. It does not show what
  the following runs would have done instead. The money spent on this
  evaluation was $0.
- **Duplicates by reading.** The 94 headlines were read, and so were the
  member titles of every suspected group, by the agent that wrote the fixes.
  Two signals proposed candidate pairs:
  - founders that check B had placed on an older story;
  - founders that attach to another story's founders by tracking's statistic
    (mean of the three best cached reranker scores ≥ 0.20, founding coverage
    within 48 h).

  A group counts as split only when the reading finds the same occurrence
  under 0022's rule: the occurrence itself, or a direct reaction in the same
  news cycle.
- The queries are in
  [`2026-10-02-story-fragmentation-queries.md`](2026-10-02-story-fragmentation-queries.md).

## Results

### The case

| slug | created (UTC) | members | founding reports | founding perspectives | release |
|---|---|---:|---:|---:|---|
| `guy-parmelin-tritt-als-bundesrat-zurueck` | 08:46 | 31 | 6 (4 primaries) | 0 | none, candidate |
| `guy-parmelin-tritt-aus-dem-bundesrat-zurueck` | 09:47 | 12 | 3 | 5 | 10:21 |
| `guy-parmelin-tritt-als-bundesrat-ab` | 10:19 | 6 | 1 | 4 | 11:21 |
| `ruecktritt-von-bundesrat-guy-parmelin` | 11:16 | 7 | 1 | 6 | 12:15 |
| `ruecktritt-von-bundesrat-guy-parmelin-2` | 13:47 | 9 | 1 primary | 6 | 14:16 |

### Why five stories: the hypotheses

| hypothesis | finding on this case |
|---|---|
| (a) a burst split at `cluster_max_size` | **No.** `fragments_joined` was 0 in all 21 gate runs of the day. The core's founding cluster held 8 articles, and check A kept 6 of them, setting aside a Le Temps chronicle published hours before the announcement and one other. The 14 reports of the 09:14 run were *tracked* into the core. The memory note "max_size=15 splits big events" predates decision 0011. |
| (b) perspectives go to discovery before `link_commentary` | **Contributing, not decisive.** Perspectives were 4 to 6 of the founders of each duplicate. They lifted three of them over the gate, since each of those had a single report. But since decision 0025 a perspective cannot found a story, and in every duplicate the founding report was one check B had called commentary (next row). `link_commentary` could not have taken the perspectives anyway: it links only to *published* stories, and the core never was one. |
| (b′) reports check B called `commentary` are released to discovery | **Decisive for all four.** All 7 founding reports of the four duplicates had been called `commentary` on an open Parmelin story in the same run, minutes before the founding: Tages-Anzeiger «Das Erbe des Langsamstarters», watson Romandie «la rente à vie», SRF «Vom Alibi-Kandidaten zum Staatsmann», watson «Rückblick … im Video», watson «Dieses Ruhegehalt», SRF «Die Bilanz eines soliden Bundesrats» and watson «Teile der SVP würden Blochers Tochter …». A commentary verdict made nothing a member, nothing held, and nothing linked. |
| (c) tracking failed to attach later reports to the open candidate | **No.** Candidates are trackable, and the anchors were the founding cluster. Check B called 23 tracked reports `same_event` with the core and 6 `commentary`, and 25 reports were attached to it. Once duplicates existed they competed for later reports: 6 reaction pieces scored higher against a duplicate's founders and joined it. That is a consequence of the split, not its cause. |
| (d) check A splitting one occurrence by angle or language | **No.** Check A labelled each duplicate's cluster with the core's own occurrence («Guy Parmelin announces resignation from the Federal Council»), every time as one group. It reads a cluster and knows nothing of open stories. |

### Why the core never published

| round (UTC) | drafts at revision | member attached (ingest) | revision at review |
|---|---:|---|---:|
| 09:13 | 1 | 09:14:21 (14) | 2 |
| 10:13 | 2 | 10:14:01 (3) | 3 |
| 11:13 | 3 | 11:12:46 (1) | 4 |
| 12:13 | 4 | 12:14:23 (2) | 5 |
| 13:13 | 5 | 13:12:57 (1) | 6 |
| 14:13 | 6 | 14:13:30 (1) | 7 |
| 15:13 | 7 | 15:15:06 (3) | 8 |
| 16:13 | 8 | | |

- **No round was ever reviewed.** All 24 drafts passed validation
  (`validation_report.ok`), and none received a review row. `newest_drafts`
  and `already_triaged` read only drafts for the story's current
  `source_revision`, so `triage_syntheses` found nothing to review. The next
  hour's selection then saw no complete text for the current sources and
  started a new round, with no cooldown, since the story had no release.
- **The overlap.** The nine :07 ingest runs that day lasted 11.1 to 17.7
  minutes, and the synthesis runs 3.9 to 11.0. The cron comment said "Five
  minutes after the ingest tick, so a normal ingest run has finished". It
  never had.
- **The duplicates suffered the same race,** but it did no harm there. A
  published story keeps its last release while a round goes stale.
- **Cost.** The churn cost little: $0.094 in synthesis calls for the core.
  The harm is that the best story of the day never reached a reader.
- **What the hold alone would have done.** In 5 of the 7 rounds the ingest
  attached *after* the drafts were written (09:14:21 against 09:13:12, for
  example). Holding the members for one run would have let the 09:1x round be
  reviewed, and under the alpha policy published. In the other two rounds the
  ingest attached while the model was writing. The schedule change covers
  those.

### Prevalence since stage 2 went live

**Occurrences split across live stories.** 94 event stories:

| occurrence | stories | articles | what made the surplus |
|---|---:|---:|---|
| Parmelin resignation | 5 | 65 | commentary-called reports founded all 4 |
| Christa Pike's failed execution (Tennessee) | 4 | ≈25 | 1 by a commentary-called report; 2 by check B's `new_event` on a reaction (the UN request) or a development, plus a report never proposed to the older story |
| Flydubai cockpit attack | 3 | ≈22 | `new_event` on developments (the co-pilot «endoctriné», transferred; Trump suspects Iran); 2 perspectives already called commentary on the older story but not linked |
| French school protests | 3 | ≈24 | `new_event` on the next day's escalation of a protest running since 2026-09-28; arguably a new step |
| Thuringia AfD-ban hearing | 2 | 6 | 2 of 3 founders never proposed to the older story, 1 `new_event` |

- **Twelve surplus stories in all,** 13 % of the 94.
- **Not counted:** the Ständerat EU package, three stories on different
  decisions of one session (0022's open question 1), and the sixth arrest
  after RAF Fairford, a new step a day later.
- **Size decides.** The four largest occurrences of the period, each over 20
  articles, are all split. Of the occurrences under 10 articles, only the AfD
  hearing is.

**Mechanisms over the 12 surplus stories.** A story may show more than one.

| mechanism | decisive | contributing |
|---|---:|---:|
| report check B called `commentary` on the open story, released to discovery | 5 | 2 |
| check B `new_event` on a same-cycle development or third-party reaction | 3 | 4 |
| founder never proposed to the older story (retrieval or reranker below 0.20) | 0 | 2 |
| perspective check B placed on the older story but not linked (caps) | 0 | 3 |
| `cluster_max_size` | 0 | 0 |
| check A | 0 | 0 |

**The rule that shipped, applied to stored verdicts.** "A report check B
called commentary on an open story does not found" would have removed every
founding report of 7 of the 94 stories:

- the 4 Parmelin duplicates;
- `christa-pike-moerderin-…`;
- `urteil-im-fall-regeni-…`, a duplicate of a story open since 09-29 that was
  retracted in the reset;
- `gruppenvergewaltigung-an-der-cornell-university`, a duplicate of one from
  09-30.

All 7 read as duplicates. Three more stories would lose one founding report
but keep others (1 of 7, 1 of 2, 1 of 3). Whether those would still pass
the gate was not replayed.

**The same rule for perspectives was measured and not built.** It would
change 22 stories, among them stories of different occurrences. Putin's
Valdai speech is one: its founding perspective had been called commentary
on an older story about Russian strikes on Kyiv. For a perspective, check
B's `commentary` means "this occurrence or its immediate subject", which is
too wide to refuse a founding on.

**What the rule costs.** Tracking's check B called 20 reports `commentary`
since stage 2. The verdict mix on reports was 179 `same_event`, 60
`new_event`, 23 `different_event` and 20 `commentary`. Of those 20, 14 are
founding members of a story founded after the verdict, and 6 are placed
nowhere. With the fix, all 20 are placed nowhere until decision 0027
answers where they go.

**Candidates that never release.**

| | |
|---|---:|
| stories synthesised since stage 2 (with debates) | 105 |
| synthesis rounds | 260 |
| rounds never reviewed (stale before triage) | 26 (10 %) |
| stories needing ≥ 3 rounds before the first release | 3 |
| candidates with ≥ 6 drafts and no release after 2 h | 1 (the Parmelin core) |
| mean, p90 hours to the first release (released stories) | 0.75, 1.07 |

The three are the Parmelin core (8 rounds, no release after 7.5 h), the
Bardella antisemitism story (4 rounds, 5.0 h) and the F-35 story (3 rounds,
2.5 h). All three are fast-growing stories.

**Re-writes of released stories.** 143 since stage 2, over 55 stories. Of
those, 112 came within the six hours of `resynthesis_cooldown_hours` and 55
within ninety minutes. The cooldown and the off-peak deferral sat in the
branch for stories "delivered at the current sources". Every new member
moves `source_revision`, so a grown story never took that branch. This has
been true since 2026-09-11. The 2026-09-15 change that raised the cooldown
to six hours therefore changed nothing for growth.

**A counter that misled.** `below_gate_by_reason.no_report` read about
1,430 a run against 496 clusters formed. The difference is 1,371 cluster
rows of founded stories: they outlive their members, and `story_gate`
counted each one as a cluster without a report.

### What changed

| fix | where | test |
|---|---|---|
| A report check B calls commentary is held out of discovery and singletons, stored, and re-read each run without a call | `confirm.AttachmentOutcome.commentary`, `assets/clustering._track` | `test_one_story_per_occurrence`: the 09:47 shape (3 reports, 5 perspectives, one blob) founds before and finds no report after |
| A candidate whose complete first draft set awaits review takes no new members for one run, held rather than clustered | `review.queue.awaiting_first_review`, `tracking.hold_for_first_review` | wait, end of wait (older sources, verdict, release, hold, two languages), deferral |
| Synthesis runs in the gap after an ingest run: at most once in 55 min, never while ingest runs, within 12 min after one ends, regardless after 2 h | `jobs.synthesis_skip_reason`, `synthesis_schedule` every 5 min | the rule's five cases, plus wiring through `evaluate_tick` |
| A released story's re-write follows the cooldown, `outgrown` read against the live release, and the off-peak rule | `selection.offer` | first synthesis never waits; inside and outside the cooldown; growth a reader cannot see; a rejected re-write retried; peak defers |
| Memberless cluster rows are no longer counted as `no_report` | `story_gate` | |

New run metadata: `commentary_kept_from_discovery` and
`deferred_for_first_review` on `cluster_stories`.

### After the owner's two decisions, the same day

Both are recorded in decision 0027, questions 1 and 6, with their numbers.

- **Placed reports are linked as commentary on their story.** A report
  check B calls commentary is no longer placed nowhere.
  - 15 such pairs exist on live stories since stage 2, across 7 stories.
  - The free slots of the per-story cap (3) as they stand leave 7 links.
  - Read: 13 good, 1 weak, 1 wrong of 15.
  - Tests: linked though retrieval missed it and below the reranker floor;
    takes a slot like any link; counts towards the per-article cap; the query
    reads only this story's `commentary` verdicts and no member; a linked
    report is shown and a discard never is.
- **The re-write cooldown has two phases:** 2 hours during the first 24
  hours after a story's first release, 6 hours after that.
  - Tests cover both phases, the day counted from the first release rather
    than the latest, both phases reading their settings, and the off-peak
    deferral in either phase.

## What it does not show

- **Agent readings.** Every duplicate and mechanism verdict comes from
  reading by the agent that wrote the fixes. The pair signals only proposed
  candidates. The occurrence boundary for a rolling protest or a
  multi-session bill is a judgement, and the table counts only clear cases.
- **One day and a half.** The stage-2 window is about 33 hours. The four
  big occurrences are the whole sample of large events.
- **Estimates, not replays.** The counterfactuals read stored verdicts. A
  replay would ask check B again of what the duplicates absorbed, against
  the core, and some of those answers would differ. The prompt is not
  deterministic at temperature 0: 5 of 260 article kinds changed between
  runs in an earlier evaluation.
- **The schedule rule is a timing argument.** It rests on today's run
  durations. A synthesis batch longer than the gap, such as a prompt
  backfill of 40 stories, still overlaps the next ingest. For candidates
  the hold covers the stretch between a draft and its review. It does not
  cover the minutes in which the model is writing.
- **Two causes are left.** These fixes do not touch the `new_event` bias or
  the founders never proposed to the older story. Between them they account
  for Flydubai, the school protests, the AfD hearing and two of the Pike
  stories (decision 0027, questions 2 and 3).

## Reproducing it

Each query in
[`2026-10-02-story-fragmentation-queries.md`](2026-10-02-story-fragmentation-queries.md)
runs read-only on production through
`ssh … docker compose exec -T postgres psql -U unbubble -d unbubble`. The
run timings come from `-d unbubble_dagster`. The per-run counters are the
`ASSET_MATERIALIZATION` rows of `event_logs` for `cluster_stories` and
`story_gate`. Counts move as the day goes on. The figures here were taken
between 15:50 and 16:30 UTC.

## Operator list (nothing was changed on production)

Rule 7 makes each merge an operator's decision. `ops merge` folds the newer
story into the older one, and the keeper must be older and live.

1. **Parmelin, after the core has its first release.**
   - Confirm it first: `published_release_id` on
     `guy-parmelin-tritt-als-bundesrat-zurueck`. A candidate keeper has no
     public page, so merging into it now would redirect four public URLs to
     a page that does not exist.
   - Before the deploy, the core releases once a :07 ingest brings it
     nothing new. After the deploy, it releases within the hour.
   - Then run:

     ```
     make ops ARGS="merge guy-parmelin-tritt-aus-dem-bundesrat-zurueck guy-parmelin-tritt-als-bundesrat-zurueck --note 'same occurrence: Parmelin resignation, 2026-10-02'"
     make ops ARGS="merge guy-parmelin-tritt-als-bundesrat-ab guy-parmelin-tritt-als-bundesrat-zurueck --note 'same occurrence: Parmelin resignation'"
     make ops ARGS="merge ruecktritt-von-bundesrat-guy-parmelin guy-parmelin-tritt-als-bundesrat-zurueck --note 'same occurrence: Parmelin resignation'"
     make ops ARGS="merge ruecktritt-von-bundesrat-guy-parmelin-2 guy-parmelin-tritt-als-bundesrat-zurueck --note 'same occurrence: Parmelin resignation'"
     ```

2. **Christa Pike,** keeper `fallisce-l-esecuzione-capitale-di-una-donna-in`.
   - Clear: `christa-pike-moerderin-giftspritzenueberlebende-und-mehrfaches-opfer-schlimmster` and
     `gescheiterte-hinrichtung-von-christa-pike-in-den-usa`.
   - Probable: `l-onu-demande-de-ne-plus-tenter-d`. The UN's request is a
     direct reaction within 48 h, a member by 0022's rule.
3. **Flydubai,** keeper `netanjahu-wuerdigt-piloten-von-umgeleitetem-flydubai-flug`.
   - Clear: `le-copilote-du-vol-flydubai-aurait-ete-endoctrine`.
   - Probable: `il-copilota-omanita-del-volo-flydubai-trasferito-stamattina`, which
     holds developments within 48 h.
4. **French school protests,** keeper
   `les-etudiants-francais-rejoignent-les-lyceens-dans-leur`.
   - Clear: `schulproteste-in-frankreich`, the same day and the same arrest
     count.
   - Read first: `pourquoi-la-colere-des-lyceens-francais-doit-inquieter`, the
     next day's escalation.
5. **Thuringia AfD hearing,** keeper `klingbeil-fordert-pruefung-eines-afd-verbots`
   - Read first: `holen-uns-guetesiegel-der-verfassungsmaessigkeit-thueringen-beraet-ueber`. The
     keeper's founding cluster itself spans 09-26 to 10-01, so a merge
     would grow a story that is already mixed.

Slugs are as stored.

6. **A sixth Parmelin story** formed after the measurement:
   `ruecktritt-von-bundesrat-guy-parmelin-3`, a candidate.
   - If it publishes before the deploy, merge it into the core like
     the others.
   - If it is still a candidate, `review unpublish` keeps it from
     publishing, but its members then stay in that story for good.
   - Read its members before choosing.
