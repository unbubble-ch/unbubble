# Reader-facing register slips — 4 October 2026

## What it settled

The prompts already forbid five kinds of sentence, and the published texts carry
them anyway: a sentence check (`unbubble_core.llm.guardrails.voice`) now flags
them in the insight and the perspective cards, and the triage files each flag as
a block on that one sentence, so the existing revision step rewrites it in the
writer's own conversation. Under the rules as shipped (owner's decisions of the
same day, below) it flagged 859 of 11,217 unique sentences on 3,262 unique
published texts. Of 147 flags read by hand against the final rules, 146 were
true positives. On 14 live revisions, 12 removed the slip without adding a new
one.

**Owner's decisions, 2026-10-04, after the first measurement:**

1. A pair is not a count, by one rule in all three languages: «beide»,
   «zwei», «2», «les deux», «deux», «entrambi», «due» before a piece or
   newsroom noun are all allowed. Numbers from three up, in words or digits,
   are flagged. (An intermediate version allowed only «beide» and «entrambi»
   and kept «les deux textes» as a count; the owner made it one rule the same
   day.)
2. Scope phrases are flagged only in newsroom cards. In «Was auffällt» they
   honestly bound a comparison, and the insight has no source entry of its own
   that would say it instead; `prompts/revise.md` does not ask the insight's
   writer to drop them.

The first-pass numbers are kept below for the record.

Nothing re-versions Stage 2: the check runs in triage, and the two revision
prompts it edits are not part of `STAGE2_PROMPTS`. Stories published before the
deploy keep their text until their next ordinary re-synthesis.

## Method

**Corpus.** Every `synthesis` row on prod with `status = 'published'` and
`created_at > 2026-10-03 21:35 UTC`: 1,168 rows (de 453, fr 367, it 348) across
155 stories, dumped read-only. A story revised after publication has the same
untouched card in several rows, so texts and sentences were deduplicated on
(language, text): 750 insights and 2,512 cards, 3,725 and 7,492 unique
sentences.

**Check.** Sentences split with `SENTENCE_END`, quoted spans and the gloss that
follows them blanked, then one flag per sentence, in this order: a word repeated
across an opening quotation mark, judging words, English words, a number
governing a piece or newsroom noun, analysis-scope phrases. Each language has its
own lists, written natively.

**Reading.** Flags were read by me against the rule each class stands for (the
prompt text it enforces), not against the check's own output. All flags were
read where a class had fewer than 60; for counting and scope, two random
samples of 40 to 50 with different seeds. A first scope sample of 45, read
before tuning, found the four false positives the table below lists; the 80
counted here were read after.

**Revision.** 14 flagged sentences, one per (class, language, field) shape, run
through `revision._revise_card` / `_revise_body` with DeepSeek v4 flash via
OpenRouter (local `.env`), on the drafts' own `input_snapshot` from prod. For the
insight cases the coverage block was rebuilt from the snapshot, because the dump
carries no article rows. One objection per call; the pipeline sends every flag of
a text together.

## Results

### Flags per class, as shipped

| class | flagged sentences | de / fr / it | insight / card | read | true | false |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| judging | 16 | 3 / 12 / 1 | 14 / 2 | 16 (all) | 16 | 0 |
| english | 45 | 41 / 0 / 4 | 36 / 9 | 45 (all) | 45 | 0 |
| counting (three and up) | 331 | 103 / 140 / 88 | 317 / 14 | 40 | 40 | 0 |
| doubled word | 6 | 2 / 4 / 0 | 1 / 5 | 6 (all) | 6 | 0 |
| scope (cards only) | 461 | 133 / 169 / 159 | 0 / 461 | 40 | 39 | 1 |
| **all** | **859** of 11,217 | | | **147** | **146** | **1** |

The counting sample was drawn fresh under these rules; the scope sample under
the intermediate rules, when the class had 444 flags. The 17 added since are
card sentences whose pair («Les deux textes sont des aperçus publics») no
longer counts, so the scope remark in them is now the flag. The one false
positive: «chi legge solo il titolo» (a reader who only sees the headline, not
our reading).

At the text level 770 of 3,262 texts (24%) carry at least one flag: 291 of 750
insights (39%) and 479 of 2,512 cards (19%). At the synthesis level 967 of
1,168 rows (83%) and 150 of 155 stories carry one, so most stories still go
through at least one revision round on their next synthesis. Counting is now
almost entirely an insight matter (317 of 331): «Les trois rédactions …», «Alle
drei Berichte …», «Tutte e tre le testate …». Cards count from three up only
14 times.

