# Placing articles by kind — 30 September 2026

## What it settled

Placing articles by kind, as decision 0025 builds it, was replayed on a
fortnight of production. It keeps most stories, links far more
perspectives, and nearly stops new debates:

- **Founding.** 86 of 642 published event stories (13 %) would not be
  founded even after 48 hours of reports, against 142 estimated in stage 1.
  The difference is check B placing perspectives on the occurrence.
- **Commentary.** 419 of 731 stories carry commentary instead of 173, and
  668 articles are placed instead of 184. Republik goes from 3 to 9 placed
  pieces, the WOZ from 2 to 7, Le Courrier from 7 to 19; P.S. from 2 to 1.
- **Link quality needed a model check.** Similarity alone linked 13 good, 10
  weak and 7 wrong of 30 new links read by the agent. With check B confirming
  each link (decision 0025), 23 of 30 are good, 5 weak and 2 wrong, and at
  least 243 stories carry commentary instead of 173 today.
- **Debates.** A first question check formed 2 new debates where the subject
  rule alone would have formed about 26, and kept 1 or 2 of about seven
  genuine debates among today's 23. Loosened to "one controversy", it forms 6
  per run and keeps 4 to 6 of today's 23, still refusing the topic dumps.
- **Cost.** The new model checks cost about $0.03 to $0.07 a day together.

The classifier prompt now discards viral and lifestyle items. That costs
nothing measurable against the stage-1 labels once they are read by the
owner's new rule.

## Method

- **Corpus.** The local production copy of 2026-09-30 (last fetch 10:40
  UTC, 23,798 articles), copied into a scratch database so that the
  hour-long replay's row locks touched nobody else's work. It was not
  re-synced: the shared local database was in use. Kinds: every primary of
  the fortnight already had one from the stage-1 backfill (old prompt); 32
  missing ones were classified with the new prompt.
- **Founding** (`experiments.article_kind_stage2 founding`). Every published
  event story created in the 14 days before the copy's end, 685 stories. Its
  founders are the members added with it (`tracking.founding_ids`), primaries
  only. Each was put through `gate.decide` as stage 2 would found it: reports,
  plus the perspectives the founding check (check B, production prompt,
  DeepSeek V4 Flash, temperature 0) placed on the reports' occurrence. Check A
  was not replayed. "After 48 h" adds reports tracked into the story within
  48 hours of founding.
- **Placement** (`experiments.article_kind_stage2 placement`). The real
  `link_commentary` and `discover_debates` assets, run against the copy in
  one transaction that was rolled back, over the 731 published event stories
  active in the fortnight, each linked as if its candidate window were still
  open. The reranker is the hosted production endpoint; its score cache was
  kept. "Today" is the copy's own `story_commentary`, as the reader sees it
  (links whose article is `is_opinion`).
- **Debates.** The question check was run on every group the subject rule
  forms from the fortnight's unhomed perspectives, and on the pieces of each
  of the 23 debates active in the fortnight today, as if they were not yet
  founded. Every group was read by the agent.
- **Classifier.** `experiments.article_kind regression` (260 labelled
  articles, 2026-09-30 CSV), twice with the stage-1 prompt and twice with the
  revised one, and 80 viral-looking headlines of the fortnight re-classified.

**The reading is the agent's, not a person's**, as in the stage-1
evaluation.

## Results

### Classifier prompt: viral and lifestyle items are discards

| run | main set (200) | holdout (60) | USD |
|---|---:|---:|---:|
| stage-1 prompt, run 1 | 189 | 53 | 0.015 |
| stage-1 prompt, run 2 | 189 | 53 | 0.015 |
| revised prompt, run 1 | 189 | 51 | 0.031 |
| revised prompt, run 2 | 188 | 52 | 0.015 |

The labels predate the owner's rule. Of the labelled articles the revised
prompt newly calls discard in both runs, five are:

- Blick «Hollywoodstar überrascht mit Glatze» (holdout, label report);
- watson Romandie «Justin Bieber et Harry Styles pressentis pour le Super
  Bowl» (holdout, label report);
- watson Romandie «Ils mangent de la viande faisandée…» (label perspective);
- Le Courrier «Musique, humour et bulles à Troinex», an event listing, which
  the prompt already called a discard (label report);
- Blick Romandie «Il se met soudain à pleuvoir du plafond dans cet Airbus
  A380» (label report), a clip of a real if minor incident: the one the rule
  should have kept.

Read against the owner's rule, the first four are right, which puts the
holdout at 53 to 54 of 60 rather than 51 to 52. The rest of the difference
is the run-to-run variation stage 1 measured (5 of 260).

