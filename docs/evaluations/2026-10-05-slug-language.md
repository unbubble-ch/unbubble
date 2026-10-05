# Story slugs in German

Date: 2026-10-05. Corpus: the 339 event stories founded on the production
copy in the seven days to 2026-10-05 12:50 UTC. One slug call per story
replayed from its founding headlines; nothing written.

## Why so many URLs were French or Italian

The model is asked for a short German description, and a check then refuses
any capitalised word or number that no headline wrote, to keep invented
names out of permanent URLs. A refused title falls back to the most
representative headline, in whatever language that is.

- **77 titles (23 %) were refused for a German common noun** the headlines
  did not use: «Kritik», «Prozent», «Schweiz», «Kanton», «Rücktritt»,
  «Vertrauen». German capitalises every noun. Among the flagged words read,
  none was an invented name.
- **21 titles (6 %) came back in French or Italian** when the founding
  headlines were only in those languages.
- Of the 62 stories founded without a German headline, 55 ended with a
  fallback or non-German slug.

## The change

- The model lists the names it used, spelled as the headlines spell them.
  Only those names and the title's numbers are checked against the
  headlines (`slugs.slug_problems`).
- A title with French or Italian function words, once its names are taken
  out, is sent back once with the reason.
- The fallback headline is a German one where a German newsroom reported.

## Result on the same 339 stories

- Slugs with French or Italian function words: **72 before, 9 after**. Six
  of the nine are names («Marine Le Pen», «Yverdon-les-Bains», «Casino de
  Prilly», «Fleur de Pavé», «Avanti con Ticino», «UNO»), which the new check
  removes before it judges the language. The three that are French or
  Italian titles are sent back with the final word list, which this replay
  measured before «de», «du», «au» and «aux» were added.
- In a sample of 30 changed slugs read against their headlines, every name
  appeared in a headline and every number in one.

Existing slugs are permanent (rule 7) and unchanged.
