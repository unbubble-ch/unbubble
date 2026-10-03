# 0027 — One story per occurrence: where commentary-called reports go, and what is left

Date: 2026-10-02
Status: partly decided. The mechanical fixes that needed no product answer
are on branch `one-story-per-occurrence`. The owner decided questions 1 and
6 on 2026-10-02, and both are built on the same branch. Questions 2 to 5 are
still open.

Builds on [0022](0022-confirm-membership.md) (check B's four relations),
[0025](0025-placing-by-kind.md) (placement by kind) and question 2 of
[0021](0021-story-coherence.md) (the `related` link).

## Context

On 2026-10-02 the Parmelin resignation became five live stories. The
largest of them, 31 articles from ten newsrooms, was written eight times
and never published. Since stage 2 went live, 5 occurrences have been split
into 17 live stories, 12 more than there should be among 94. The four
largest occurrences of the period are all among them
([evaluation](../evaluations/2026-10-02-story-fragmentation.md)).

Three faults had one right answer and are fixed:

- **A report check B calls `commentary` on an open story no longer reaches
  discovery.** By that verdict it reports no occurrence of its own, so it
  cannot found one either. All seven founding reports of the four Parmelin
  duplicates were such reports. Applied to stored verdicts, the rule removes
  the founding reports of 7 of the 94 stories, and all 7 read as duplicates.
- **The release race.** Synthesis now starts in the gap after an ingest run
  instead of at a fixed :12, which landed inside every :07 ingest run. A
  candidate whose first draft set is waiting for review takes no new members
  for one run.
- **The re-write cooldown and the off-peak rule now apply to a released
  story whose sources grew.** Before, every new member skipped them, and 112
  of 143 re-writes of released stories came inside the six hours.

## Questions

### 1. Where does a report go that check B calls commentary on a story? — decided

**Decided by the owner, 2026-10-02: it is linked to that story as commentary,**
shown under «Zum Thema» exactly like a perspective, as 0022's table says
("linked, not a member"). It counts towards `commentary_per_story` and
`commentary_stories_per_article` like any other link.

The question came from the founding fix. That fix stops such a report from
founding a story, so without a link it went nowhere. Since stage 2 went live
there were 20 such reports, and 14 of them had founded or co-founded a
story, most of those duplicates. They are real pieces: Tages-Anzeiger on
Parmelin's legacy, SRF's portrait, watson on his pension. Making them
members (0025 point 3, by symmetry) was the alternative, and it was
rejected: after founding, only `same_event` makes a member.

**How it is built.** At the moment of the verdict the story is usually still
a candidate, and the linker serves only published stories. The verdict is
what waits, so nothing has to be queued:

- Tracking stores the verdict per (story, article) in `attachment_check`,
  whatever the story's status. Every run it proposes the report again, reads
  the verdict without a call, and holds the report out of discovery.
- `link_commentary` adds the reports so placed (`commentary.placed_reports`)
  to the story's candidates. It does this on every run in which the story is
  published and its candidate window is open, so the first run after the
  first release links them. Its topic similarity is the highest cosine to a
  member.
- They are added directly rather than left to retrieval. On a 31-member
  story each member's 20 nearest neighbours are mostly other members, which
  the candidate query skips.
- The reranker floors only propose candidates to check B, so a placed report
  is scored for the record and kept whatever it scores.
- The per-article caps (`Occurrences.eligible`) and the per-story cap then
  apply as to any candidate. The novelty ordering still gives a newsroom the
  story lacks the first slot.
- `sources.is_confirmed_commentary` shows a linked report. The linker is the
  only writer of links and admits a report only on this verdict. The links
  to reports that existed before sit on 12 rows of stories retracted in the
  alpha reset.
- A report once linked stays out of discovery after its story closes and
  tracking stops proposing it.
- The link moves the story's `source_revision`, so the first re-write after
  the first release brings it into the text, under the cooldown below.

**Measured on stored verdicts since stage 2** (2026-10-01 06:25 to 2026-10-02
16:30 UTC):

- 20 reports, each called commentary on one story. 15 are on stories that are
  live today, 7 of them; the other 5 are on stories retracted in the reset.
- Counted against the free slots of `commentary_per_story` (3) as they stand,
  the 15 give 7 links:
  - 3 of 6 on the Parmelin core;
  - 1 on the Pike execution story;
  - 1 each on the KillSec takedown, the UN request and the Olympic credit;
  - none on two Parmelin duplicates whose slots are full.

  Perspectives compete for the same slots, so the true number lies between 7
  and 15. The founding fix would also have stopped the duplicates, whose
  founders are among the 20.
- Read by the agent: all 15 pairs on live stories. 13 are good, 1 weak and 1
  wrong.
  - Good: Parmelin's legacy, portrait, pension (twice), video retrospective,
    a political scientist's assessment (twice), the photo retrospective and
    the Blocher interview; on Christa Pike, «Wie wirkt der Todescocktail?»,
    «Comment a-t-elle pu survivre», Le Temps on the «ratage», and «Le brutal
    cas fera-t-il basculer le débat».
  - Weak: SRF's session-preview ticker beside the Olympic credit, a
    multi-item format.
  - Wrong: a Blick Romandie piece on passwords beside the takedown of a
    ransomware gang, a service piece on the general subject.

  Today's perspective links read 23 good, 5 weak and 2 wrong of 30
  ([stage-2 evaluation](../evaluations/2026-09-30-article-kind-stage2.md)).

### 2. Check B's `new_event` on same-cycle developments

**Status, 2026-10-03: prompt revised on branch `checkb-same-day-reactions`,
not yet deployed.** `confirm_attachment.md` now separates what someone says
about the occurrence (`same_event` within about 48 h) from what someone does
(`new_event`). 39 production cases were added to the regression suite in
three equal groups. The 13 reactions go from 3 to 5 right to 13 of 13, and
the later steps and different events stay right in every run. The old
suite's member decision does not drop
([evaluation](../evaluations/2026-10-03-same-cycle-reactions.md)). The
`related` link is not built.

0022 recorded that check B errs one way: a third party's reaction within
48 h becomes a `new_event`. That bias is now the main cause of the splits
that remain:

- the Flydubai co-pilot «endoctriné», and Trump suspecting Iran;
- the UN asking Tennessee not to retry Christa Pike's execution;
- the next day's escalation of the French school protests.

**Proposed:** add these cases to the attachment labels, revise the prompt
against `experiments.confirm_regression`, and ship it only if the suite
does not lose its refusals of different events. Build the `related` link of
0021 question 2 for the `new_event`s that are genuine, so two cards on one
subject at least point at each other.

### 3. Reports never proposed to the older story

Two of the remaining splits had founders that tracking never offered to
the older story. Retrieval did not reach it, or the reranker scored them
below 0.20 against its anchors. Before founding, the gate could ask check
B of a part's reports against every open story whose founders the part's
members retrieve. That is wider candidate generation, which 0022 named as
missing.

**Proposed:** measure it first. Count, on a week of founding clusters, how
often an open story is retrievable but unscored, and what the extra calls
would cost.

### 4. Perspectives check B placed on an open story but not linked

A perspective check B calls `commentary` on story X stays unlinked when
X's three commentary slots are full. It may then count towards founding a
new story of X's occurrence. This happened in three of the remaining
splits.

Refusing every such perspective as a founder would change 22 stories, among
them stories of different occurrences: Putin at Valdai, called commentary
on an older story about strikes on Kyiv. For a perspective, check B's
`commentary` covers the occurrence "or its immediate subject", which is too
wide for a refusal.

**Options.**

- (a) Refuse it only when the new part's reports and X pass
  `commentary.Occurrences`' test for one occurrence.
- (b) Raise the cap for the story the perspective is closest to.
- (c) Leave it.

**Proposed: (a)**, measured on this fortnight before it ships.

### 5. Should a first release be what was written, not what is current?

The hold and the schedule close the race in the ordinary hour. They do not
close it for a synthesis batch that outlasts the gap, such as a prompt
backfill of 40 stories.

The guarantee would be a release that snapshots exactly the sources its
drafts were written from, at an older `source_revision`. The newer members
would then build beside it, as they do for any published story. That needs
the snapshot to carry article ids, a release built from them rather than
from the current membership, and the review queue to accept drafts for an
older revision of an unreleased story.

**Proposed: not now.** Watch "stories needing three or more rounds before
the first release" (3 of 105 since stage 2) after the deploy. Revisit if a
candidate goes unreleased past three rounds again.

### 6. The cooldown that never applied — decided

The owner set six hours on 2026-09-15 to fold a news day's burst into two or
three versions. It applied only to stories whose sources had not changed, so
since 2026-09-11 a growing released story was re-written about every hour.
Making it apply as written would leave a breaking story's afternoon of
reactions under the morning's text.

**Decided by the owner, 2026-10-02: two hours while the story is under 24
hours old, six hours after that.**

- **Settings.** `resynthesis_cooldown_first_day_hours` (2),
  `resynthesis_first_day_hours` (24) and `resynthesis_cooldown_hours` (6).
  The API's methodology parameters serve all three.
- **The off-peak rule is unchanged.** A re-write of a released story waits
  for the off-peak tariff in either phase.
- **The day is counted from the story's first release, not from its founding
  coverage.** The cooldown governs text readers have, and a fast-growing
  story is exactly the one whose first release comes late: the Parmelin core
  had none after seven hours. Counted from its first report, such a story
  would spend its busiest hours on the page already in the six-hour phase. A
  later re-release does not restart the day.
- **The growth rule is unchanged.** "Grew" is still a newsroom or a language
  region readers cannot yet see, read against the live release (`outgrown`).
  So a re-write the guardrails rejected is retried once the cooldown has
  passed.
- **A first synthesis still waits for nothing.**

## Consequences

- From the deploy on, `cluster_stories` reports
  `commentary_kept_from_discovery` and `deferred_for_first_review`. The
  synthesis schedule ticks every five minutes and skips most ticks, each
  with its reason.
- The operator list for today's live duplicates is at the end of the
  evaluation. The Parmelin merges wait for the core's first release, because
  a candidate keeper has no public page.
- None of this changes a published story (rule 7). Merges stay operator
  actions.