Of 80 headlines of the fortnight matching viral, TikTok, trend, "das Netz"
and similar, 17 changed kind. Twelve became discard as intended (the Swiss
bench on TikTok, the Matterhorn photo, Taylor Swift's Photoshop mistake, the
Céline Dion proposal, the robot fighting an influencer, the houseplant
craze). Videos of real incidents (landslides, crashes, fires, a police
chase) stayed reports. Two are doubtful: an NZZ piece on the ube hype that
reports shortages among growers, and a Tages-Anzeiger piece on a Horgen
tower block "debated on Reddit", both now discard.

### Founding: only reports found

| 685 published event stories of the fortnight | stories |
|---|---:|
| a founder without a kind (founded before the classifier's window) | 43 |
| founded on reports alone | 428 |
| founded with perspectives check B placed on the occurrence | 78 |
| **not founded when founded** | **136** (21 % of 642) |
| … of which founded once the next 48 h of tracked reports are counted | 50 |
| **still not founded after 48 h** | **86** (13 %) |
| … no report among the founders, and none within 48 h | 32 |
| … no report founder, reports within 48 h not enough | 5 |
| … reports and confirmed perspectives short of the gate | 49 |

- Stage 1 estimated 142 (24 %) still failing after 48 h, counting no
  perspective. Counting the perspectives check B places on the occurrence
  takes that to 86.
- Check B was asked about 256 founding perspectives: `commentary` 173,
  `same_event` 25, `different_event` 52, `new_event` 6. So 77 % count.
- 25 of the 93 stories below the gate at founding count an SRF rolling page
  («Krieg im Nahen Osten – …», «Kulturnews in Kurzform – …») among their
  founders, which the owner's rule 2 of 0023 made a discard: «Kalifornien
  führt Dolly-Parton-Tag ein» and «Ralf Richter ist tot» lose their third
  newsroom that way.
- The 32 without any report read mostly as what 0023 meant to stop: two or
  three commentaries on one subject (NZZ and Weltwoche on the Russian threat,
  Weltwoche and Corriere on neutrality, NZZ and Weltwoche on Linklater).
  A few are reportage the classifier read as perspective (SRF, RTS and RSI on
  Ukrainian call centres; watson, SRF and Blick on a feared Russian
  mobilisation).
- Two runs differed by 2 stories (80 and 78 with perspectives).

### Commentary: perspectives, three stories each

The 731 published event stories active in the fortnight:

| | today (`is_opinion`) | stage 2 (`perspective`) |
|---|---:|---:|
| links a reader sees | 266 | 943 |
| stories with at least one | 173 | 419 |
| articles placed | 184 | 668 |
| Republik / WOZ / P.S. / Le Courrier articles placed | 3 / 2 / 2 / 7 | 9 / 7 / 1 / 19 |

- **Per article.** 415 perspectives sit beside one story, 231 beside two, 22
  beside three.
- **Refusals.** 525 candidates were refused because they already sat beside
  three stories, and 19 because they sat beside a story of the same
  occurrence.
- **Reranker.** 2,364 requests for the whole fortnight on a partly warm
  cache. In production, one hourly run only relinks the stories whose window
  is open, under `commentary_max_requests_per_run`.
- **Stage 1's estimate.** It put stage 2 at about 160 to 200 stories with a
  link, from a cosine-only approximation. The replay, with the cross-encoder
  and without the ceiling, gives 419.

**Spot-read.** 30 new links were drawn at random (seed 20261001) and read
against the story's slug and the article's headline. Today's links were
read the same way, 20 of them, as the baseline.

| | good | weak (same broad subject) | wrong |
|---|---:|---:|---:|
| new links, 30 | 13 | 10 | 7 |
| today's links, 20 | 6 | 9 | 5 |

The wrong new links:

- a Republik interview on teachers' workload beside a story on the
  education gap between partners;
- a Tages-Anzeiger commentary on Sergio Ermotti beside Warren Buffett's
  retirement;
- a Corriere del Ticino piece on the cost of living beside Trump's diesel
  embargo;
- Blick on mortgage rates beside petrol prices;
- watson Romandie on the VAT for the 13th pension beside Vaud reaching a
  million inhabitants;
- watson Romandie on what the Swiss buy on Galaxus beside Idealo's launch;
- SRF on Nestlé's Russian business beside the EU lifting sanctions on
  Usmanov.

Topic cosine does not separate them: good links average 0.73, wrong ones
0.66, with the ranges overlapping (0.58 to 0.89 against 0.60 to 0.77). The
linker's precision was the same before, on a pool a quarter the size.
Tightening it is its own measurement and is not done here.

### Debates

**Formed in the replay.** From the unhomed perspectives left after linking,
the subject rule formed groups, and 175 fell below the newsroom rule and 17
were sport before any model call. The question check was asked 36 times:

| | groups |
|---|---:|
| a new debate founded | 2 |
| no question shared by two pieces | 24 |
| a question, but below the newsroom rule | 1 |
| pieces proposed to a running debate and joined, on its question | 2 |
| pieces proposed to a running debate, off its question | 13 |

Without the check, the 24 and the 2 would all have founded debates.
The two new debates, both read:

- **Ernährungsinitiative und Selbstversorgung** (Blick twice, NZZ; two
  newsrooms on different measured sides): «Selbstversorgung auf 70 Prozent:
  Geht das?», an interview on the initiative, and the NZZ's «Hat die
  Ernährungsinitiative recht?». Anchored on one question, thin: an interview
  and a data analysis rather than two opinions.
- **Getrenntes Schlafen in der Beziehung** (NZZ, Blick): «Psychologisch
  betrachtet spricht manches für ein getrenntes Schlafzimmer» and «Tut
  getrenntes Schlafen der Beziehung wirklich gut?». Question-anchored, and a
  lifestyle question rather than a public one. It is what the question check
  lets through that «Meinungen im Vergleich» may not want.

**Today's debates, re-checked.** The 23 debates active in the fortnight,
their perspectives put through the check as if unfounded:

- **Kept**, 2 in one run and 1 in the other with the shipped prompt: Granit
  Xhaka's captaincy after the vaccination-certificate affair
  (Tages-Anzeiger, Corriere del Ticino, NZZ) both times, and once a Le
  Courrier and Le Temps pair on adapting to heat. The PS petition against
  the CICAD (Le Courrier, watson Romandie) was kept by the first draft, and
  the Thaçi verdict (NZZ, Tages-Anzeiger) only by a draft whose example was
  that very case, which was removed as teaching to the test.
- **Refused, rightly:** the dumps. «changer-ce-que-nous-voulons-préserver»
  is nine pieces on heat, agriculture and Swiss pessimism.
  «merz-schulze-und-co» is the AfD, the F-35 and Churchill.
  «un-œil-sur-la-place» is French debt and Xhaka. «les-fausses-colombes»
  holds a «Publireportage». Others are the Huthi and the green relief
  package.
- **Refused, arguably wrongly:** the Weltwoche and the Tages-Anzeiger on
  neutrality; Republik and Le Temps on parliament and the UBS.
- **Not testable:** nine hold articles older than the classifier, without a
  kind. Among them is the Tages-Anzeiger and NZZ pair on the Zurich teachers'
  pay law, a genuine debate.
- Of today's 23, the agent reads about seven as genuine debates, so the
  check keeps one or two of about seven.

So the check does what the owner asked, no topic dumps, at the price of a
section that will hold few debates. Two prompt versions were tried before
this one: a looser first draft, and a stricter one that also left out every
analysis. The shipped version adds the rule that a forecast is not a
debate, and that two judgements of one decision share its question.
Between them the kept count on today's 23 moved between one and two.

### Cost of the new checks

| check | calls | USD per call | per day |
|---|---:|---:|---:|
| founding (check B before a story exists) | 171 for 685 stories, about 12 a day | 0.00007 to 0.00014 | under $0.01, even at three asks per story |
| debate question | 15 new groups in 24 hourly snapshots of the last day, plus about 40 once after deploy | about 0.0001 | under $0.01 |

The daily group count is from replaying the pool hourly without calling the
model: a group is asked again only when its member set changes.

## After review: every link confirmed, debates by controversy

Two changes followed the numbers above (decision 0025, points 10 and 12).

**Every commentary link is confirmed by check B.** The 943 links the
similarity-only replay made were put to check B, one call per story, 419
calls, against each story's founding coverage. Only `commentary` links.

| | similarity only | with the check |
|---|---:|---:|
| links | 943 | 402 (commentary 402, different_event 367, new_event 117, same_event 57) |
| stories with commentary, of 731 (today 173) | 419 | at least 243 |
| articles placed (today 184) | 668 | at least 328 |
| Republik / WOZ / P.S. / Le Courrier (today 3 / 2 / 2 / 7) | 9 / 7 / 1 / 19 | 8 / 5 / 1 / 11 |
| 30 new links read: good / weak / wrong | 13 / 10 / 7 | 23 / 5 / 2 |

- "At least": the linker asks about every candidate above the floors, up to
  twelve, so a refused link leaves its slot to the next one. This
  measurement did not refill the slots.
- The two wrong links in the second sample (seed 20261002) are an NZZ piece
  on whether the Democrats can stop Trump, beside Trump's words on the
  Pennsylvania attack, and RSI's «Vita in Russia», beside Russian strikes on
  Ukrainian border crossings.
- The five weak ones are on the right subject but a neighbouring question:
  army financing beside the F-35 fixed-price story, beer prices at Swiss
  Oktoberfests beside the Munich opening, and three like them.
- **Cost.** $0.0857 for the 419 calls, $0.0002 a call at 2,197 tokens in. In
  production a story is asked again only about candidates it has not seen.
  At about 52 new stories a day, and three asks each over the week its
  window is open, that is 150 calls, about $0.03 a day off-peak and $0.06 at
  the peak tariff.

**The question check asks for one controversy, not one wording.** Its
prompt now keeps together pieces that take positions in the same vote,
decision, verdict, dispute or contested policy, even when they argue
different sub-points. It states contrasting pairs as rules, and it still
refuses a shared subject, a forecast or an explanation. Its examples are
generic, not the cases it was measured on. A digest headline is kept out of
the debate pool, because a Weltwoche Daily bundle mentioning Xhaka sank the
Xhaka group at the newsroom rule.

Today's 23 debates, four runs:

| run | kept |
|---|---:|
| 1 | 6 |
| 2 | 4 |
| 3 (digest filter) | 4 |
| 4 (digest filter) | 6 |

- **Kept in every run:** the PS petition against the CICAD (Le Courrier,
  watson Romandie), the Thaçi verdict (NZZ, Tages-Anzeiger), and the
  neutrality initiative, pruned out of «les-fausses-colombes» to Le Temps
  and Le Courrier.
- **Kept in both runs with the digest filter:** Xhaka's captaincy (NZZ,
  Tages-Anzeiger, Corriere del Ticino, Weltwoche).
