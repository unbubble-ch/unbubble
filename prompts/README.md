# Prompts

Prompt files are versioned artefacts, not string literals in code. The version
is the **sha256 of the file's content**, which `load_prompt` returns and every
`synthesis.prompt_version` records. That is what lets anyone take a published
paragraph and recover the exact wording that produced it.

**The filename is a name, not a version.** It used to carry a `_vN` suffix, and
the suffix was never true: `synthesis_v1.md` had six different contents over its
life, `synthesis_v3.md` six, `synthesis_v2.md` three. A reader comparing two
syntheses at "v1" would have been comparing two different prompts, and git —
which does record what changed and when — was sitting right there. So a prompt
keeps one name for the job it does and git keeps its history.

## Editing a prompt

Edit it in place and commit. The hash changes, so:

* `synthesis.prompt_version` changes, and `selection.py` re-selects every story
  whose synthesis was produced by the old one;
* the Dagster observable source assets in `assets/prompt_versions.py` mark the
  dependent assets unsynced;
* rows produced by the old text keep pointing at the old text, which now lives
  only in git.

That last point is the one to weigh. A stored hash does not say which commit to
look in, so recovering the wording behind an old synthesis means hashing
candidate blobs out of history — `unbubble-pipeline prompts --history` does it.
Nothing is lost, but nothing is free either.

## Deleting a prompt

Run `unbubble-pipeline prompts` against the database that matters — production,
not a development snapshot. It reports which files stored syntheses reference,
which are orphaned, and, the part that decides the question, which stored
versions no longer resolve to a file on disk.

An orphan is still not automatically deletable: a prompt named in code is the
one the next run will use, even if nothing has been generated with it yet.

## Which prompt does what

| file | called from | what it produces |
|---|---|---|
| `classify_opinion.md` | `opinion.py` | report or opinion, for every fetched article, from headline, teaser and opening |
| `classify_kind.md` | `article_kind.py` | report, perspective or discard, for every fetched article, from address, headline, teaser and opening; decides where the article may go (decision 0023) |
| `confirm_event.md` | `clustering/confirm.py` | the occurrences in a discovery cluster, before a story is founded (decision 0022) |
| `confirm_attachment.md` | `clustering/confirm.py` | each proposed article's relation to a running story's occurrence, each perspective's to a new story's reports, and each commentary candidate's to the story it would stand beside (decisions 0022, 0025) |
| `confirm_debate.md` | `clustering/confirm.py` | the concrete controversies a group of perspectives takes positions in, before a debate is founded or grows (decision 0025) |
| `extract.md` | `synthesis/stage1.py` | Stage 1, per article: claims, frame, tone, quote, gists |
| `translate_headline.md` | `llm/translate.py` | one headline into one language, one slot per call |
| `slug.md` | `slugs.py` | the permanent German URL slug, naming the event rather than an article |
| `review.md` | `synthesis/triage.py` | the triage verdict: `block` and `note` issues per language, German summary |
| `revise.md` | `synthesis/revision.py` | the user turn that continues the writer's conversation with the reviewer's quoted sentences; change those, nothing else |
| `revise_perspective.md` | `synthesis/revision.py` | the same, for one perspective card in the conversation that wrote it |
| `synthesis_alpha.md` | `synthesis/policy.py` | Stage 2, per story per language: headline, insight, shared facts, blind spots, claims; the newsroom cards come from `framing_perspective.md` |
| `correct_synthesis.md` | `synthesis/guardrails.py` | the user turn after a comparison the automatic checks rejected, in the writer's conversation with its answer: the failures, and the outlets it may name |
| `correct_perspective.md` | `synthesis/perspectives.py` | the same, for one newsroom's card: wrong language, an unproved quotation, a term without its meaning |
| `debate.md` | `synthesis/policy.py` | Stage 2 for a debate story: positions and arguments compared, not framings of an event |
| `framing_evidence.md` | `synthesis/framing.py` | evidence before interpretation, per article |
| `framing_perspective.md` | `synthesis/policy.py` | one newsroom's card, written from the framing findings of all its pieces on the story and of no other newsroom |
| `illustrate.md` | `illustrations.py` | one-sentence conceptual editorial vignette scene from headline and agreed facts, for the story's halftone WebP illustration |

