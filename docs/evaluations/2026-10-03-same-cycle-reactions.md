# Same-cycle reactions in check B — 3 October 2026

## What it settled

Check B (`prompts/confirm_attachment.md`) called a third party's reaction
within 48 hours a `new_event`, so the reaction founded a second story. That
was the decisive cause in 3 of the 5 occurrences split since stage 2
([fragmentation evaluation](2026-10-02-story-fragmentation.md)). The prompt
now draws the line the owner's rule draws:

- what someone **says** about the occurrence within about 48 hours is
  `same_event`, even when it would make a headline;
- what someone **does** with consequences of its own (a decision, vote,
  ruling, appointment, filing, arrest or finding) is `new_event`.

The rule is given as contrasting pairs, not as specimen answers. On 39 new
production cases, the 13 reactions go from 3 to 5 of 13 right to 13 of 13.
The 13 later steps and 13 different events stay right, in every run. On
the 112 cases of the old suite, the member decision does not drop:
101 to 102 before, 102 to 105 after.

Check A was left alone. None of its 9 splits since stage 2 separates a
reaction from its occurrence.

## Method

- **New cases.** 39 candidates in
  [`2026-10-03-same-cycle-reactions.csv`](2026-10-03-same-cycle-reactions.csv),
  taken from production's stored check B verdicts since stage 2 (2026-10-01
  06:25 to 2026-10-02 22:24 UTC). They were read from the local copy synced
  that night; production itself was not touched. There are three groups of
  13:
  - **`reaction`**: candidates production called `new_event` that the owner's
    rule makes `same_event`. These are Trump suspecting Iran, five Flydubai
    developments, three Pike pieces (among them the UN's request), three
    school-protest pieces and a party reacting to the premium rise.
  - **`later_step`**: genuine `new_event`s, all of them already called so by
    production. They are a governor appointing a special investigator
    (twice), two further arrests at Fairford, a federal initiative, a
    Deloitte forecast, a poll (twice), Mediapart's screenshots, the same
    protest past 48 hours (twice), a minister's demand at 61 hours and a
    Ständerat vote.
  - **`different`**: `different_event`s of the same kind or topic. Among them
    are another strike in Ukraine, another decree of the same session,
    another avalanche in Nepal and another decision of the same city
    council.

  Each row carries production's verdict and the reason for its label.
- **Labels.** The labels follow the owner's rule of 2026-09-30, applied by
  the agent that wrote the prompt, not by a person.
- **Anchors** are what tracking would use today (`tracking.anchor_ids`, at
  most 8). Each story's candidates go in one call, as in production.
- **The runner now clears stored verdicts.** A copy synced since check B went
  live holds production's verdicts, and `check_attachments` answers from them
  without asking the model. The runner now deletes them inside its
  rolled-back transaction. Without that, the old suite was partly reading
  production's answers.
- **Runs.** DeepSeek V4 Flash, temperature 0. Three runs of the old prompt,
  then three iterations of the new one: three, three and five runs. The
  table shows the old prompt and the text that ships. In all, 14 runs of 37
  calls each cost $0.10.

## Results

Each cell lists one number per run.

| | old prompt (3 runs) | shipped prompt (5 runs) |
|---|---|---|
| old suite, exact relation (of 112) | 89, 88, 87 | 95, 94, 93, 93, 91 |
| old suite, member decision (of 112) | 101, 102, 102 | 105, 103, 103, 102, 102 |
| `reaction` right (of 13) | 5, 5, 3 | 13 in every run |
| `later_step` right (of 13) | 10, 12, 12 | 13 in every run |
| `different` right (of 13) | 13, 13, 13 | 13 in every run |

The shipped prompt's first three runs are of a text with two paragraphs
wrapped differently.

**Fixed in the old suite:**

- Iran's denial after Fairford, wrong in 3 of 3 runs before and 0 of 5
  after;
- «Faut-il instaurer une commission d'enquête» and «Amherd a payé les
  avocats», both wrong in 3 of 3 before and 2 of 5 after.

**Still wrong:**

- **Rubio's «acteur étranger»** (both newsrooms) stays `new_event` in every
  run of either prompt. It is published 41 and 47 hours after the latest
  founding article, at the edge of the window.
- **Old errors that remain.** The two Corriere explainers labelled
  `same_event` still come out as `commentary`. The papal-visit explainer
  and Xhaka's NZZ interview, labelled `commentary`, still come out as
  `same_event`.

**What the first revision got wrong, and the shipped one corrects:**

- **Commentary.** The first revision also counted "what is reported about
  who did it and why". That turned «Ce que l'on sait…», two analyses of the
  Bilaterale debate and an F-35 interview into `same_event`, and the member
  decision fell to 100, 99 and 96. A sentence in rule 4 now says that a
  piece summing up, analysing or arguing about the occurrence or its
  reactions stays `commentary`.
- **Timing.** "Past the 48 hours a reaction is not `same_event`" left the
  Estonian minister at 61 hours as `same_event`. Saying "on the third day and
  later" fixed that.

**The guards improved too.** Under the old prompt, `later_step` missed the
Cornell special investigator (called `same_event`, a wrong member) and
Mediapart's screenshots (called `different_event`, not a member either way).
The "says versus does" contrast names an appointment and a finding as
`new_event`, and both are now right in every run. So the reactions were not
won by calling more things `same_event`.

### Check A

Check A (`confirm_event.md`) split 9 clusters since stage 2. Every split is
of different occurrences: two car fires, two motorcycle crashes, the Fribourg
and Vaud elections, Gemini against OpenAI, and others. The closest call put
the Olympics credit vote apart from the referendum debate before it, as its
preview rule intends. None splits a reaction from its occurrence, and the
fragmentation analysis found check A in none of the 12 surplus stories. Its
prompt is unchanged, and `--events` was not run.

## What it does not show

- **Tuned on the cases it is scored on.** The prompt went through three
  versions against these 151 candidates. A fresh holdout of production
  verdicts after 2026-10-03 is the honest test. Once deployed, read the
  `new_event` share of report verdicts, 60 of 282 since stage 2, and the
  number of split occurrences.
- **One pair is close to a case.** The pair "a foreign leader saying whom he
  suspects" resembles the Trump and Rubio cases in kind, though not in
  wording. Rubio stays wrong all the same.
- **Agent labels.** Some calls are judgements:
  - the copilot "allegedly indoctrinated" counted as an accusation voiced,
    not a finding;
  - students joining a running protest counted as the same occurrence on day
    one and a later step past 48 hours;
  - an arrest counted as a new step.

  The owner should read the `reaction` rows before relying on them.
- **The same prompt serves three callers.** It also serves the founding
  check and the commentary linker (`confirm_founding`, `confirm_commentary`).
  Rule 4's new sentence makes `commentary` firmer, which suits the linker.
  Neither caller was measured on its own.
- **Stored verdicts are not re-asked.** Production keeps its old verdicts.
  The change applies to new questions, so today's duplicates still need the
  operator merges listed in the fragmentation evaluation.

## Reproducing it

```
uv run python -m unbubble_pipeline.experiments.confirm_regression --attachments --show
```

Run it against a synced copy that holds the articles, which is any sync
since 2026-10-02 22:24 UTC. Use the prompt at the commit that adds this
file, and at its parent. The case builder read stored verdicts by story slug
and title. The CSV records the ids, so it does not need to run again.