- **Kept in some runs:**
  - the Huthi pair (NZZ, Tages-Anzeiger), 3 of 4, borderline;
  - the Weltwoche and Tages-Anzeiger on neutrality, and Republik and Le
    Temps on parliament and the UBS, run 1 only;
  - once, a heat-adaptation trio pruned out of the
    «changer-ce-que-nous-voulons-préserver» dump.
- **Refused in every run:** the dump «merz-schulze-und-co» (the AfD, the
  F-35, Churchill), and the green relief package pair, whose two pieces
  argue different things. «changer-ce-que…» was refused whole in all four
  runs and pruned to its heat trio once. «un-œil-sur-la-place» and
  «krankenkassen-prämien» hold fewer than two classified perspectives and
  were not asked.

**New debates from the fortnight's pool** (the unhomed perspectives as
linked today; 43 groups clear the newsroom rule): 6 in each of two runs, 7
distinct, all read.

| debate | newsrooms | reading |
|---|---|---|
| Ernährungsinitiative, what follows from the No | Blick, NZZ | anchored |
| Lex Koller, tighten or not | Blick Romandie, NZZ | genuine |
| Should MPs have read the EU treaties | watson, Weltwoche | genuine, small |
| European purchases of Israeli arms (run 2) | NZZ, Tages-Anzeiger | plausible |
| Brazil's election and its alignment | NZZ twice, Le Courrier | weak: Le Courrier's piece is off the question |
| Trump's camp and martial law | watson, watson Romandie, Blick Romandie, Le Temps | weak: the pieces describe the calls rather than argue |
| Separate bedrooms | NZZ, Blick | a lifestyle question |

