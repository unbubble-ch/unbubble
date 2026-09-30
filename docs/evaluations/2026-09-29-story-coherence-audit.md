# Story coherence audit — 29 September 2026

## What it settled

Why published stories absorb unrelated articles, split one event into several
cards, and carry the same commentary many times, taken apart into the step
that admitted each. Four causes have a mechanical fix and got one (branch
`story-coherence`): tracking's anchors drifted to whatever arrived earliest,
articles published days before a story's founding coverage could join it,
fragments of one burst were measured against each other rather than the
founders, and a shared boilerplate body made unrelated articles "copies" of
each other. The rest need a product answer and are in
[decision 0021](../decisions/0021-story-coherence.md): how follow-ups relate,
whether sport-section and multi-item pieces may join, how an operator detaches
a member, and how far commentary fans out.

## Method

Read-only queries against production on 2026-09-29 (`BEGIN TRANSACTION READ
ONLY` over `ssh … psql`, and read-only Python in the `dagster-webserver`
container for Qdrant vectors and stored bodies). Nothing was written.

- **Population.** Published stories of kind `event` founded since
  2026-09-15, after decision 0011's tracking was deployed: 740 stories, 6061
  memberships, 2966 of them founding. Older stories are the pre-tracking
  corpus and are counted separately where it matters.
- **Founding members.** A story's founding cluster is written in the
  transaction that mints it, so its `story_article.added_at` equals the first
  one; anything tracking attached later carries a later time. "Founding" below
  is `added_at` within two minutes of `story.created_at`.
- **Re-scoring against the founders.** For every later-attached primary, the
  mean of its three best cached `pair_score` values against the story's first
  eight founding primaries (by publication), compared with
  `story_attach_threshold` (0.20). Only cached pairs were read; no model was
  called. A pair never scored against a founder is "unscored" — it was
  admitted against some later member instead.
- **Hand reading.** Titles of the 120 attachments published more than a day
  before their story's founding coverage outside the four largest omnibus
  stories, the 49 non-sport ones within a day, the 33 that preceded by more
  than a day yet pass against the founders, all 138 members whose URL or title
  marks a ticker or digest, and every member of 17 named stories. Read by the
  agent that wrote the fixes, so the verdicts are one reader's, not a panel's.

## Results

### Omnibus stories: anchors that drift

`tracking.anchor_ids` used "the working membership, earliest published first"
before a first release, and "the first release's reporting members, earliest
published first" after it. Tracking can attach an article published days
before the story was founded; it then sorted first, became an anchor, and the
next run was matched against it.

`incendie-dans-une-usine-a-lucens`: six reports of a factory fire and the
resulting rail closure founded it at 15:21 on 09-25. At 15:45 two pieces from
09-19 about FC Zürich fans stopping two trains attached. They became the
earliest anchors; by 20:17 the story held the Sion match, the Super League
round, the National League and a Swiss League table, 65 pre-release
attachments, 54 of 71 members in a sport section. The first release (21:22)
froze the 09-18 hockey reports in as anchors; the published German headline is
"Zugausfälle und Fan-Zwischenfälle rund um die Super-League-Runde".

| Attachments to post-0011 stories | n | pass vs founders | fail | never scored vs founders |
| --- | --- | --- | --- | --- |
| before the first release | 738 | 366 | 269 | 103 |
| after the first release | 2139 | 1871 | 203 | 65 |

Stories with at least one attachment failing or unscored against their
founders: 101 of 740. The largest, all founded since 09-15:

| story | members | attached | fail or unscored | sport-section share |
| --- | --- | --- | --- | --- |
| schweizer-3-0-sieg-in-nordmazedonien-in-der | 90 | 84 | 58 | 0.90 |
| incendie-dans-une-usine-a-lucens | 71 | 63 | 58 | 0.76 |
| berlin-marathon-mit-assefa-debrunner-und-hug | 55 | 47 | 46 | 0.84 |
| neutralitaets-und-ernaehrungsinitiative-scheitern-am-staendemehr | 75 | 62 | 40 | 0 |
| bahnverkehr-zwischen-zuerich-stadelhofen-und-stettbach-unterbrochen | 37 | 34 | 32 | 0.49 |
| murat-yakin-zu-noah-okafors-ruecktritt-aus-der | 52 | 44 | 31 | 0.92 |
| ermittlungen-gegen-granit-xhaka-wegen-gefaelschtem-covid-zertifikat | 82 | 42 | 22 | 0.71 |
| hayden-panettiere-starb-an-einer-ueberdosis | 24 | 20 | 18 | 0.38 |

