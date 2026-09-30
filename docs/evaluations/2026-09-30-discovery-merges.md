# Why discovery merges unrelated events — 30 September 2026

## What it settled

About a third of published stories were founded on a cluster that joins two
or more different events: 32.5 % of 1,132 published founding clusters, with a
95 % interval of 24 to 41 %. That is about 368 stories, and 10 of the 31
event stories on today's front page. The cause is the model and its input,
not the threshold or the algorithm. On a headline and a teaser, the
cross-encoder scores two occurrences of the same kind (explosives and
evacuations, a death in the mountains, a municipal credit vote) as the same
event often enough that no cut and no linkage rule separates them without
also splitting a quarter or more of the genuine stories. Two things amplify
it:

- average linkage at 0.90 admits a third member on one moderate edge;
- the three-newsroom gate selects exactly the clusters a stray lifted over
  it. In 24 of the 32 mixed clusters, the majority event alone did not reach
  three newsrooms.

A language-model check reads the whole cluster before a story is founded. It
separated 28 of 32 mixed clusters with the prompt that ships (30 of 32 in the
first run, which did not reproduce; see *Re-run under the prompt that ships*),
split 1 of 56 genuine ones and 1 of 31
genuine cross-language ones, at about $0.0001 a call. It is implemented
behind settings that are off by default, and
[decision 0022](../decisions/0022-confirm-membership.md) proposes switching
it on. The thresholds stay as they are.

**The labels were made by the agent that ran the analysis, not by a human.**
They were assigned from headlines and teasers, blind to scores and stratum.
They are in
[`2026-09-30-discovery-merges-labels.csv`](2026-09-30-discovery-merges-labels.csv)
and
[`2026-09-30-discovery-merges-attachments.csv`](2026-09-30-discovery-merges-attachments.csv),
with a reason on every row, for the owner to spot-check. A language model
graded against a language model's labels shares its blind spots, so the
agreement figures for the model checks are an upper bound until a person has
read a sample.

## Method

- **Corpus.** A production copy synced on 2026-09-30 at 11:17 UTC
  (`make sync-prod-db ARGS="--with-vectors"`): 23,782 articles and 874,424
  cached `pair_score` rows (`BAAI/bge-reranker-v2-m3`, title plus teaser,
  covering 2026-09-07 onwards).
- **Population.** Every published event story, 1,159, of which 1,132 have two
  or more founders: 763 created since decision 0011 (2026-09-15) and 369
  before it.
- **Founding cluster.** `cluster_member` is rebuilt every run, so the
  discovery cluster itself is not kept. The founders are the members sharing
  the story's earliest `story_article.added_at`, one per syndication group.
  Replaying the production rule (average linkage, cut 0.90) on each founding
  set reproduces it as one cluster in 1,121 of 1,132 cases. The remaining 11
  are fragments that `cluster_attaches` joined in the same transaction.