So about four of seven would read as debates, and three are thin.

## What it does not show

- **One reader, an agent.** The commentary and debate verdicts below are
  its reading of headlines and teasers.
- **The founding replay leaves out check A**, which splits or refuses some
  of these clusters anyway, and the singleton path.
- **The placement replay links every story of the fortnight at once**, newest
  first, against the pool as it stands at the copy's end. In production the
  pool grows hour by hour, so which three stories a perspective fills first
  may differ.
- **Kinds of the fortnight come from the stage-1 prompt**, as on production:
  the revised prompt applies to new articles only.
- **The debate check varies between runs.** With the first prompt it kept 2
  of today's 23 in one run and 1 in the next; with the shipped one, 4 to 6.
- **The commentary check was replayed on similarity's choices**, not through
  the linker, so the "with the check" figures are lower bounds.

## Reproducing it

Branch `article-kind-stage2`, against a local copy migrated to head:

- `uv run python -m unbubble_pipeline.experiments.article_kind regression`
- `uv run python -m unbubble_pipeline.experiments.article_kind_stage2 founding --days 14 --out founding.csv`
  (about 170 calls, $0.02)
- `UNBUBBLE_COMMENTARY_MAX_REQUESTS_PER_RUN=1000000 uv run python -m unbubble_pipeline.experiments.article_kind_stage2 placement --days 14 --out DIR`
  (about two hours at the hosted reranker's pace on a cold cache; run it on
  a scratch copy, see the module docstring)