"Fail or unscored" overstates harm for a real multi-day event: for the vote
result story many unscored members are cantonal results from the same Sunday.
For the sport and fire stories the reading agrees with the number.

The post-release failures are the same mechanism one step later: a first
release that already held drifted members handed them to the anchor set.

### Attachments that precede the story

| published relative to founding coverage | attachments | of which sport section |
| --- | --- | --- |
| after | 2710 | 140 |
| 0–6 h before | 47 | 18 |
| 6–12 h before | 35 | 26 |
| 12–24 h before | 35 | 24 |
| 1–2 days before | 72 | 40 |
| 2–4 days before | 83 | 45 |
| more than 4 days before | 104 | 83 |

Of the 256 attachments more than 24 h early, 33 pass against the founders,
112 fail and 111 were never scored against them. Reading the 120 outside the
four largest omnibus stories found about ten plausibly the same event;
reading the 33 passes found about four (Nestlé's Russian business and the
Kremlin's forced administration; a Yakin squad preview). Within the day the
non-sport half reads about half legitimate: vote-day tickers opened that
morning, first reports of the event.

### Off-topic members, by the step that admitted them

| example | step | evidence |
| --- | --- | --- |
| Blick "Hier startet die SpaceX-Rakete" in the vote-result story | syndication sibling | its stored body is the 1063-character "Jetzt folgen" promo, byte-identical to a Blick video on the vote; `identical_text_edges` made them one group and `with_syndication_siblings` pulled it in |
| PSG, Sunderland, Besiktas, Europa League in the Xhaka investigation story | tracking, drifted anchors | attached 12:14–13:15 on 09-21 after a Sunderland match report from 09-16 became an anchor; they score 0.000–0.22 against the founders |
| SRF "Herbstsession 2026 – …" tickers in the Ständerat VAT story | tracking against a ticker anchor | one founding member is itself an SRF session ticker; the next days' tickers on UBS, Lex Koller, Stromnetz score 0.21–0.38 against the founders because they share its format and body |
| Le Temps Geneva budget in the SRG savings story | tracking, reranker false positive | 0.301 averaged over three genuine founders; the bar is 0.20 |

Boilerplate bodies: 2398 articles share a byte-identical body with another;
100 carry a headline none of whose words of five or more letters appears in
it — the 41 Weltwoche pages sharing its comment policy, ten Blick hockey
pages sharing a promo, watson sport-ticker shells, author boxes, and the
SpaceX pair. Their share of published membership is small: 28 members in 10
stories. Cosine does not separate them (Weltwoche boilerplate pairs 0.69–0.91,
genuine SRF re-headlines as low as 0.64); the headline test does.

Tickers and digests among members of post-0011 stories, by the outlet's own
marking in URL or title: 38 "ticker", 28 "live"/"en direct", 35 digest
headings ("Weitere Sport-News", "Kulturnews in Kurzform", "KURZMELDUNGEN"),
27 SRF session tickers, 10 "+++" multi-item headlines. Single-subject live
tickers (vote day, the Ständerat EU debate) are mostly founding members and
belong; multi-item formats are mostly wrong where they were attached later.

### Discovery clusters that are a category, not an event

Several founding clusters were already incoherent before tracking touched
them: `f-16-kampfjet-abgestuerzt` founded on a crash in Michigan (09-18) and
one at Spangdahlem (09-22); `patricio-guzman-…` on Guzmán's death and a
Holocaust survivor's; `vermisster-mann-tot-in-der-maggia-aufgefunden` on three
unrelated deaths; `taylor-swift-bricht-spotify-rekord` on a single, the VMAs
and another artist's chart record. The reader-visible headline says so
("Mehrere Militärflugzeuge stürzen ab …", "Nachrufe auf vier Verstorbene …").
Founding-pair cohesion from the cache does not flag them — legitimate
cross-language stories score as low — so this class is not counted here.

### Splits

| family | stories | why they did not join |
| --- | --- | --- |
| AfD Sachsen-Anhalt | 20+ published, 6 with the result as headline | pre-tracking: 15 published stories minted on 09-07 by the old overlap matcher; 0011's cleanup merged 41 stories on 09-14 and stopped |
| Engadin coach crash | 3 with the crash as headline, plus the prosecutor follow-up | pre-tracking (09-10 to 09-12) |
| F-35 GPK report | 2 on the report, plus follow-ups | pre-tracking (09-08, 09-09) |
| Neutralitätsinitiative vote | morning story (09:17), result (11:49), Blocher reaction (15:48), foreign press (09-28) | result founders were never scored against the morning story's founders: its anchors had drifted to preview pages attached before release; the reaction scores 0.00 against the result, a different event by 0011's rule |
| Bilaterale III | preview (09-26), debate opening (09-28), Eintreten vote (09-29) | proposed and scored: 0.006–0.14 against each other's founders, below 0.20 |

Retrieval crowding was checked: in a burst an article's 30 nearest neighbours
can all be unassigned siblings, so no story member is hit. For the vote result
the morning story's founders rank 3–8 (retrieved); for the Blocher reaction
the result story's rank 14–46; for the Ständerat debate the preview's 24–67.
Where it bites, the reranker scores the pair below the bar anyway, so it is
not the cause of these splits and was left alone.

The `story_merge` table holds 5443 rows, all written 09-07 to 09-14: 5402
pre-tracking proposals and the 41 merges an operator executed on 09-14.
Nothing has been written since: tracking proposes nothing, and `ops merges`
lists only pairs sharing half their members, which the 09-14 cleanup emptied.
The remaining duplicates share no articles, so no listing finds them.

### Commentary fan-out

272 articles are linked as commentary to published stories, 428 links: 183 to
one story, 53 to two, 17 to three, 11 to four, 5 to five, 2 to six, 1 to seven.
The P.S. "Ratlosigkeit" is on seven published AfD stories (and two merged
ones), the WOZ "Leitartikel: Täuschung und Wahn" on two published F-35 stories.
Nothing limits how many stories one piece is linked to; each story takes its
own best three.

## What it does not show

The re-scoring reads the cache, not the model: an attachment "never scored
against the founders" is unknown, not wrong. The fixes were not replayed
through `experiments/replay_tracking.py` against a synced copy, so how many
real follow-ups the founder-only anchors will now split off is not measured;
the Ständerat VAT story suggests some will (the decision reports score 0.04 to
0.10 against a founding set of previews). The hand reading is one reader's
judgement on titles, not bodies. Counts move by a few rows between queries
because the pipeline was running.

## Reproducing it

Run against a production copy (`make sync-prod-db`) or read-only against
production, inside `BEGIN TRANSACTION READ ONLY`. The central query:

    -- attachments re-scored against the founders
    with st as (select s.id, s.created_at,
                  (select min(created_at) from story_release r where r.story_id = s.id) rel1
                from story s where status = 'published' and kind = 'event'
                  and created_at > '2026-09-15'),
    mem as (select st.id story_id, sa.article_id, a.published_at, a.is_syndication_primary prim,
              sa.added_at < st.created_at + interval '2 minutes' founding,
              sa.added_at < st.rel1 pre_release
            from st join story_article sa on sa.story_id = st.id
            join article a on a.id = sa.article_id),
    anchors as (select story_id, article_id from (
                  select story_id, article_id, row_number() over (
                    partition by story_id order by published_at, article_id) rn
                  from mem where founding and prim) x where rn <= 8),
    sc as (select c.story_id, c.article_id, p.score, row_number() over (
             partition by c.story_id, c.article_id order by p.score desc) rn
           from mem c join anchors an on an.story_id = c.story_id
           join pair_score p on p.article_a_id = least(c.article_id, an.article_id)
                            and p.article_b_id = greatest(c.article_id, an.article_id)
           where not c.founding and c.prim)
    select m.pre_release, count(*), count(s3), sum((s3 >= 0.2)::int), sum((s3 < 0.2)::int)
    from mem m left join (select story_id, article_id, avg(score) filter (where rn <= 3) s3
                          from sc group by 1, 2) a using (story_id, article_id)
    where not m.founding and m.prim group by 1;