- **Missing scores.** 698 founder pairs had no cached score. Those involving
  Le Temps (353 incidences) lost their rows when `ops dedupe-articles`
  folded duplicate Le Temps articles (#41), and were rescored on the local
  TEI reranker. The rest were never retrieval candidates and count as 0, as
  they did in production. The local reranker agrees with the cache to a
  median of 0.001 (5 of 200 pairs flip at 0.15, because production only
  confirms the reverse direction above the threshold).
- **Sample.** Stratified at random (seed 20260930). "Suspect" means an
  articulation point splits the ≥ 0.15 graph into two groups of two or more,
  or there is a publication gap over 24 h, or the final merge's mean score is
  under 0.15. That gives 636 suspect and 496 clean clusters, sampled 55 and
  45, and rates are reweighted by stratum.
- **Labels.** Each founding cluster was labelled `one event`, `mixed events`
  or `one event + related follow-up`, and each mixed cluster's members were
  assigned to occurrences. The owner's final membership rule (below) came
  after the first pass, so the 12 follow-up clusters were relabelled under
  it: 6 stay one occurrence, 6 hold a second occurrence that the rule would
  make its own, related story (`mixed_new`).
- **Replay.** Every rule was applied to each founding cluster's cached score
  matrix. A part is published if it keeps as many newsrooms as the gate
  required, capped at three. Outcomes: a mixed cluster is *fixed* if every
  published part is one occurrence, or *dropped* if no part passes; a genuine
  cluster is *split*, *lost* if no part passes, or split *across languages*.
  The last columns apply the rule to all 1,132 clusters.
- **Model checks.** DeepSeek V4 Flash (`deepseek-flash`, production's
  extraction model), temperature 0, JSON object mode, validated with Pydantic,
  one retry on a rule violation. Prompt files are `prompts/confirm_event.md`
  and `prompts/confirm_attachment.md`. The model calls totalled 188, costing
  $0.05.

## Results

### The mechanism

| labelled founder pairs | n | ≥ 0.15 | ≥ 0.50 | mean |
|---|---:|---:|---:|---:|
| cross-event, inside mixed clusters | 144 | 0.38 | 0.14 | 0.19 |
| within one event, inside mixed clusters | 97 | 0.97 | 0.90 | 0.87 |
| one-event clusters | 294 | 0.86 | 0.69 | 0.69 |

Most mixed clusters are small. A two-article event is joined by one article
about another event, through a single cross pair scoring 0.2 to 0.6. With
three members and a cut of 0.90, one pair at 0.2 and one at 0.0 average to
0.10, which is enough. Fairford is the high-scoring end of the same thing: a
Blick report on evacuated houses near RAF Fairford scored 0.93 and 0.85
against two reports of an explosives find at Eptingen BL.

- **Time.** The median founding span is 84 h for mixed clusters and 12 h for
  genuine ones. After decision 0011, discovery clusters only what tracking
  did not claim, so sub-gate leftovers wait in the seven-day pool until a
  same-kind event arrives. The mixed share is 25 of 67 sampled clusters
  founded after 2026-09-15, against 7 of 33 before.
- **What the bridges are.** Same-kind vocabulary: deaths, fires, crashes,
  credit votes, explosives, mayors retiring, Trump items. Also digest and
  ticker pages (NZZ «KURZMELDUNGEN», SRF session tickers, NZZ live tickers),
  boilerplate teasers (two Weltwoche interviews whose teaser is the comment
  policy), and essays next to a report on the subject. It is rarely the same
  outlet.
- **Input.** Adding the first 1,500 body characters raises the cross-event
  scores from 0.44 to 0.67 at ≥ 0.15 (mean 0.21 → 0.55). This was measured
  on 42 clusters whose every founder still has a body, 627 pairs, local TEI.
  Bodies of same-kind reports share police-release and agency phrasing.

### `rerank_threshold` against the labels

| τ | same-event pairs kept | cross-event pairs passing |
|---|---:|---:|
| 0.05 | 0.90 | 0.49 |
| 0.10 | 0.87 | 0.41 |
| **0.15** | **0.84** | **0.38** |
| 0.20 | 0.81 | 0.34 |
| 0.30 | 0.76 | 0.26 |
| 0.50 | 0.66 | 0.14 |
| 0.90 | 0.49 | 0.03 |

There is no plateau. Every step up trades same-event pairs for cross-event
pairs at a roughly constant rate. The 72-pair tuning set could not see this:
these pairs are the hard ones, drawn from inside published clusters.

### Alternatives

Scores are on 32 mixed, 56 genuine and 12 follow-up labelled clusters.
"Fixed" includes dropped, and "w" is the rate reweighted to the population.
The last two columns cover all 1,132 published founding clusters (the
baseline publishes 1,126 stories).

| rule | mixed fixed (w) | of which dropped | genuine split (w) | genuine lost | follow-up split | stories | clusters losing a language or the story |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline: average 0.90 | 2 (6 %) | 2 | 0 (0 %) | 0 | 0 | 1126 | 4 |
| average 0.85 | 12 (38 %) | 10 | 6 (11 %) | 2 | 5 | 971 | 105 |
| average 0.80 | 20 (63 %) | 15 | 9 (16 %) | 4 | 8 | 887 | 162 |
| average 0.75 | 25 (78 %) | 19 | 13 (24 %) | 7 | 12 | 803 | 214 |
| average 0.70 | 28 (88 %) | 21 | 15 (27 %) | 10 | 12 | 746 | 255 |
| average 0.60 | 30 (94 %) | 22 | 19 (34 %) | 13 | 12 | 649 | 317 |
| complete 0.90 | 29 (91 %) | 20 | 18 (32 %) | 11 | 8 | 728 | 297 |
| components at τ 0.30 | 11 (34 %) | 10 | 6 (11 %) | 3 | 5 | 938 | 101 |
| components at τ 0.50 | 21 (66 %) | 18 | 14 (25 %) | 9 | 11 | 767 | 205 |
| k-edge: τ 0.15, half of cross pairs | 9 (28 %) | 8 | 6 (11 %) | 2 | 4 | 1030 | 109 |
| k-edge: τ 0.15, two thirds | 27 (85 %) | 26 | 19 (34 %) | 14 | 12 | 642 | 340 |
| articulation split at τ 0.15 | 27 (85 %) | 22 | 16 (29 %) | 13 | 10 | 718 | 273 |
| two cross edges ≥ 0.15 per merge | 23 (72 %) | 20 | 13 (23 %) | 10 | 8 | 774 | 233 |
| split at publication gaps > 24 h | 23 (72 %) | 18 | 11 (20 %) | 8 | 8 | 709 | 239 |
| same-language place veto (spaCy LOC/GPE) | 13 (41 %) | 13 | 11 (20 %) | 10 | 4 | 916 | 56 |
| gap > 24 h + average 0.80 | 30 (94 %) | 22 | 18 (33 %) | 11 | 11 | 629 | 300 |
| body text as reranker input, average 0.80 (42 clusters) | 2 of 14 | | 0 of 27 | | | | |
| **model check A (DeepSeek V4 Flash)** | **30 (94 %)** | 20 | **1 (2 %)** | 1 | 2 | ≈ 860 est. | 1 of 31 cross-language genuine |

The model row's story count is estimated from the sample weights, not
replayed on all 1,132: about 230 mixed stories whose majority event lacked
three newsrooms, plus about 35 genuine or follow-up stories, would not have
been published. The place veto fails because one incident names different
places in different reports (Susch and Zernez; Brig and the Nessultal).

Qwen3-Reranker as a second opinion was dropped by the owner before it was
measured.

### Check A under the owner's final membership rule

The final rule: an article is the same occurrence if it reports it, or
reacts to it directly in the same news cycle, at most about 48 h later. A
new occurrence on the subject becomes its own story with a `related` link;
commentary is linked; a different occurrence is refused.

- With the final prompt, 11 of 12 follow-up clusters and 4 of 4 cross-language
  genuine clusters stay whole.
- But the 6 clusters the rule would split into related stories stay whole
  too. Check A reliably separates *different occurrences of the same kind*,
  which is the harm. It does not enforce the 48-hour boundary inside a
  cluster, so two related occurrences on one subject can still found one
  story.
- Under the intermediate prompt, which used a "development" relation, all 12
  mixed clusters most at risk of being read as developments stayed split.

### Check B, tracking attachments

The model checked 112 candidates proposed for 8 stories and the 2
split-duplicate families, against the final four relations (one call per
story).

| agent label ↓ / model → | same_event | new_event | commentary | different_event |
|---|---:|---:|---:|---:|
| same_event (34) | 26 | 6 | 2 | 0 |
| new_event (10) | 1 | 7 | 1 | 1 |
| commentary (39) | 1 | 8 | 29 | 1 |
| different_event (29) | 0 | 0 | 0 | 29 |

The member decision (same_event or not) agrees on 102 of 112, and on 101 of
112 through the shipped code path (`confirm_regression`, which also states
the hours since founding).

- **Audit drift, refused.** Lucens: 13 of 13 sport pieces, and the one real
  fire report kept. Nordmazedonien: 7 of 7 side stories. Fairford: the
  Eptingen report. Xhaka investigation: 7 of 7 match and transfer items.
- **Genuine follow-ups.** The Pope's host bishop (interview) → commentary.
  The Corriere del Ticino interview with the Centre president on the F-35 →
  commentary. The Xhaka reactions → commentary (6 of 7).
- **Cross-language.** Italian and French reports of the same occurrence are
  kept as same_event: Fairford (Corriere, RSI, Le Temps), GPK (Corriere),
  Lucens (Le Temps).
- **The mismatch is a direction, not noise.** The model reads a third party's
  reaction as a new occurrence: Iran's denial at +30 h, Rubio at +44 h,
  Pfister's next statement at +45 h. The policy counts those as same_event,
  and stating the hours explicitly did not change this. It errs toward a
  separate related story, not a mixed one. No labelled different_event was
  attached, which is the precision risk; one labelled new_event was attached
  (Blick's insurer-pay revelation to the premium story), and one was called
  different_event.
- **Split duplicates under the final rule.**
  - «Les primes explosent» would lose RTS's reactions to the premium story.
    Its exec-pay pieces belong in a separate, related story (new_event), as
    the policy's own example says for the pay cap. The model agreed on the
    pay-cap vote (different_event) but attached Blick's pay revelation.
  - «Krankenkassenprämien steigen erneut an» is a survey (new_event) plus
    service pieces (commentary). It should not be a story of its own; the
    model agrees on the survey but called the switching guides commentary.
  - «Krankenkassen-Prämien und Gesundheitskosten» is commentary from 09-10
    and 09-14, closed by age.
  - «Streit um Ständemehr» is commentary to «Kampf um Bilaterale III», not a
    second story.
  - None of the four premium stories is a straight merge.

### Cost

| check | tokens in / out per call (mean) | USD per call, measured | uncached ceiling | calls per day | USD per day |
|---|---|---:|---:|---:|---:|
| A, before minting | 1,800 / 48 | 0.00013 | 0.0006 | 50–100 | 0.01–0.06 |
| B, per story per run | 3,500 / 450 | 0.00067 | 0.0016 | ≈ 142 | 0.10–0.23 |

- **Volumes, production, last 14 days.** 50 stories minted a day, 3.8
  founders each (p90 5); 232 attachments a day across 142 (story, run hour)
  pairs; 883 articles a day.
- **A's call count.** A is asked once per member set. A split cluster costs
  one more call when its parts re-form.
- **Total.** $0.11–0.29 a day, $3–9 a month. The coordinator's estimate of
  $0.15 a day holds at the measured, cache-assisted rate. $0.0005 per A call
  is the uncached rate; with DeepSeek's prompt cache the measured rate is a
  quarter of that.

## What it does not show

- **One labeller, who is an agent.** The labels are read from headlines and
  teasers, not bodies, and the same agent wrote the prompts, after labelling.
  The prompts' examples were kept off the sample (an invented warehouse fire
  replaced a sampled coach crash).
- **The model and the labels are not independent judges.** "The model agrees
  with the labels" means two readers of the same headlines agree.
- **The replay is on founding clusters, not on hourly pools.** A split-off
  article returns to the pool and may found or join something later. That is
  not simulated, and neither is check B's effect on story counts.
- **B's candidates are only what the cross-encoder proposed** at the 0.20 bar.
  The owner's rule makes 48-hour reactions members, and the cross-encoder
  scores some of them near 0 (the Blocher reaction, 0.00), so the rule is
  only fully served if candidate generation widens. That is not measured.
- **The front-page count is today's page** (40 stories, 31 of them event
  stories with two or more founders) rebuilt locally with the API's
  `assemble()`, and read by the same agent.