| rules | flagged sentences | counting | texts flagged | syntheses | stories |
| --- | ---: | ---: | ---: | ---: | ---: |
| first pass | 1,475 | 811 | 1,175 (36%) | 1,101 | 154 |
| «beide»/«entrambi» allowed, scope in cards | 1,111 | 600 | 960 (29%) | 1,037 | 154 |
| **any pair allowed, scope in cards (shipped)** | **859** | **331** | **770 (24%)** | **967** | **150** |

The Stage 2 prompts (`synthesis_alpha.md`, `framing_perspective.md`,
`debate.md`) say «never count pieces in prose» and give «zwei Berichte und ein
Kommentar» as an example of wrong, which the check now allows. That mismatch is
deliberate for now: editing those files re-versions Stage 2 and triggers a full
re-synthesis, so aligning their wording with the pair rule is a follow-up for
the next change to them.

### First pass, before the owner's decisions

| class | flagged sentences | de / fr / it | insight / card | read | true | false |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| judging | 16 | 3 / 12 / 1 | 14 / 2 | 16 (all) | 16 | 0 |
| english | 45 | 41 / 0 / 4 | 36 / 9 | 45 (all) | 45 | 0 |
| counting | 811 | 299 / 301 / 211 | 484 / 327 | 90 | 89 | 1 |
| doubled word | 6 | 2 / 4 / 0 | 1 / 5 | 6 (all) | 6 | 0 |
| scope | 597 | 171 / 219 / 207 | 170 / 427 | 80 | 80 | 0 |
| **all** | **1,475** of 11,217 | | | **237** | **236** | **1** |

The one remaining false positive: «l'avocat des trois rédactions» in a story
about three US networks, where the newsrooms are the subject, not ours.

At the text level 1,175 of 3,262 texts (36%) carry at least one flag: 483 of 750
insights and 692 of 2,512 cards. At the synthesis level 1,101 of 1,168 rows and
154 of 155 stories carry one. Almost every story will therefore go through at
least one revision round on its next synthesis.

### What tuning removed

The first lists produced 24 judging and 56 English flags with these false
positives, all removed:

| word | why it was wrong | fix |
| --- | --- | --- |
| «trompeur», «trompeuse» (fr) | the gloss of a quoted term: «trügerisch» (trompeur) | glosses after a quote are blanked; the word dropped |
| «biaisée», «parteiisch», «di parte» | a quoted speaker's verdict, or "partisan claim" of an actor | dropped |
| «complaisance» (fr) | a commentary's argument about Switzerland | dropped |
| «senza toni allarmistici» | the absence of a verdict | a negation within two words exempts it |
| «committente», «committenza» (it) | Italian for the client of a survey | only «commit», «committen» and inflections |
| «Report» (de) | «Digital Defense Report» of Microsoft | dropped for German |
| «extrait de casier judiciaire», «extrait de document» | subject matter | «extrait» / «estratto» / «Auszüge» not followed by «de» / «di» / «aus» |
| «le titre et l'amorce les présentent» | describes the article's structure | «amorce» only in «que (le titre et) l'amorce» |
| «eine Vorschau auf die Rückkehr» | a kind of article | «Vorschau» not followed by «auf» |

Candidate judging words read and left out because the corpus used them for
actors or as description rather than verdict: «einseitig» (also "unilateral"),
«polémique» (also "the controversy"), «militant», «accusateur» (the noun is
"accuser"), «populistisch», «drastisch», «dramatise», «unkritisch»,
«irreführend», «fuorviante». Added after the read because they were verdicts
every time: «hämisch», «moralisateur», «sans distance» (the last is the prompt's
own example).

### Where the volume sits

- In the first pass counting was 55% of all flags, and «beide», «entrambi» or
  «les deux» governed 374 of its 811; with «zwei», «deux», «due» and «2» the
  pairs were 480. Decision 1 removed all of them.
- Scope phrases in cards are mostly whole sentences that exist only to disclaim
  («Trattandosi di un'anteprima pubblica, solo titolo e apertura sono
  valutabili.»), which `revise_perspective.md` asks to delete, or a trailing «in
  der Vorschau» on an observation. The 170 in insights were mostly the second
  kind, which is what decision 2 keeps.

### Live revisions (DeepSeek v4 flash)

Run on the first-pass rules. Four of the 14 would not be flagged as shipped:
the three counting cards (a pair each: «beiden Artikeln», «deux articles»,
«Entrambi i testi», the last now flagged for scope only) and the Italian
insight «… nel suo estratto …» (scope in an insight). The new «I due
contributi» in one revision is no longer a slip.

