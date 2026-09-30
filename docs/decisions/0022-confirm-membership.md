# 0022 — A language model confirms story membership; short-cycle reactions are members

Date: 2026-09-30
Status: proposed. The code is on branch `discovery-bridges` behind two
settings, both off. Switching them on, and the three open questions at the
end, are the owner's call.

Supersedes one point of [0011](0011-track-then-discover.md): "a follow-up is
a new event and becomes a new story" no longer holds for direct reactions
within the same news cycle. Answers question 5 of
[0021](0021-story-coherence.md) ("how strict is discovery about the same
event").

## Context

About a third of published stories were founded on a cluster that joins
different events: 32.5 % of 1,132 published founding clusters (95 % interval
24 to 41 %), and 10 of the 31 event stories on the front page of
2026-09-30. The measurement is in
[the evaluation](../evaluations/2026-09-30-discovery-merges.md).

The cause is what the cross-encoder can see. On a headline and a teaser it
scores two occurrences of one kind as one event often enough:

- 38 % of cross-event founder pairs clear `rerank_threshold` 0.15, and 14 %
  clear 0.5.
- Body text makes that worse, not better.
- Average linkage at 0.90 then admits a stray on one moderate edge.
- The gate rewards it: in 24 of 32 mixed clusters, the majority event alone
  lacked three newsrooms.

Since decision 0011, discovery clusters only what tracking left, so these
leftovers wait up to seven days for a same-kind event. The mixed share rose
from 7 of 33 sampled pre-0011 clusters to 25 of 67 after.

The deterministic options were measured and none is acceptable. The cheapest
rule that separates 78 % of mixed clusters (average linkage at 0.75) also
splits 24 % of genuine ones and costs 323 of 1,126 stories. Complete linkage,
k-edge rules, articulation-point splits, time-gap splits and a place-name
veto all sit on the same curve or below it. The threshold is not wrong; no
threshold is right.

## Decision

### Membership rule (the owner's, 2026-09-30)

The deciding question: does an article report a new occurrence that would be
a headline in its own right? An occurrence is something that happens, with
its own time and actors: a decision, a statement, a finding, an incident.

| relation | what it is | effect |
|---|---|---|
| `same_event` | the occurrence itself, or a direct reaction to it in the same news cycle, at most about 48 h after the founding occurrence | member |
| `new_event` | a new occurrence on the same subject, or anything past about 48 h that is news in itself; when in doubt | its own story, later linked by `related` |
| `commentary` | opinion, analysis, explainer, interview, essay or background on the occurrence, with no occurrence of its own | linked, not a member |
| `different_event` | an unrelated occurrence of the same kind or topic | refused |

`story_open_days` (3) and `story_max_age_days` (7) stay. Topic similarity
alone never makes a member.

### Check A: discovery (`discovery_event_check`)

Before `story_gate` mints a cluster, DeepSeek V4 Flash (the extraction model)
partitions it into occurrences (`prompts/confirm_event.md`).

- It may split the cluster or remove articles, never add one.
- Every part passes the gate again. Removed articles stay in the pool, and
  the separated pairs are kept apart by the next run's grouping.
- Verdicts are stored per member set in `cluster_check`, with labels, the
  model and the prompt version, and are asked once.
- If the provider fails, or answers against the rules twice, the cluster
  waits for the next run. If every check in a run fails, the asset is red.

### Check B: tracking (`tracking_attachment_check`)

After the cross-encoder proposes attachments, one call per story names each
candidate's relation (`prompts/confirm_attachment.md`). Only `same_event`
attaches.

- Verdicts and reasons are stored per (story, article) in `attachment_check`.
- A candidate the model could not judge is held out of discovery for the run.
- If every check in a run fails, the asset is red.

Both checks run at temperature 0, with JSON output validated by Pydantic, one
retry that shows the model the rule it broke, and every call logged in
`llm_call`. The prompts state their contrasts as rules and carry no specimen
answer. The `commentary` relation from check B is the intended replacement
for the `is_opinion` gate in the commentary linker; that change is a separate
analysis.

### Thresholds

`rerank_threshold`, `cluster_distance_cut` and `cluster_blob_threshold` stay
where they are. The cross-encoder's job becomes proposing; refusing moves to
the model.

## Measured trade-off

Measured on labels made by the agent that ran the analysis, not by a person.
The owner should spot-check the CSVs before switching on.

| | best deterministic (average 0.75) | check A |
|---|---:|---:|
| mixed clusters separated or not published | 25 of 32 | 28 of 32 (the prompt that ships, twice; 25 for the previous prompt on the same day) |
| genuine clusters split | 13 of 56 | 1 of 56 |
| clusters losing a language or the story, of 1,132 | 214 | not replayed; 1 of 31 labelled cross-language clusters |
| follow-up clusters split | 12 of 12 | 2 of 12 (1 of 12 under the final prompt) |
| stories no longer published, of 1,126 | 323 | about 265, 230 of them mixed stories whose event lacked three newsrooms |

**Check B.** On 112 candidates for 10 stories, the member decision agrees
with the labels 102 times.

- It refuses all 29 labelled different-event candidates, among them the
  audit's drift (Lucens sport, Nordmazedonien side stories, Xhaka match
  reports, Eptingen).