- **The sample of 100 has a ±8-point interval** on the headline rate.

## Candidates for the operator

These are published stories whose founding cluster is mixed under the labels
above, as of the 2026-09-30 copy. Nothing on production was changed; each
entry is for a person to read before withdrawing or repairing it
([private-alpha](../private-alpha.md) describes the withdrawal).

**On today's front page (10, plus 2 borderline)**

- `festnahmen-nahe-us-militaerbasis-in-england`: RAF Fairford arrests vs
  explosives in a house at Eptingen BL
- `evolene-vote-1-8-million-pour-sauver-son`: Evolène's ski credit vs
  Satigny's Tour de Choully credit
- `sinkende-pegel-am-bodensee-und-in-elgg`: Elgg groundwater vs the record
  low on Lake Constance
- `des-faux-grossiers-jordan-bardella-dement-d-anciens`: the Geneva PLR
  accusing the PS of antisemitism vs Mediapart on Bardella
- `trump-erwaegt-embargo-auf-diesel`: Trump's diesel embargo vs an SP motion
  on Swiss emergency stocks
- `mitte-chef-bregy-fordert-klare-versorgungspyramide-im-gesundheitswesen`:
  a Le Temps health-cost debate video vs Bregy's demand
- `des-dizaines-de-milliers-de-personnes-de-la`: French firefighters'
  protest vs the public-sector general strike
