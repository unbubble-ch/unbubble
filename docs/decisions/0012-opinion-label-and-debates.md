# 0012 — Every article gets an opinion label; opinion pieces without an event become a debate story

Date: 2026-09-14
Status: accepted — decisions taken with the owner on 2026-09-14, implemented 2026-09-15

## Context

Two observations from the alpha, both measured on production on 2026-09-14.

**Commentary is starved by its label.** 81 of 417 published stories carry a
linked commentary. The linker admits a candidate only if Stage 1 has marked it
`is_opinion`, and Stage 1 runs on story members: of 5666 non-member articles
published in the last 14 days, 5561 were never classified. A commentary
candidate is a non-member by definition, so 98 % of the pool can never link,
whatever the thresholds say. This was already recorded in ARCHITECTURE.md 4.4
as "classifying candidates before linking, not tuning a threshold".

**A debate without an event is not a story.** Three opinion pieces on one
subject from three newsrooms score low on "same event" by design and form
nothing. The measured poles — WOZ at −79, Weltwoche at +59, Republik unrated —
publish mostly this kind of piece, so the product's purpose is served worst
exactly where the spectrum is widest.

The owner also wants the front-page section «Am weitesten auseinander»
(`most_contested`, ranked by fög lean spread) replaced by a section that holds
only such debate stories.

### What was measured before deciding the label method

Stage 1's 3116 labelled members (177 opinion, 5.7 %), with vectors, as the
reference:

| Method | AUC | Precision at recall ≈ 0.6 | Cost per article |
| --- | --- | --- | --- |
| URL section rule (`/meinung/`, `/kommentar/`, `/opinion/` …) | — | 0.70 at recall 0.21 | none |
| Title prefix rule («Kommentar:», «Editorial» …) | — | 12 of 177 hit | none |
| Linear probe on bge-m3 vectors (5-fold CV, balanced) | 0.933 | 0.51 | none |
| Reranker zero-shot, opinion vs report prototypes per language | 0.73 / 0.59 (difference) | ≤ 0.32 | one GPU call |
| Stage 1 extraction call | reference | — | $0.0012 |

A reader-facing «Kommentar» label cannot be wrong every second time, so
neither similarity model can carry it alone. The probe would work as a
prefilter (below 0.1 it skips half the articles and loses 3 of 177 opinion
pieces), but the saving is a few cents a day against a second model to
retrain and explain. About 500 primaries a day currently go unlabelled.

## Decision

1. **Every fetched primary gets an opinion label from a light model call**
   on title, teaser and lead paragraph, in the ingestion lane right after the
   full text arrives. About 500 calls a day; the call is a fraction of a
   Stage 1 extraction. Stage 1 keeps writing `is_opinion` for members, and its
   value wins where both exist. No probe, no reranker: measured, they are not
   good enough to show a reader, and a prefilter is not worth a second model.
2. **Opinion pieces first try to be commentary on an open event story**,
   exactly as today, now with a labelled pool. An article is in one place only.
3. **What fits no event forms a debate story** when opinion pieces from at
   least three newsrooms cluster by subject within **14 days** — the bar of an
   event story, twice the window, because weeklies argue slowly and a WOZ
   Thursday answers the previous week. Cosine for the subject, as the
   commentary linker already uses it, but at a higher floor: 0.62 instead of
   the linker's 0.56, because two essays share vocabulary the way an essay
   and a report do not. Measured on 369 unhomed opinion pieces from one
   production fortnight, 0.56 admitted two grab-bags of general Swiss-economy
   essays beside two real debates; 0.62 kept the pharma-pricing debate
   (Tages-Anzeiger, WOZ, Blick) and dropped the grab-bags; 0.66 dropped the
   debate too. No same-event requirement. `Story.kind`
   distinguishes `event` from `debate`; a debate's members are `story_article`
   rows like any story's, so the gate, the counts and the releases carry over.
4. **A debate is written up with its own prompt on the same page.** The
   prompt compares positions and arguments rather than framings of facts; the
   section shape (Auffälliges, gemeinsame Basis, Perspektiven) and every
   guardrail stay, quotes capped and attributed as before.
5. **Debate stories are released like event stories**: automatically under
   the private-alpha policy, otherwise the model's triage decides whether a
   person needs to look.
6. **The front page swaps one section.** `most_contested` goes; in its block
   comes «Meinungen im Vergleich» / «Opinions comparées» / «Opinioni a
   confronto», holding debate stories only, always rendered, cap 4. The
   `contested` flag and the lean-spread figure stay on story pages and the
   balance page; only the section is removed.

## Consequences

- Commentary on event stories should appear within a day of deployment,
  because the pool it draws from is labelled at last. The measured supplier
  skew (watson 20, SRF 13 … Weltwoche 2, WOZ 1 links) is the number to watch.
- A new story kind touches the Methodik page (a paragraph on what a debate is
  and how it is formed, in three languages), the API (`kind` on the story
  summary, the section vocabulary), the synthesis prompt set, and the
  release validation.
- The classifier's own accuracy is unmeasured until it runs; the first
  evaluation compares its labels with Stage 1's on the members both have seen.
- Cost: roughly 500 small calls a day on top of today's 4800 Stage 1 calls a
  week; measured after the first week and recorded.

One PR, by the owner's preference. The measurements above are the appendix
in `docs/evaluations/2026-09-14-opinion-label-methods.md`.