- It keeps same-occurrence reports across languages.
- It errs on one side: it calls a third party's reaction within 48 h (Iran's
  denial, Rubio) a `new_event`. That makes a separate related story, not a
  mixed one, and a prompt revision measured against the regression suite
  should target it.

**Cost.** Measured at $0.00013 per A call and $0.00067 per B call.

- About 50 to 100 A calls and 142 B calls a day.
- $0.11 to $0.29 a day, $3 to $9 a month.

**What it does not do.**

- Check A does not enforce the 48-hour boundary inside a discovery cluster:
  it kept all 6 clusters that hold two related occurrences.
- Check B sees only what the cross-encoder proposes at 0.20, and scores some
  genuine reactions near 0. So the "reactions within 48 h are members" half
  of the rule needs wider candidate generation, which is not built.
- The `related` link between stories is not built.

## Alternatives considered

- **Tighter cuts and other linkage rules.** Measured; see Context.
- **Body text as reranker input.** Worse.
- **Qwen3-Reranker as a second opinion.** Dropped by the owner: the model is
  served without its template, and the gain was marginal.
- **Checking only suspicious clusters (hybrid).** The structural flags cover
  28 of 32 mixed clusters and would save about 45 % of A calls. At $0.01 to
  $0.06 a day, that saving does not pay for four missed mixed stories.
- **A manual detach tool.** Out of scope here; it is 0021's question 1.

## Open, for the owner

1. **Multi-week parliamentary processes.** Whether one bill across sessions
   is one story beyond the seven-day window, or a chain of related stories.
2. **One story per commentary.** 0021's question 4.
3. **Retroactive repair.** Whether to apply the rule to what is already
   published. A candidate list of 41 mixed published stories is at the end
   of the evaluation. Nothing on production was changed.

## Consequences

- Switching on: set `UNBUBBLE_DISCOVERY_EVENT_CHECK=true` and
  `UNBUBBLE_TRACKING_ATTACHMENT_CHECK=true` after the migration
  `fe3a2436fcfb` has run.
- The `/ai` page lists both prompts as "not yet switched on", and its row
  «Welche Artikel zu einer Story gehören» names only the embedding model and
  the reranker. Both texts change, in DE, FR and IT, in the same change that
  switches the checks on.
- A DeepSeek outage then delays new stories and attachments instead of
  letting unchecked ones through, and turns the clustering assets red.
- A prompt change is measured with
  `python -m unbubble_pipeline.experiments.confirm_regression` against the
  labelled CSVs before it ships.
