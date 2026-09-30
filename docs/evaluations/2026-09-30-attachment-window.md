# Attachment window from both ends of the founding coverage — 30 September 2026

## What it settled

Check B, decision 0022's attachment check, was told how many hours a
candidate followed the *earliest* founding article. On its first day in
production it refused the Tages-Anzeiger's summary of the Ständerat's
decisions (`Ständerat: Die wichtigsten Entscheide der grossen EU-Debatte`,
30.9. 13:34) as a `new_event`, because the story had been founded when the
three-day debate opened. The candidate now carries the hours after both the
first and the latest founding article, and its address's section. The prompt
now says that a scheduled occasion running for days is one occurrence until
it ends, and that an interview in which someone involved makes the news is
`same_event`, not commentary. With those changes the case is `same_event` in
3 of 3 runs, against `new_event` in 3 of 3 before. The regression suite does
not get worse.

## Method

- **Suite:** the 112 labelled attachment candidates of
  [2026-09-30-discovery-merges](2026-09-30-discovery-merges.md), run with
  `confirm_regression --attachments --show` against the synced local copy of
  that morning.
- **Runs:** each prompt ran twice or three times on the same afternoon, on
  DeepSeek V4 Flash at temperature 0.
- **The Ständerat case:** its founding articles and the candidate were read
  from production, SELECT only, and judged three times per prompt without
  writing anything.

## Results

| Prompt | Runs | Exact relation (of 112) | Attach decision (of 112) |
|---|---|---|---|
| before | 3 | 86, 86, 85 | 101, 101, 100 |
| after | 2 | 91, 86 | 104, 101 |

- **Run-to-run variation** at temperature 0 is up to 5 exact relations and 3
  attach decisions. A prompt change therefore has to be judged over at least
  two runs. Check B stores each verdict and never asks twice, so the variation
  does not make production flicker.
- **Fixed:** the "interview = commentary" rule had turned Pfister's own
  admission (`Wir gestehen auch Fehler ein`) into commentary, and it is
  `same_event` again. Portraits and squad news around the Nations League match
  are no longer called commentary on it.
- **Still wrong in both prompts:** several French and Italian F-35 pieces that
  the labels call commentary come out as `new_event`.
- **Also found:** the Ständerat story's own first release holds two SRF pieces
  about demonstrators paying police costs, a different item of the same
  session. It was minted before check A existed.

## What it does not show

- **One real case, and a small suite.** The 48-hour bound against a founding
  span that is itself contaminated, as the Ständerat story's is, is not
  measured separately.
- **Stored verdicts are not re-asked.** The candidate that prompted this
  change keeps its stored `new_event` in production. That is intended: a
  prompt change applies to new questions.

## Reproducing it

`uv run python -m unbubble_pipeline.experiments.confirm_regression --attachments --show`
on the synced local copy, with the prompt at the commit that adds this file
and at its parent.
