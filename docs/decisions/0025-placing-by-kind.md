# 0025 — Placing articles by kind: what stage 2 had to decide

Date: 2026-09-30
Status: accepted. Merged as #57 and live since 2026-10-01; the first production
run after its fix (#58) placed articles as measured here.

Builds stage 2 of [0023](0023-article-kind.md) on the owner's rules of
2026-09-30 (reports found and grow stories; perspectives become commentary
and debate voices; debates are anchored on a question; discard goes nowhere).
This record holds the choices those rules left open. The measurements are in
[the evaluation](../evaluations/2026-09-30-article-kind-stage2.md).

## Decision

### Founding

1. **A new story needs a report among its founders.** A cluster without one
   is held as `no_report`, whatever it reaches.
2. **A perspective counts only where check B places it.** Check B
   (`prompts/confirm_attachment.md`) is asked before the story exists, with
   the part's reports as the founding coverage and its perspectives as the
   candidates (`confirm.check_founding`, purpose `confirm_founding`, verdicts
   in `founding_check` keyed on the reports). `same_event` and `commentary`
   count; `new_event` and `different_event` do not. It is asked for every
   part that holds a perspective, not only when the reports alone fall short,
   so whether an analysis is a member does not depend on how many reports
   happened to arrive first. If the check cannot run, the cluster waits.
3. **A confirmed perspective is a founding member, not a commentary link.**
   The gate, the story's `newsroom_count`, «X Artikel, Y Redaktionen» and the
   front page's age anchor read one membership. Counting a link towards the
   gate and not towards the page would make them disagree, which is what
   `sources.group_sources()` exists to prevent. Today such perspectives are
   founding members already; the rule narrows which ones.
4. **After founding, only reports grow a story.** Tracking proposes reports
   only; a perspective on a running story is the commentary linker's.
5. **A singleton must be a report.** The WOZ's essays reached the page as
   single-article stories; they are commentary and debate voices now.

### Commentary

6. **The pool is `kind = 'perspective'`** (`sources.is_confirmed_commentary`,
   the linker's query, the release snapshot and synthesis all read it).
7. **No same-event ceiling.** It refused a candidate the cross-encoder scored
   as the same event, on the grounds that clustering should have taken it.
   A perspective is never tracked, so the ceiling would only refuse the pieces
   closest to the event.
8. **At most `commentary_stories_per_article` (3) stories per perspective,
   never two of one occurrence.** Without the `related` link of 0022, two
   stories count as one occurrence when their founding coverage began within
   48 hours of each other (0022's membership rule) and most of one's first
   three founders attach to the other's by tracking's statistic and threshold
   (`commentary.Occurrences`). The time bound is free and comes first. The
   cross-encoder errs towards calling two occurrences one, which costs a link,
   not a duplicate. Placements are read from the database, so frozen stories'
   links count; a founding membership counts as a place.
9. **`commentary_per_story` (3) and the topic and event floors stay,** as
   the candidate generator. Nothing measured argued for moving them.
10. **A language model confirms every link** (`commentary_check`, on).
    Similarity alone put 7 wrong links in a sample of 30. Check B of 0022
    (`prompts/confirm_attachment.md`) is asked about every candidate that
    clears the floors, against the story's founding coverage, and only
    `commentary` links: a piece on this occurrence or its immediate subject,
    never one on the general topic. Its `commentary` relation says exactly
    that, so the prompt and `attachment_check` are reused rather than
    duplicated. A verdict is stored per (story, article) and never asked
    again. If the provider fails, the story keeps its links and its
    candidates wait; `link_commentary` is red when no story could be judged.

### Debates

11. **Voices are perspectives**, and a group that clears 0014's newsroom rule
    is partitioned by a language model into the concrete controversies its
    pieces take positions in (`prompts/confirm_debate.md`, `confirm.check_debate`, verdicts in
    `debate_check`, keyed on the member set). Each question passes the
    newsroom rule again. One controversy is one vote, decision, verdict,
    dispute or contested policy; pieces arguing different sub-points of it
    belong together, pieces sharing only a subject do not, and a forecast or
    an explanation takes part in none. A piece joins a running debate only
    when the same check puts it with most of the debate's founders. If the check fails
    the group waits; `debate_question_check` off restores subject-only debates.
12. **Topic dumps are refused, sub-points are not.** A first version that
    demanded one identical question kept 1 or 2 of about seven genuine
    debates among today's 23. The shipped version keeps 4 to 6 of them over
    four runs and still refuses the dumps. A digest headline is kept out of
    the pool, because a Weltwoche bundle in a group sank the whole group at
    the newsroom rule.

### Articles without a kind

13. **Held, counted, never guessed.** An unclassified article is in no
    tracking, discovery, singleton, commentary or debate pool;
    `cluster_stories` reports `unclassified_held`, is red when no unassigned
    article in the window has a kind, and fails when `classify_kind` is off.
    An article whose classification failed is asked again by the next
    `classify_kind` run within `classify_window_days`; until then it is
    placed nowhere, which delays it rather than misplacing it.
14. **Every article linked as commentary is classified, whatever its age.**
    Without a kind it would drop off its story at the next release.

### What readers see

15. **The placement tag becomes «Zum Thema» / «Sur le sujet» / «Sul tema».**
    «Kommentar» was true while only opinion pieces were linked; an analysis
    or an interview under it would be mislabelled. «Meinung» is shown beside
    it when the piece is opinion (0023: the mark is the opinion flag on a
    perspective), and `classify_opinion` still produces it.
16. **A linked piece published before the story's first report shows its
    date and says it came first** («21. September, vor den ersten Berichten»),
    instead of a relative age that reads as a reaction.

### Classifier

17. **Viral clips, internet trends and lifestyle items without an occurrence
    of their own are `discard`** (`prompts/classify_kind.md`). A video of a
    real incident and a statement made on social media stay reports; a piece
    analysing a trend stays a perspective. Culture previews and reviews stay
    perspective: 0023's open point 4 is still open.

## Measured trade-off

On a production copy of 2026-09-30, replayed over the fortnight (details in
[the evaluation](../evaluations/2026-09-30-article-kind-stage2.md)):

| | today | stage 2 |
|---|---:|---:|
| published event stories not founded, of 642, after 48 h of reports | 0 | 86 |
| stories with commentary, of 731 | 173 | at least 243 |
| articles placed as commentary | 184 | at least 328 |
| Republik / WOZ / P.S. / Le Courrier placed | 3 / 2 / 2 / 7 | 8 / 5 / 1 / 11 |
| links read as good / weak / wrong (agent, sampled) | 6 / 9 / 5 of 20 | 23 / 5 / 2 of 30 |
| new debates the fortnight's pool forms | about 26 by subject | 6 per run |
| today's 23 debates kept, of about 7 genuine | | 4 to 6 |
| new model checks per day | | about $0.03 to $0.07 |

The stage-2 commentary figures are lower bounds: the check was replayed on
the links similarity had chosen, so a refused link's slot was not refilled
from the next candidate, as the linker does.

## Consequences

- There is no switch for placement by kind: turning `classify_kind` off stops
  `cluster_stories`. A DeepSeek outage delays new stories, links and debates
  instead of placing unclassified or unchecked articles.
- Migration `b8d4f2a61c35` adds `founding_check` and `debate_check`;
  commentary verdicts share `attachment_check` with tracking.
- The `/ai` page lists `confirm_debate` and says in DE, FR and IT that the
  kind decides placement; the Methodik page states the founding rule, the
  per-article cap and the question rule.

## Open, for the owner

1. **What «Meinungen im Vergleich» should hold.** The check lets through
   question-anchored pieces that are thin as a debate: a lifestyle question
   («getrenntes Schlafen»), two watson editions and two others describing
   calls for martial law (evaluation).
2. **Culture previews and reviews** (0023, open point 4).