- `les-primes-explosent-pendant-ce-temps-les-patrons`: insurer bosses' pay
  and the pay cap vs reactions to the premium rise
- `le-patron-d-anthropic-dine-avec-trump-apres`: Amodei dines with Trump vs
  AMD buys World Labs vs an NZZ AI-risk piece
- `caritas-reclame-davantage-de-soutien-aux-travailleurs-pauvres`: Argentine
  poverty vs the SP premium initiative vs Caritas
- borderline: `start-des-robotaxi-projekts-im-furttal` (the launch vs the
  Dänikon robotaxi accident, a related new occurrence)
- borderline: `krankenkassenpraemien-steigen-erneut-an` (a survey from a week
  earlier vs switching guides)

**In the labelled sample, not on the front page (31)**

- Same kind of incident at two places:
  - `mann-stirbt-nach-sturz-in-gletscherspalte-bei-zermatt`
  - `frontalkollision-auf-der-a16-bei-moutier`
  - `brand-in-tiefgarage-in-herznach`
  - `feuer-brach-auf-balkon-aus-mehrfamilienhaus-in-erlinsbach`
  - `unfall-in-chemielabor-in-reinach-verletzt-drei-personen`
  - `raubueberfall-auf-tankstelle-in-worb-be`
  - `zwei-gruppenangriffe-auf-junge-maenner-in-zuerich`
  - `frau-setzt-eigene-wohnung-in-kreuzlingen-in-brand`
  - `tumulte-bei-verlegung-von-migranten-in-ceuta`
  - `riesiger-blauer-hummer-und-t-rex-spur-entdeckt`
