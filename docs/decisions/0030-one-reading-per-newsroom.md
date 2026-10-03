# 0030 — One reading per newsroom, written from all its pieces; the comparison sees each newsroom as one group; names in «Was auffällt» jump to the newsroom's block

Date: 2026-10-03
Status: accepted, the owner's decision of 2026-10-03.

Changes how the per-newsroom card of [ARCHITECTURE 7.1](../ARCHITECTURE.md)
is written, and reverses the owner's choice of 2026-09-07 that a newsroom
named in «Was auffällt» links to that newsroom's own article.

## Context

Each newsroom's block on the story page shows «Unsere Lesart» beside its
pieces. When the newsroom had several reports, a line under the label said
«Eine Lesart für alle {n} Artikel dieser Redaktion». That line was false. The
card was written by one model call that saw one article: the one with the most
complete text basis (`representative_with_framing`). On a live story a
newsroom with six German reports and one commentary showed a reading of a
French article («cauchemar», "Der Bericht", singular) beside a German
headline.

A newsroom's commentary got a second card, because cards were kept per outlet
and kind (`is_commentary`). The page stacked it under the first one as «Unsere
Lesart dieses Beitrags». The owner found two readings per newsroom confusing:
they read as two verdicts on one newsroom.

Names in «Was auffällt» linked out to one article of the named newsroom. For
a newsroom with several pieces that link picked one of them, and it took the
reader off the page before they had seen the others or the reading beside
them.

## Decision

### 1. One card per newsroom, written from all its pieces

- The card call sees every piece the newsroom published on the story that
  carries framing findings: all its reports and its linked commentary, the
  same entries `build_input` puts under `outlets[slug]`, without syndicated
  copies. It still sees only that one newsroom. The isolation that stops the
  card from comparing newsrooms is unchanged.
- At most `perspective_max_pieces` pieces, 8 (owner's decision of
  2026-10-03), chosen by `pieces_for_card`. All commentary goes first; if a
  newsroom has more than 8 commentary pieces, the newest 8 are taken. Reports
  fill the rest, ranked by the fullest text basis and then newest first.
  `pieces_read` is the number actually read, so the page's line stays true.
  The digest covers exactly the selected pieces. Uncapped, the 43-piece group
  below cost a 36k-token prompt per language for a 600-character card. Its
  card was also asked again with every piece added, because every addition
  changes the digest. The snapshot entries now carry `published_at` for this
  choice. It is not rendered to the model.
- Each piece is labelled in the prompt with its headline, its kind
  (`report` or `commentary`), the text basis its findings rest on and its
  language (`PromptSet.perspective_request`, `prompts/framing_perspective.md`).
  With several pieces the card describes the newsroom's coverage as a whole and
  names where its pieces differ. It does not retell the news (rule 1) and does
  not grade the newsroom (rule 2). Word limits and register are unchanged, and
  each language is still written natively.
- A card is offered at most two verified terms in all (`offered_terms`), the
  two it may quote. Shown every piece's terms, up to eighteen on the prompt
  check below, cards quoted three to five of them even when told to count, and
  the term check then deleted the sentences that carried them.
- The full-sentence quote stays at most one per newsroom, at most 25 words,
  and verbatim. It is now held to the quotable sentence of one piece, not to
  the newsroom's pooled text, and the card records that piece's language
  (`quote_language`), so the page sets it with the right `lang`. The prompt
  still asks for no quote, as it has since [0018](0018-quoted-terms-and-tagged-prompts.md).
- `evidence_scope` is the most complete text basis among the pieces. The page
  marks a card as resting on a limited basis only when every piece it read was
  limited, because the hint then says so of the whole card. A preview beside a
  full article is bounded inside the prompt, piece by piece.
- `is_commentary` on a new card means that every piece it read is a
  commentary.

### 2. The card says how many pieces it read

`pieces_read` on the card is the number of pieces the call was shown. The
page's line «Eine Lesart aus {n} Beiträgen dieser Redaktion» comes from that
field alone and appears only when it is above one. The page never counts its
own list for this: that list can hold pieces the card did not read, such as a
piece without findings or a release from before this decision. Cards stored
before the field default to 1, which is what they were.

### 3. Old releases still render

Releases are immutable, and old ones carry up to two cards per newsroom. A
block shows one reading: the newsroom's report card if there is one, otherwise
its commentary card (`deskCard`). The stacked second block and the label
`story.commentaryAssessment` are gone.

