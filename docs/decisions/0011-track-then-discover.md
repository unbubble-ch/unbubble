# 0011 — Track first, discover second: stories as the unit that absorbs coverage

Date: 2026-09-14
Status: accepted — implemented and calibrated the same day, see the evaluation

## Context

Stories are produced by re-clustering the whole seven-day window from scratch
every hour and then recognising which cluster continues which existing story by
article overlap (`STORY_MATCH_RATIO = 0.5`, measured against the smaller set).
Decision 0004 made membership stable once a story exists; nothing made the
*assignment* of an article to a story stable, because a story was only ever a
by-product of that hour's partition.

Measured on production on 2026-09-14, one week after the story table was
rebuilt (412 published stories, 2974 memberships):

* Any event with more than `cluster_max_size = 15` articles in the window
  cannot be emitted as one cluster. The first fragment continues the story; a
  later fragment whose overlap with it falls below 50 % is minted as a new
  story. The Unterengadin bus crash (27 articles in one evening) became two
  published stories sharing 8 articles; the Sachsen-Anhalt election became 35,
  four of them under an identical headline. 53 published stories hold more than
  15 articles, so the bound is now the normal case for a real event rather than
  the catch-all it was designed to break up.
* Because the partition differs every hour and each fragment is matched
  independently, the same cluster matches two stories above 50 % and its
  articles are added to both. 368 of 2974 memberships sit in more than one
  published story; 44 published pairs overlap by half or more of the smaller
  story.
* `story_merge` held 5130 proposal rows and no reader anywhere in the code.
  64 distinct proposals concerned two live stories. A proposal nobody sees is a
  decision nobody takes.
* The singleton rule reads each outlet's clustering rate from story membership.
  On the morning of the rebuild that history was empty, so the Weltwoche read
  as 0 % clustered, qualified as essayistic, and eight of its pieces, one of
  them a four-topic daily digest, were published as unique perspectives. Its
  rate a week later is 31 %; no singleton has been minted since 2026-09-08.
* `refresh_counts` reads the matched *cluster*, not the story, so
  `story.article_count` disagrees with membership on 185 of 412 rows. Nothing
  visible is wrong because the API derives its counts from the release.

Two ideas were considered and rejected. Pruning older articles, or earlier
articles from the same outlet, out of a story would not stop the splitting,
because clustering runs on articles and never sees stories, and it would hide
real coverage that the product promises to count and link. An hourly model call
adjudicating all published stories would treat the symptom at the point where a
language model is weakest, blind pairwise judgement over hundreds of items,
while the candidates it would need are already computable.

## Decision

### 1. Assignment before clustering

Each run first tries to attach every unassigned article in the window to an
existing **open** story; only what attaches nowhere is clustered. Attachment is
a function: an article joins its single best story or none, so an article can
no longer be in two stories. Discovery clusters contain only articles about
events no story covers yet, so they are small by construction and the size bound
reverts to the sanity ceiling it was meant to be.

Attachment reuses the machinery the gate already trusts. Qdrant supplies the
nearest story members; the cross-encoder scores the article against the story's
**anchor set**, both directions, keeping the lower score exactly as the gate
does, because attachment is a same-event claim. Scores go through `pair_score`,
so re-testing an article next hour reads the cache and the run stays
proportional to new arrivals.

### 2. Anchors, so a story cannot drift

A story's anchor set is the reporting members of its **first release**, frozen.
An article attaches only if it is the same event as the founding coverage, not
as whatever arrived last. This is what keeps election night from absorbing the
Bundestag debate two days later: a follow-up is a new event and becomes a new
story. Before the first release exists the founding cluster's members serve as
anchors.

### 3. Stories close

A story is open while its newest member is younger than `story_open_days`
(initially 3, a setting, calibrated by replay) and its earliest member younger
than `story_max_age_days` (7, the clustering window). The second bound was
added after the first replay: rolling war coverage never went quiet, each
day's strike scored as the same event as the founding reports, and one story
grew to forty articles over the whole week. A closed story accepts nothing; a
new article about the subject starts a new story. Nothing ever reopens.

### 4. Merge is an operation, not a log line

A story can be merged into an older one by an operator. The merged story keeps
its slug and answers a permanent redirect to the keeper, leaves the front page,
and its working members move into the keeper through the ordinary revision path.
Its releases remain untouched. Rule 7 holds: the URL keeps working and nothing
is rewritten silently. `story_merge` becomes the record of merges that were
executed, with who and why; the proposal writers in `attach_cluster` and
`reconcile_duplicates` are removed once assignment makes them redundant.

### 5. Same-outlet update chains are syndication

A newsroom re-publishing one live ticker under eight re-headlined URLs is
self-syndication and is collapsed by the syndication stage into one group, the
earliest version primary as for every other group. A pair is confirmed by a
shared article id in the URL (NZZ, watson, Blick, Tamedia keep one) or by
bodies overlapping at least half their word 5-grams (SRF keeps the body and
changes the slug); a lower cosine bar alone would collapse different pieces,
which measured at 0.953 and 0.959 for two French articles on one event.
Clustering, tracking and the gate see primaries only, the copies follow their
primary into the membership, and the article count no longer counts a
newsroom's own re-publications.

### 6. Singletons need history and a human

The essayistic rate is trusted only once story membership covers a minimum of
history; until then no singleton is minted. A title made of several
sentence-shaped segments is a digest and is not a candidate. Single-voice
stories are always reviewed by a person before release, whatever
`review_auto_publish` says for multi-newsroom stories.

## Consequences

* `matching_stories`, `also_matched` and `reconcile_duplicates` go away.
  Discovery clusters are disjoint by construction, so overlap can no longer
  reunite fragments of one burst; their cached cross scores can, and
  `cluster_attaches` joins a fragment to a story minted in the same run when
  most of its members clear the attachment bar.
* `story.article_count` and `newsroom_count` are recomputed from the whole
  membership, with the same newsroom rule the gate and the API use.
* Existing dual memberships in published stories are left as they are; the
  invariant is enforced for new assignments and repaired for known duplicate
  pairs through the merge operation. 64 live pairs are cleaned by hand with it.
* Three numbers are new: the attachment threshold, `story_open_days` and
  `story_max_age_days`. They were calibrated by replaying one production week
  (`experiments/replay_tracking.py`, against a database copied with
  `make sync-prod-db`) at thresholds 0.10 to 0.30 and open periods of 3 and 5
  days, comparing story count, how many stories each production event
  becomes, how many replay stories mix two production events, and the two
  known events by hand. 0.20, 3 days and 7 days were chosen; the table is in
  `docs/evaluations/2026-09-14-track-then-discover-replay.md`. A longer open
  period changed nothing; a lower threshold attached more and mixed more.
* The front page loses the near-duplicate cards and gains the ability to show
  a story's follow-ups once a `related` link exists; that link is a separate,
  later decision.