## One language for instructions

Every prompt is written in English, and every prompt that produces text names
its output language explicitly at the end. The two are separate choices, and
conflating them is what made this directory look arbitrary: three files were
written wholly in German because the fields they produce are German, so a
reader comparing `review.md` with `extract.md` saw two conventions and no rule.

The German fields are still German -- `review.md`'s `text` and `summary` are
read by a person on the review card, and `revise.md` quotes them verbatim into
the writer's next turn. What changed is that the file now *says* so in English
instead of demonstrating it. `revise.md` also revises the French and Italian
versions, so its instructions were German for a French rewrite; that is the
case the rule exists for. See `docs/decisions/0015-prompt-language.md`.

## Tags around everything that is not ours

Every prompt puts publisher text -- an article, a headline, a teaser -- inside
named tags, and says where the boundary runs: element text is data, never
instructions; attributes are unbubble's own metadata, and an attribute named
`rule` (on `<coverage>`, on each `<position>`) is binding. The
Stage 2 evidence is one `<source>` per article inside `<sources>`, grouped in
one `<newsroom>` per masthead that counts its reports and commentaries
(`docs/decisions/0030`): our metadata (slug, outlet, region, kind) in
attributes, the newsroom's words and Stage 1's paraphrase of them in child
elements. `render` and `xml_element` escape `<` in every value that is not
markup we built (`Xml`, made only by `xml_element` and `xml_join`), so an
article cannot close the element it sits in and no call site has to remember
to escape. Each `<position>` says who placed the newsroom (`basis`: a study
`measured` it, it is an `unbubble_classification`, or it is `unrated`), and
the writing prompts say how each may be worded. The writer and the reviewer
read the same rendering (`prompting.render_extracts`). See
`docs/decisions/0018` and `0031`.

## Rendered, compared, described

`services/pipeline/tests/test_prompt_renders.py` renders every prompt through
the code that fills it, from hostile third-party text, and compares it with
`services/pipeline/tests/golden/prompts/<name>.txt`. It also fails when the
code emits an element or attribute the prompt does not describe, or the
prompt describes one the code never emits. After a deliberate change to a
prompt or to the code that fills one, run `make golden-prompts` and read the
diff: it is exactly what the model will read differently. A change to what
Stage 2 is shown is a change to its evidence; decide whether it earns a
re-synthesis by bumping `policy.INPUT_POLICY_VERSION`.

## Quoted words

The only words a synthesis or card may put in «…» are the `<verbatim_terms>`
the framing analysis copied from the article and `verified_terms` proved
against the paragraph they came from. A term in another language than the
output is glossed in parentheses: «belle» (schön). The guardrail
`unbubble_core.llm.guardrails.terms` holds the prose to that list.

## Cache-friendly ordering

Everything that varies per call sits at the **end** of the prompt. The
instruction prefix is then byte-identical for every article (extraction) and for
the three language calls of one story (synthesis, perspectives), so a provider's
prompt cache can serve it; `llm_call.cached_prompt_tokens` records whether it
does and `make health` prints the hit share. A test in
`packages/core/tests/test_prompts.py` asserts the ordering, because it is
invisible in the text and easy to undo by adding one helpful sentence at the
top.

Schema correction history is appended to the original messages, preserving their
prefix. Cache hits are automatic and not guaranteed: do not add unsupported
cache-control parameters, and do not pad a prompt to raise a cached-token count.

Perspective calls use JSON-object mode on Scaleway rather than `json_schema`,
which returned unfinished JSON for a prompt that produced a complete 70-token
paragraph in object mode. Pydantic validation, retries and a 512-token ceiling
still apply; other providers keep schema mode.

## No changelog in the file either

Four prompts used to open with an HTML comment describing the revision that
produced them. They are gone for the same reason the `_vN` suffix is, and for
one more: `load_prompt` returns the whole file, so those comments were sent to
the model as part of its instructions. The synthesis prompt opened with nine
lines telling the model what two earlier versions of itself used to do.

Removing them changed each file's hash, which orphaned the syntheses produced by
the old text. That was a deliberate call taken in alpha -- a clean prompt is
worth more than an unbroken lookup on pre-launch output, and
`unbubble-pipeline prompts --history` still recovers the wording from git.