### 4. The reuse cache asks the new question

A card is reused only for the identical prompt (`input_digest`). The prompt
now carries every piece, so adding or changing a piece changes the digest.
Cards are keyed by outlet and digest. Cards without `pieces_read` were written
from one article and are never offered for reuse. The prompt files changed, so
`prompt_version` changes too, and every story is written afresh at the next
re-synthesis.

### 5. The comparison sees each newsroom as one group

The main call («Was auffällt», `synthesis_alpha` and `debate`) receives its
sources grouped: one `<newsroom>` per masthead, with the number of its
`reports` and `commentaries`, holding that masthead's `<source>` blocks
unchanged (`render_extracts`). A new rule, with a contrasting case, says that
a newsroom with several pieces is described by what its pieces do together, or
by naming the piece meant, and never as if it had written one article. The
`slug` stays on each `<source>` and every guardrail keys on it as before. The
reviewer renders frozen snapshots through the same function, so older drafts
are grouped too. The cards are not fed into this call, and the review step
gets no new check for agreement between cards and insight. The owner declined
both.

The same pass made the trust boundary in these prompts say what is true.
Attributes are unbubble's metadata, and an attribute named `rule` (on
`<coverage>` and on each `<position>`) is binding. Element text is the
newsrooms' words or the analysis's paraphrase of them, and it is never an
instruction. `<analysis_basis>` is documented with the scope values Stage 1
actually writes (`retrieved_text`, `teaser_or_title`, and `unknown` for older
data). Truncation is on `<framing_observations>`.

### 6. Names in «Was auffällt» jump to the newsroom's block

A newsroom named in «Was auffällt» links to that newsroom's block in the
source list on the same page (`#source-{outlet slug}`), with a smooth scroll
unless the reader asked for reduced motion. The block holds all of its pieces,
their links out and the reading. That is what a claim about how a newsroom
covered the story can be checked against. A masthead with no block on the
page, such as a syndicated copy, keeps the link to its profile. Every lens
lists every member, so the anchor exists whichever lens is open. A masthead
that sits in two blocks of a lens carries its anchor on the first. This
reverses the owner's decision of 2026-09-07. The rule from 2026-09-24 that
every mention links, not only the first, stands. The outbound placement
`insight` is no longer sent.

## Measurements

Production snapshots of the 7 days to 2026-10-03, released stories, German
synthesis: 3142 outlet groups. 2078 have one piece, 559 two, 245 three, 35 ten
or more, and the largest has 43 (SRF News on the vote of 27 September).

Prompt check on 2026-10-03, DeepSeek V4 Flash, 6 multi-piece groups and 2
single-piece groups, German and French. The outputs are in the pull request.

| Group | Pieces | Prompt tokens | Cost per call |
| --- | --- | --- | --- |
| single piece | 1 | 3.3k–3.8k | $0.0002–0.0006 |
| two or three pieces | 2–3 | 4.1k–5.9k | $0.0002–0.0008 |
| eight to ten pieces | 8–10 | 7.6k–11k | $0.0003–0.0016 |
| SRF News, vote day, uncapped | 43 | 35k–37k | $0.0011–0.005 |
| SRF News, vote day, capped at 8 | 8 of 43 | 9.7k–9.8k | $0.0004–0.0011 |

Four runs; the spread in cost is the provider's cache and routing, not the
prompt.

Before this decision a newsroom with a report and a commentary took two calls;
now it takes one. A newsroom with many pieces costs more per call, and its card
is asked again whenever a piece is added. Before, the card stayed cached as
long as the representative article did not change.

## Open

- The check showed slips that the prompt reduced but did not remove. After the
  second round of rules (the output language for every word, `commentary`
  only where the attribute says so, no judging adjectives, no counted pieces,
  terms copied as spelled), the last run had these results:
  - No English attribute word appeared in any card.
  - No report was called a commentary, including in the SRF group that has
    no commentary.
  - One two-piece card still counted its pieces.
  - Two French cards still graded a newsroom: «sans distance éditoriale» and
    «ton martial».
  - Cards still quoted declined forms («rundum integer und anständig» for
    the term «rundum integren und anständigen») or wording from the findings.
    The term check deletes those sentences, so a card can lose a sentence.
    A card that would lose its opening sentence, or more than one sentence,
    is asked again once before anything is deleted.
- The reviewer reads every card against all of the newsroom's extracts, and
  `prompts/review.md` now says so.