- Same person, organisation or office, different occurrence:
  - `attilio-savioni-il-sindaco-piu-longevo-in-carica`
  - `vert-e-s-vaudois-rebecca-joly-vise-le`
  - `edelweiss-flug-ausweichlandung-in-halifax-wegen-zwischenfall`
  - `bitcoin-suisse-streicht-bis-zu-60-stellen-in`
  - `tom-cruise-in-gq`
  - `a-l-ere-de-donald-trump-les-magnats`
  - `trump-siamo-pronti-a-usare-la-forza-nell`
  - `anthropic-dit-avoir-mis-fin-a-des-operations`
  - `primo-semestre-in-positivo-per-l-aeroporto-di`
  - `eu-kommission-gibt-4-2-milliarden-euro-fuer`
  - `on-steigt-mit-kylian-mbappe-ins-fussballgeschaeft-ein`
- Separate strikes or items in one war:
  - `russische-angriffe-auf-kiew-und-donezk-mit-toten`
  - `krieg-in-der-ukraine-29-verletzte-bei-russischem`
  - `39-tage-in-russischer-folterhaft`
  - `selenski-erklaert-ukraine-zu-deeskalation-bereit`
- A topic category:
  - `la-confederation-autorise-le-tir-de-l-ensemble` (wolves)
  - `trockenheit-und-waldbrandgefahr-in-der-schweiz`
  - `les-suisses-renoncent-a-choisir-leur-medecin-face`
  - `studie-zu-femiziden-an-seniorinnen-in-der-schweiz`
- Digest pages or boilerplate teasers:
  - `swiss-nimmt-fluege-zuerich-dubai-wieder-auf`
  - `strafanzeige-gegen-mike-mueller-wegen-nazi-tweet`

At the estimated rate, about 330 more mixed stories exist among the
published ones outside the sample. Running check A over every published
founding cluster would list them for about $0.15.

## Re-run under the prompt that ships

Two rules were added to `prompts/confirm_event.md` after the owner reviewed a
sample of the labels. A group in which no article reports an occurrence, only
commentary about a subject, is not an occurrence: `armeechef-suessli-verbreitete-fixpreis-luege`
was two opinion pieces, NZZ and Weltwoche on the same side, which discovery
had founded as an event story; they are commentary for the F-35 story, and a
debate only through decision 0014's rules. And coverage ahead of a scheduled
occasion, a preview, a poll or a campaign, is separate from the occasion and
its result.

The events half of the regression suite, run on the same day against the same
100 labels:

| Prompt | Mixed separated | Genuine split | Cross-occurrence (`mixed_new`) separated | Cost |
|---|---:|---:|---:|---:|
| as first measured | 25 of 32 | 1 of 62 | 0 of 6 | $0.011 |
| with the two rules, run 1 | 28 of 32 | 1 of 62 | 1 of 6 | $0.006 |
| with the two rules, run 2 | 28 of 32 | 1 of 62 | 1 of 6 | $0.006 |

The first prompt's 30 of 32 above did not reproduce: the same prompt gave 25
the same afternoon. 28 is the figure to rely on. The model still keeps five
of six clusters whole that the 48-hour rule would split into related stories,
which a later prompt revision should address.

## Reproducing it

Branch `discovery-bridges`.

- The labels and the regression runner:
  `uv run python -m unbubble_pipeline.experiments.confirm_regression`. It uses
  the local database, rolls everything back, and costs about 110 calls and
  $0.02.
- The deterministic replay and sampling scripts were scratch work and are not
  kept; the method above is complete enough to rebuild them from `pair_score`
  and `story_article`.