| class | lang | field | kept | after |
| --- | --- | --- | --- | --- |
| judging | de | insight | yes | clean |
| judging | fr | card | yes | clean |
| english | de | card | yes | clean |
| english | de | insight | **no** (overreach) | original stands |
| counting | de | card | yes | clean |
| counting | fr | card | yes | clean |
| counting | it | card | yes | **new count** («I due contributi») |
| counting | fr | insight | yes | clean |
| doubled | fr | card | yes | clean |
| doubled | de | card | yes | clean |
| scope | it | card | yes | clean |
| scope | fr | card | yes | clean |
| scope | de | card | yes | clean |
| scope | it | insight | yes | clean |

Before and after, verbatim:

- judging, de insight: «Blick Romandie bleibt in seinen Teasern knapp und
  alarmistisch, ohne Quellen zu nennen.» → «Blick Romandie bleibt in seinen
  Teasern knapp und nennt keine Quellen.»
- judging, fr card: «Le texte affirme par ailleurs comme un fait, sans distance,
  que Jair Bolsonaro a planifié et dirigé la tentative de coup d'État de janvier
  2023.» → «Le texte présente également comme un fait établi que Jair Bolsonaro a
  planifié et dirigé la tentative de coup d'État de janvier 2023, sans attribuer
  cette affirmation à une source.»
- english, de card: «Daneben stehen nüchterne Service-Stücke: eines rechnet …» →
  «Daneben stehen nüchterne Service-Artikel: einer rechnet …»
- counting, de card: «… gibt ihm in beiden Artikeln den breiten Raum …» → «… gibt
  ihm in den Beiträgen den breiten Raum …»
- counting, fr insight: «Les trois rédactions qui couvrent l'événement — Blick
  Romandie, RTS Info et le Corriere del Ticino — le racontent presque de la même
  manière …» → «Blick Romandie, RTS Info et le Corriere del Ticino racontent
  l'événement presque de la même manière …»
- counting, it card: «Entrambi i testi sono anteprime: il primo si limita …» → «I
  due contributi sono anteprime: il reportage si limita …» (still a count and a
  scope remark; the next round flags it again)
- doubled, fr card: «parlant d'un « un mirage »» → «parlant d'un « mirage »»
- doubled, de card: «unnötige «unnötige Fahrten» zu vermeiden» → ««unnötige
  Fahrten» zu vermeiden»
- scope, it card: «Nell'anteprima l'unica voce citata è quella della
  parlamentare, riportata in discorso indiretto, senza oppositori né
  rappresentanti delle comunità religiose.» → «L'unica voce citata è quella della
  parlamentare, riportata in discorso indiretto.» The absence claim went with
  the scope remark, which is what the objection asks for: it was only true of
  the preview.
- scope, de card: «… eine Stimme oder Reaktion der Swiss kommt in der Vorschau
  nicht vor.» → the clause deleted, for the same reason.
- scope, it insight: «… si limita nel suo estratto ad aprire con lo slogan …» →
  «… apre con lo slogan …»

The overreach was an insight with five «Stücke» sentences of which one was
objected to; the model fixed all five, `within_contract` counted four
unrequested changes and kept the original. The pipeline objects to all five at
once, which is the case the contract allows.

## What it does not show

- One reader, one day of output, one model. The read samples under the shipped
  rules are 40 each for counting and scope (12% and 9% of their flags); about 1
  in 80 false is what was seen, not a bound.
- No recall measurement. The lists catch the words seen in this corpus and the
  owner's sample; a judging adjective nobody has listed passes. The LLM reviewer
  still reads every text for the rest.
- The live revisions ran one objection at a time, so they say nothing about the
  rate of collateral changes when a card carries three flags.
- Cost was not measured live. Upper bound from prod's `llm_call` over the
  preceding 7 days: a body revision costs about $0.0018, a card revision $0.0002,
  a re-review $0.0017; two rounds on a three-language story with flags in every
  insight and two cards each is under $0.02.

## Reproducing it

Dump (read-only, prod):

```sql
select json_build_object('id', s.id, 'story', st.slug, 'language', s.language,
  'insight', s.sections->'insight', 'perspectives', s.sections->'perspectives')::text
from synthesis s join story st on st.id = s.story_id
where s.created_at > '2026-10-03 21:35+00' and s.status = 'published';
```

Then, per line, `voice_slips(text, language)` over the insight and each card's
`text`, deduplicated on (language, sentence). The test file
`packages/core/tests/test_voice_slips.py` carries the sentences the lists were
tuned on, as positives and negatives.
