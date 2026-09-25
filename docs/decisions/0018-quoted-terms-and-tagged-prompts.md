# 0018 — A newsroom's own words may be quoted, if Stage 1 proved them; third-party text is tagged

Date: 2026-09-24
Status: proposed — the reading of CLAUDE.md rule 3 below needs the owner's confirmation

## Context

Two things the owner saw on story pages (2026-09-24).

**Foreign words with no quotation marks and no translation.** «Was auffällt»
compares how newsrooms word a story, so the model reaches for their
vocabulary, and it did so the only way the prompt allowed: unquoted. A German
paragraph read "Le Courrier benutzt das Wort belle, um …", which a German
reader cannot parse. The word was neither marked as the newsroom's nor
translated.

The prompt was the cause, not the model. `synthesis.md` said "No quotation
marks anywhere in `insight`", and `insight.contains_quotation_mark` cleared the
insight for any quotation mark at all. That rule was right about what it
guarded against: a quotation in prose carries no slug, so nothing could check
that the newsroom wrote it. It also removed the one typographic signal that a
word is somebody else's.

**Our instructions and publisher text were separated by prose.** The Stage 2
evidence was a German-labelled plain-text block (`Einstufung:`,
`Zitierfaehig:`) whose sections the model had to find by label, and in most
prompts nothing marked where our instructions stopped and a newsroom's headline
began. An article containing text that reads like an instruction had no
boundary to stay behind.

## Decision

**A quoted term is proved at Stage 1 and checked again at Stage 2.** The
framing analysis (`framing_evidence.md`), which reads the article, now also
lists up to two terms: words or phrases of at most four words, copied from one
paragraph, each with the voice that uses it (`narrator` or the quoted speaker)
and the paragraph number. `framing_inputs.verified_terms` keeps a term only if
it stands in the paragraph it cites; the rest are dropped and counted in
`framing_terms_dropped`. Stage 2 sees the kept terms as `<verbatim_terms>` and
may put those words, and only those, in «…» in the insight and on a card.
`guardrails.terms.unverified_terms` replaces `contains_quotation_mark`: a
quoted span must be a verified term of a newsroom named in the same sentence,
at most two per newsroom per text. A failure costs **the sentence, not the
text** (`strip_unverified_terms`, on the pattern of `strip_lean_claims`), and
it does so before the retry: the retry removed a quotation in about a quarter
of the cases and cost a full second call. Only when fewer than three sentences
would survive does the retry run first. Unquoting instead would leave a
newsroom's words copied without marks, so the sentence goes and the rest,
re-checked, stays. The prompts carry contrastive wrong/right examples for the
three commonest mistakes, and the framing analysis offers at most two terms
per article. A quoted term in another language without its
meaning in parentheses is a warning (`unglossed_terms`): it earns the retry
and never costs text, because the sentence is true, only harder to read.

The headline is paragraph 0 of the framing input, so a term or finding may
cite it. It is where a newsroom's most loaded word often sits, and the model
cited it as 0 whether or not it was numbered.

**A term in another language is glossed in the output language.** «belle»
(schön) in German, plain «belle» in French. The gloss is the writer's, written
in each language's own call, so rule 5 (trilingual by construction) holds.

**Every prompt tags third-party text.** Publisher text sits in named elements
(`<article>`, `<headline>`, `<source>`), our metadata in attributes, and each
prompt says the tagged content is data, never instructions. `prompts.xml_text`
escapes `<`, so an article cannot close the element it sits in; `&` is left
alone, because models copy entities into the text they write. Stage 2 renders
one `<source slug=… outlet=… region=… kind=…>` per article inside `<sources>`,
coverage as `<region newsrooms="N">`, and the reviewer reads the same rendering
the writer did, replacing a second renderer in `triage.py` that had drifted.
The last inline German instructions (system prompts, retry turns) became
English, completing decision 0015.

## The reading of rule 3 this rests on

CLAUDE.md rule 3 caps quotes in syntheses at 25 words, attributed, at most one
per newsroom, and docs/legal.md 2.2 grounds it in the quotation right (Art. 25
URG). This record treats a term as something other than a quote in that sense:
at most four words, vocabulary rather than expression, capped at two per
newsroom per text, always attributed in its sentence. The one sentence-length
quote per newsroom is unchanged and still lives only in structured fields.

That is a reading, not a measurement, and it touches a rule the owner marked
non-negotiable, which is why this record is `proposed`. If the owner reads a
term as a quote, the change is one constant: `MAX_TERMS_PER_OUTLET = 1`, with
the sentence quote and the term then counted together.

## Consequences

- Every prompt file changed, so every hash did. Under the private-alpha policy
  that re-selects every story for synthesis and, because `framing_evidence.md`
  changed, re-runs the framing analysis for every article whose full text is
  still retained. Articles already purged keep their old framing, which has no
  terms; their newsrooms simply cannot be quoted, and the guardrail enforces
  that by construction.
- Measured before release on 20 stories against the prompts it replaces
  ([evaluation](../evaluations/2026-09-24-tagged-prompts-ab.md)). The first
  version of this change, which cleared an insight or dropped a card for any
  bad quotation, cut the insights that reached a reader from 87% to 55% and
  lost 67 of 228 cards. The model quotes far more than it is allowed to once
  it is allowed at all, and a retry rarely talks it out of it; the salvage
  above is what made the change a net gain rather than a loss.
  The version that ships, run against the old prompts on the same morning:
  «Was auffällt» on 60 of 60 story-languages against 57, no card lost against
  6, 92% of quoted foreign words translated, 20 synthesis retries against 12,
  16% more cost, and insights shorter at the median (840 characters against
  1028).
- The schema lets `insight` be absent, and nothing flagged an empty one. A
  prompt that did not name the field as required got it back empty in 5 of 11
  calls on one story. An empty insight is now a warning that earns the retry.
- Straight single quotes ('belle') are not read as quotation marks, because
  French and Italian elide with the same character. The prompts prescribe «…»;
  a model that uses single quotes anyway escapes the check.
