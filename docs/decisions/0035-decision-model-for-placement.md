# 0035 — A decision model scores pairs and answers the closed checks

Date: 2026-10-16
Status: proposed. Run C, the configuration described below, measured within
noise of run A on clustering and better on article kind
([evaluation](../evaluations/2026-10-16-jev-decisions.md)); the owner decides
the switch.

## Context

Which articles are one story is decided by a cross-encoder (are these two the
same occurrence?) and four language-model checks (how does a candidate relate
to a running story, which parts of a cluster are one occurrence, which
perspectives found beside a story's reports count, which stories share a
subject), after two language-model classifiers (kind, opinion). Measured over
78 hours of production ([evaluation](../evaluations/2026-10-16-jev-decisions.md)),
that path finds an estimated 67–70 % of the article pairs that belong in one
story: the Pope's operation was three stories, the Hardplatz riot two, the
Saudi airport attacks two.

TypeSafe's Jev answers typed questions about given data with probabilities
and writes no text. On the labelled pairs it separated same-occurrence pairs
from different ones at AUC 0.98 against the cross-encoder's 0.82, and in two
replays of the 78 hours it raised the estimated pair recall to 91–93 %.

## Decision

1. **Pair scoring** (`Reranker`, `UNBUBBLE_RERANKER_API_FORMAT=jev`): each
   candidate is a three-way question (same occurrence / later step /
   unrelated) against the anchor, and the score is the probability of the
   first. Scores are cached under the model id plus a hash of the question,
   so a reworded question never reads an old score.
2. **The closed checks** (`UNBUBBLE_DECISIONS_BACKEND=jev`): opinion, the
   subject check and check B are Jev questions; check A and the debate check
   are every pairwise answer grouped by average linkage in code.
3. **Kind stays partly with the language model.** Jev's kind is used only at
   confidence ≥ 0.8 (97 % agreement with the labels on 72 % of them); below
   it the extraction model is asked as before. Jev alone agreed on 89 %,
   DeepSeek on 93 %, and the kind decides what may found a story.
4. **Sport stays out, in code, for both backends.** An article from a sport
   section never attaches to a story not founded as sport: a protest at a
   match founded a story that then took in every match report, which the
   model read as the same occasion and no rewording of the question stopped.
5. **The questions are published.** They live in `prompts/jev_questions.md`,
   which the code reads at call time and `/ai` serves with the prompts.

Not done, measured and rejected:

- Lowering the cosine gates: no same-occurrence pair among 529 neighbours
  below 0.50.
- A separate "new step" question, and routing uncertain check-B answers to
  DeepSeek: DeepSeek let in 42 of 61 follow-ups against Jev's 37.
- A hard limit in code turning `same_event` into `new_event` more than 48
  hours after the newest founding article. Built and replayed in run C, it
  changed 13 of 728 verdicts, mostly correctly, and on the judged pairs it
  removed 7 follow-ups for 1 true pair. Removed by the owner on 2026-10-16
  because of what it would also catch: production's check B kept 43 of 1,632
  `same_event` verdicts in 30 days past that limit, most of them late
  coverage of the same occurrence by Romandie and Ticino newsrooms (the Pro
  Senectute study at 69 h, the Zurich zoo's camels at 71 h), which is the
  cross-language comparison the product exists for. An article pushed out
  that way goes to discovery and can found a second story about the same
  occurrence. The limit also cannot see that a session, trial or summit is
  one occurrence until it ends, which the prompt's definition says, and it
  trusts publication timestamps that some publishers overwrite on update.
  The definition stays where the models read it, with the hours stated.

## Consequences

- Placement no longer waits on the cross-encoder's request limit: the two
  clustering steps took 14–26 and 21–26 minutes a run; in the replay all
  placement steps together took about three minutes per two hours of news.
- About $0.5–0.6 a day, against about $0.30–0.37 for the paths replaced; a
  question change costs one cold scoring of the window, about $1–2.
- TypeSafe, through OpenRouter, becomes a processor of headlines, teasers and
  article openings. Requests send `data_collection: deny`; zero retention is
  an enterprise term not held.
- Follow-ups remain the main error, as they are today: a later step put into
  the earlier story. The owner's definition (a resignation and the successor
  named the same day are two stories, one subject) is the target; neither
  model meets it reliably within the first 48 hours.
- What readers are told follows the switch. The methodology page names the
  decision model, its thresholds and the kind fallback, and its paragraphs
  say "a decision model" where they said "a language model"; `/ai` opens
  with the split between the model that writes and the one that decides, and
  serves the questions. The pair figure samples only the scorer in use.
- Jev's pair scoring is written to `llm_call` (`pair_score`,
  `pair_score_directed`), so the daily spend cap and the `/ai` costs include
  it; the cross-encoder reports no price and writes nothing there.
- The release's provider check asks the configured pair scorer to rank an
  obvious same-occurrence pair above an unrelated one and, with the checks on
  Jev, loads the question file and asks one question, so a dead key or a
  broken question file fails the deploy instead of the first run.
- Rollback is the two settings; nothing published is touched by either
  direction, since only placement from the switch onward changes.
