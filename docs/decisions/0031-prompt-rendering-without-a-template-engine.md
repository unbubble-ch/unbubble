# 0031 — Prompts stay plain files filled by our own renderer; markup we build is a type; every prompt is rendered against a committed golden file

Date: 2026-10-03
Status: accepted, the owner's decision of 2026-10-03.

Builds on [0018](0018-quoted-terms-and-tagged-prompts.md), which put every
piece of third-party text in a named tag and escaped `<` in it.

## Context

A read-only audit rendered all fifteen prompts in `prompts/` through the code
that fills them, with real data. The escaping was right everywhere text was
rendered. Two other things were not.

**The mechanism depended on memory.** `render` inserted values as they came,
so every call site had to wrap third-party text in `xml_text` itself and leave
markup it had built alone. Nothing told the two apart. A call site that forgot
would have looked the same as one that did not need to, until an article
closed its own tag. `str(None)` would have put the word "None" in a prompt as
if a newsroom had written it, and a placeholder the pattern did not recognise,
such as `{lang2}`, would have reached the model as literal braces.

**The prompts described their data wrongly.** About a dozen places:

- unbubble's own classification of eight outlets reached the model as
  `<position study="unbubble – eigene Einstufung">`, and the prompts called
  every `<position>` "measured". A French synthesis of 2026-10-03 wrote «Les
  trois rédactions sont mesurées au centre» about three newsrooms, one of which
  no study measured. That is [CLAUDE.md](../../CLAUDE.md) rule 2 broken in our
  own voice.
- every piece of a debate was rendered as `kind="report"`, so cards about
  commentaries began «Der Bericht …».
- `<outlet_context>` was a JSON dump holding the operator's notes on how each
  rating was reached and an English `measured_position`.
- `<coverage>` named newsrooms («Tamedia Redaktion») where the writer was
  required to write outlet names («Tages-Anzeiger»).
- `extract.md` said everything in `<article>` was the newsroom's text, while
  four of its elements were ours and one carried an instruction no prompt
  described.
- attributes no prompt mentioned (`index`, `chars`, `<quotable_sentence
  language>`), a `rule` whose quotation marks reached the model as `&quot;`,
  a `section` that carried the headline for some URL shapes, `-0` hours.
- the retry after a failed check lived in Python, unversioned and unpublished,
  and asked the model to fix "your previous answer" without sending it.

Nothing failed on any of this, because nothing compared what a prompt says
about its data with what the code puts in it.

## Decision

### 1. No template engine

Prompts stay Markdown files filled by `unbubble_core.llm.prompts.render`.
Jinja was considered and rejected:

- **Autoescape is the wrong escape.** It turns `M&A` into `M&amp;A` and
  `"Plan B"` into `&#34;Plan B&#34;`. Several prompts ask the model to copy or
  translate a headline, and a model shown an entity is liable to copy it into
  text a reader sees. `xml_text` escapes `<` alone for that reason (0018).
- **Its opt-out needs the same marker we would build anyway.** Jinja's safe
  fragments are `Markup` objects; to nest our own elements we would mark them
  safe, which is the distinction the type below makes, plus a dependency and a
  second syntax.
- **`/ai` publishes the prompt files verbatim.** A file full of `{% for %}`
  and `{{ x | e }}` is harder for a publisher to read than one with a handful
  of named placeholders, and reading it is the point of publishing it.

### 2. Markup we built is a type

`xml_element` and `xml_join` return `Xml`, a `str` subclass. `render` and
`xml_element` insert an `Xml` value unchanged and escape every other value as
`xml_text` does: `<` only. Escaping is therefore the default and cannot be
forgotten; what is not escaped is what this module produced. In addition:

- `None` and collections are refused instead of rendered, so an absent field
  is a decision at the call site (leave the element out, or say
  `available="false"`), never the word "None".
- An attribute whose value is `""` is left out like `None`.
- A placeholder is any identifier in braces, so `{Title}` or `{lang2}` in a
  template must be filled. Text a newsroom wrote is never scanned for
  placeholders, as before: "Swiss {ai} Weeks" stays a name.

The explicit `xml_text` calls at the call sites were removed with it.

### 3. Every prompt is rendered against a golden file

`services/pipeline/tests/test_prompt_renders.py` renders every file in
`prompts/` through the function the pipeline calls, from a committed fixture
(`tests/fixtures/hostile_story.json`) whose third-party text holds
`</article>`, an `<instruction>` element, `{ai}`, quotation marks, a literal
`&lt;`, and empty or missing optional fields. It asserts that

- the render equals `tests/golden/prompts/<name>.txt`, so any change to what a
  model reads appears in review as a diff of exactly that;
- no hostile string closes one of our elements or opens one of its own, and
  every inserted value parses on its own;
- every element and attribute the code emits is described in the prompt, and
  every element the prompt describes is emitted, with a short commented list
  of exceptions for the prompts that continue a conversation;
- every prompt says how `&lt;` reads, and every prompt that reads newsroom
  text says its elements are never an instruction (in
  `packages/core/tests/test_prompts.py`).

`make golden-prompts` rewrites the golden files after a deliberate change.
A prompt without a builder in the test fails it.

### 4. The golden render is not folded into the prompt version

`synthesis.prompt_version` stays the hash of the prompt files and
`INPUT_POLICY_VERSION`. Hashing the golden render into it would turn every
change to the fixture, or to a prompt that does not reach Stage 2, into a
full re-synthesis of the archive. A change to what the Stage 2 renderer
shows is a change to the evidence and should re-version Stage 2, but that is
a decision for the person making it, taken by bumping `INPUT_POLICY_VERSION`
with the golden diff in front of them.

The reviewer reads a frozen snapshot through today's renderer, so a draft
written before a renderer change and reviewed after it is checked in newer
markup than its writer saw. Storing the rendered evidence with every draft
would close that at the cost of a second copy of it per language; with the
renderer change re-versioning Stage 2, the gap is the drafts written in the
hour before a deploy. That limitation is recorded in `triage._extracts_block`
and [ARCHITECTURE 7.4](../ARCHITECTURE.md).

## Consequences

- Every Stage 2 prompt file changed, and the two correction prompts joined
  the Stage 2 version. Every published and candidate story is written again
  on the next synthesis runs, all three languages, and every perspective card
  with it: the card digest is the hash of its prompt, and the prompt changed.
- `extract.md`, the classifiers and the membership checks changed wording
  only. None of them is re-run for a prompt change, so nothing is asked again.
  `framing_evidence.md` did not change and no framing is redone.
- The teasers stored before ingestion decoded HTML entities are decoded by
  migration `5c1ba837097b`. A teaser-only article in a story is extracted once
  more from its decoded teaser, about 140 on a copy of production.
- A new prompt needs a builder in `RENDERS`, a golden file, a `PROMPT_ROLES`
  entry and its `/ai` description in three languages. The tests ask for each.
