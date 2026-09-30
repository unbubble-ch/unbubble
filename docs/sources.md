# Sources

Which outlets unbubble reads, who owns them, what the academic studies measured
about them, and what has to be true before a cluster of articles becomes a
public story. Section 3 keeps its original numbering from the `CLAUDE.md`
handover document, because the source cites it by number.

**`seeds/` is the authority, and this page is prose about it.** Every outlet,
feed, owner, newsroom and rating is a row in `seeds/outlets.yaml`,
`seeds/newsrooms.yaml` and `seeds/owners.yaml`, each carrying the probe that
verified it and the citation behind it. Where a number here and a number in the
seeds disagree, the seeds are right; the disagreements known at the time of
writing are listed under *Where this page is behind the seeds* below.

As of 2026-09-11 the seeds hold **16 outlets across 14 newsrooms and 12
owners** (9 German, 5 French, 2 Italian), with 42 configured feeds. Eight
outlets carry a measured fög `left_right` value; eight carry an
`unbubble_editorial` side with deliberately no number; twelve carry a quality
score from one of the two studies.

---

## 3. Launch sources

Selection criteria: span the measured left-right spectrum, cover all three languages, favor quality, respect the newsroom-vs-masthead distinction, and ensure enough free full text for synthesis.

### 3.1 Rating provenance

Primary source: fög (Forschungszentrum Öffentlichkeit und Gesellschaft, UZH) factsheet «Rolle der SRG SSR im Mediensystem der Schweiz» (Udris & Eisenegger, February 2026, Abb. 11): tonality of coverage of 61 federal votes 2018–2025 across 23 German- and French-language titles (19,484 articles), left-right scale from -100 to +100, using the method of the original study (Udris, Jahrbuch Qualität der Medien 2023, Studie 3: 44 votes 2018–2023). The measured titles are websites for nzz.ch, tagesanzeiger.ch, letemps.ch and blick.ch, print editions for the WOZ and the Weltwoche, and TV and online pooled for SRF and RTS. Secondary: Medienqualitätsrating (MQR) for quality scores. Important: no Italian-language outlets were scored by fög. Italian outlets carry "no fög rating" honestly in the UI plus documented own research. Scores are per measured title: do not transfer nzz.ch's score to NZZ am Sonntag or vice versa; store the exact measured title in the citation.

### 3.2 The launch set (17 outlets, 15 newsrooms, 13 owners when this was written; 16 / 14 / 12 today)

The Ingestion column records what actually works, verified in Phase 1. Full
detail, including per-feed probe results, is in `docs/decisions/0005` and
`seeds/outlets.yaml`.

**The table below is the launch eleven and is deliberately not rewritten in
place**, because the six added since are each a decision with its own reasoning
that a table row would flatten: Republik, P.S. and Schaffhauser AZ carry
`unbubble_editorial` left classifications with no invented score (3.1); Le
Courrier was added teaser-only to make a balanced left reachable at all; and
Blick Romandie and watson Romandie exist because the 2026-08-24 ingestion audit
found their French mastheads absent entirely. The two Romandie rows share their
German sibling's newsroom, which is why 17 outlets decompose into 15 newsrooms.
`seeds/` is the authority on all of it.

| Outlet | Lang | fög L-R | Owner / newsroom notes | Access | Ingestion |
|---|---|---|---|---|---|
| SRF News | de | -1 | SRG SSR, own Redaktion | free full text | Google News sitemap + RSS |
| RTS Info | fr | -3 | SRG SSR, own Redaktion | free full text | RSS via `?flux=rss`, 18 section/regional feeds (this read 18 while `seeds/` configured 16; the audit added the two missing sections rather than correcting the number down) |
| RSI News | it | not rated | SRG SSR, own Redaktion | free full text | RSS via `?f=rss` |
| NZZ (nzz.ch) | de | +17 | NZZ AG, independent | metered paywall: teasers + free articles | RSS (thin, 16 items) |
| Tages-Anzeiger | de | (Tamedia quality daily, left-liberal) | Tamedia / TX Group | paywalled, teaser-first | Google News sitemap + RSS |
| Le Temps | fr | (left-liberal quality) | Fondation Aventinus | partially paywalled | RSS (thin, 21 items) |
| WOZ | de | -79 | independent Genossenschaft | weekly | RSS |
| Weltwoche | de | +59 | Weltwoche Verlags AG, Köppel 100% | weekly print, **daily online** | sitemap index, `daily-sitemap*` children |
| Watson | de | (left-leaning, not fög-rated under this name) | CH Media Digital | free full text | RSS |
| blick.ch | de/fr | -14 | Ringier | free, high volume, Boulevard frame | Google News sitemap + RSS |
| Corriere del Ticino | it | not rated (commonly right-liberal) | Fondazione CdT | partial | monthly sitemap on publisher CDN |

Notes:

- The three SRG portals are separate Redaktionen: they count as distinct newsrooms for the story gate while the UI displays the shared owner.
- The header previously read "8 newsrooms, 6 owners". The outlets listed actually decompose into 11 newsrooms and 9 owners, which is what `seeds/` contains.
- WOZ and Weltwoche are the measured poles (-79 / +59). **Only one of them is actually a weekly**, which was assumed rather than checked until it mattered: the WOZ puts 63 of 65 articles on a Thursday, while weltwoche.ch published 32-69 articles on every weekday and 182 inside one week. `outlet.cadence` now records the measured behaviour, and it feeds two things — the embed look-back (4.4) and monitoring, which expects a weekly to go quiet and would therefore never have flagged a real outage at weltwoche.ch. Excluding the right pole would undermine credibility; the ratings-with-citation UI does the contextualizing. `outlet.cadence` marks them, so monitoring expects their silence and clustering can treat them differently.
- Tages-Anzeiger and Le Temps now carry measured `left_right` values (−9 and −10 in the 2023 study, −8 and −6 in the 2026 factsheet the seeds cite); the table above still shows them in prose only and is the stale half. Eight of the eleven outlets are rated. The three that are not — RSI, Corriere del Ticino, Watson — carry an explicit empty `ratings` list with the reason inline, because an unsourced badge is exactly what unbubble must never ship.
- 20 Minuten (fög +1) is deliberately excluded from launch despite being neutral and free: it is the product unbubble pulls readers away from. Post-MVP it may join as a detection-only, visually de-emphasized source.
- Natural expansions later: CH Media regional dailies, 24 heures, La Liberté, tio.ch or laRegione for Ticino depth.
- **A left-leaning source only helps the balance if it covers national subjects.** Measured by adding one: the Schaffhauser AZ ingests cleanly, carries full text (10352 characters a piece, four times the corpus mean) and clustered **0 of 10** articles. All ten embedded, four sat inside the seven-day window, and their best cosine to any published story ran 0.464–0.581 against 0.691 for the WOZ's best unlinked piece — a hall in Beringen and two data centres for Beringen have no counterpart in national coverage. Balance is counted on *stories*, a story needs overlap, and a regional weekly has none, so it lands as a distinct voice rather than a comparison partner. Judge the next candidate on subject reach before politics.
- **Ownership is researched for all nine houses, from primary sources.** `seeds/owners.yaml` carries legal form, ownership type, share splits where published, named people with hand-verified Wikidata QIDs, and co-holdings. Four corrections worth carrying forward: CH Media stopped being a joint venture on 1 April 2026 and the partner was never Ringier (it was AZ Medien/Wanner); the NZZ has **no controlling shareholder by design** — 3313 voting shareholders, natural persons only, 1% cap per acquirer; the WOZ's publisher is `Genossenschaft infolink`, and our previous name was a description rather than a registered entity; Weltwoche's seat moved to Zollikon in 2022 and Wikidata still says Zürich. Two findings are sharper than any percentage — Köppel holds *Einzelunterschrift* while the other two Weltwoche board members hold only *Kollektivunterschrift zu zweien*, and Fondation Aventinus has a perpetual charter over a *flow* rather than a stock: CHF 50,000 initial capital against CHF 30m disbursed, from three named donor foundations with no published commitment period.

- **Feed discovery lesson (Phase 1).** Of eleven guessed feed URLs, four 404'd and two returned 200 with no entries. Every working replacement came from the site itself: `<link rel="alternate">`, `Sitemap:` lines in robots.txt, or publisher documentation. RSI uses `?f=rss` and RTS uses `?flux=rss` — guessing English conventions finds neither. Never add a source by assuming a feed path.
- **`left_right` and `quality` have data; `factuality` does not.** Quality is **MQR 2024** (Gesamtqualität, 0–100) for nine outlets — the study 3.1 names, and the only one that rates the broadcasters (`srf.ch/news` 70, `rts.ch/info` 68). The **fög Jahrbuch 2025** (Qualitätsscore, 0–10) is kept for exactly one outlet, Corriere del Ticino, which MQR has no row for. Only RSI is unrated by either. Both published tables are committed under `seeds/sources/`. `factuality` remains empty, so any control that filters or sorts by it is still unshippable however easy it looks.
- **The two quality studies are never mixed into one number.** Different methodologies on different scales, so every rating states its own `scale` and the interface normalises for display only — the tooltip always shows the study's own value against its own scale. Measured where they overlap on 22 brands: Pearson r = 0.93, Spearman rank r = 0.93, MQR running ~5 points higher on the 100-scale. Same ordering, different level, which is why a blend would add nothing except a number no study published and no citation could carry.
- **A rating dropped from the seeds is deleted, not retired.** Unlike a feed, which articles reference, a rating is pure reference data — and a stale one is dangerous: switching quality from the Jahrbuch to MQR left every outlet holding both, on two scales, so "the quality rating" became whichever row the query returned first and the stars were a coin flip between 7.9/10 and 79/100.
- **Each rating records which row it came from in `measured_title`.** The studies rate overlapping but different things — the Jahrbuch separates nzz.ch from the print NZZ, MQR rates the brand — and those are different claims about different products, so the pairing is asserted in a test against the raw table rather than trusted.
- **fög's two studies do not cover the same set.** The positioning study measured no Italian-language title; the Jahrbuch's quality table does rate Corriere del Ticino. A seed test that asserted "no fög rating on an Italian outlet" had to be narrowed to `left_right` — conflating the two would have meant discarding a real published number.
- **Sitemaps are a primary ingestion path, not a weeklies-only fallback.** SRF, Tages-Anzeiger and Blick publish Google News sitemaps carrying title, publication date and language, which beats their RSS. Weltwoche and Corriere del Ticino have no working RSS at all.

#### Ingestion completeness (audited 2026-08-24, and it was not complete)

A feed returning HTTP 200 with fresh articles says nothing about whether it
carries *everything the publisher released*. Every source was verified against
the publisher's own sitemap in August 2026 and eight of fifteen were losing
articles, including one masthead we held **none** of. Four rules came out of
that audit and they are the ones to apply to any new source:

1. **Ask what a feed's window is in hours, not items** — and then ask whether
   that window is shorter than the longest window in which the article is still
   usable. Skipping the second half produces busywork.
2. **Check whether the publisher publishes in another language.** The single
   largest gap was Blick Romandie: roughly 73 articles a day, of which we held
   zero, because we polled `news.xml` and never asked about `/fr/news.xml`.
3. **Check whether the feed is a *selection* rather than the stream.** No window
   widening fixes an editorial front-page pick.
4. **Never trust a sitemap index's own `lastmod`.** It lied in three different
   ways on three different outlets, and the dangerous failure inverts rather
   than degrades.

`make ingest-status` prints source depth (distinct days held) because none of
the existing health checks could have caught any of this: every failing feed
returned 200, with zero `consecutive_failures`, and the articles it did return
were minutes old.

The full audit, including the round-number heuristic, the per-outlet numbers and
the Le Temps timestamp bug that had the poller fetching the year 2000 twice an
hour, is in
[`evaluations/2026-08-24-ingestion-completeness.md`](evaluations/2026-08-24-ingestion-completeness.md).

### 3.3 Story gate

A cluster becomes a public "story" only when articles from at least 3 distinct newsrooms exist. Syndicated copies (same text across mastheads) collapse to one newsroom via near-duplicate detection. The story page displays both counts ("7 Artikel, 3 Redaktionen") as the syndication-transparency feature.

**One exception, and it inverts the premise.** Three newsrooms is the right bar for "is there a comparison here" and the wrong bar for the case this product is named after: a story two right-rated titles carried and nobody else is not thin coverage, it is a measured blind spot on one side of the spectrum — and a bubble is by definition where fewer newsrooms went. So a cluster whose **rated** coverage sits entirely on one side of the fög cut promotes at **2 newsrooms**.

Three edges keep that honest, and all three are tested because the first live run got each of them wrong:

- **Centre coverage breaks it.** A story the centre also carried is not a story one wing carried alone, whatever the count. Without this the exception becomes a general relaxation of the gate.
- **Unrated coverage neither breaks nor establishes it.** fög measured no Italian-language title, so counting RSI as an opposing side would assert something the study never said — but a cluster with nothing rated in it has no measured side either, so the lower gate cannot open on an absence of data. The first run promoted 53 stories, almost all football transfers carried by Blick and watson, because "every rated outlet agrees" was true on a sample of one.
- **One newsroom filing repeatedly is one newsroom.** The gate passes an outlet per *article*, so Blick publishing three pieces arrived as three left-rated outlets and cleared the two-rated bar by itself. Deduplicated on newsroom id, matching what the gate counts elsewhere.

After all three, 53 became 2 — and both are the real thing: a Russian economist dismissed over a war analysis (nzz + weltwoche, both rated right) and a WOZ column (blick + woz, when the cut still made Blick left).

**The same inversion applies to language, and there it is not an exception but an impossibility.** 1.4 asks for a story that surfaced in only one language region to be surfaced the way a one-sided political story is. It cannot happen today: the gate needs three newsrooms and we track **seven German-language newsrooms against two French and two Italian**, so a French-only or Italian-only story can never clear it. Measured, that is not hypothetical — of the clusters that failed the gate at exactly two newsrooms, **19 are French-only and 14 Italian-only** (against 160 German-only, which the gate is right to hold back because German *can* reach three). And of 234 stories that did promote, all 103 single-region ones are German; there is not one French-only or Italian-only story in the corpus.

So the cross-language dimension that 1.1 calls the differentiator no competitor offers is structurally unreachable in two of its three directions, for exactly the reason the one-sided floor existed to fix: a threshold nothing can meet is not a standard, it is an exclusion. The fix mirrors the political one — a cluster whose coverage sits entirely in one language region promotes at two newsrooms, bounded by how many newsrooms we actually track there, which is what `one_sided_floor` already does for a political side.

---


### Where this page is behind the seeds

Recorded rather than silently corrected, because the prose above is the
reasoning that was actually written down at the time and the numbers are cheap
to re-read from `seeds/outlets.yaml`.

- **The launch-set table's fög values are the printed values of the 2023
  study** (Jahrbuch 2023, Studie 3, Darstellung 12, 44 votes); the seeds cite
  the 2026 factsheet (Abb. 11, 61 votes). The seeds carry SRF 0, RTS −2,
  NZZ +20, Tages-Anzeiger −8, Le Temps −6, WOZ −80, Weltwoche +56 and Blick
  −12; the table above reads −1, −3, +17, −9, −10, −79, +59 and −14 for the
  same eight titles. No value moves by more than four points and the ±15
  buckets are the same under both; only Tages-Anzeiger and Le Temps swap
  places. Section 9's open item 9
  in [`project-status.md`](project-status.md) already uses the seed values, so
  the handover document disagreed with itself before it was split. Nothing in
  the code reads a number from either page.
- **"The three that are not rated" no longer holds.** RSI, Corriere del Ticino
  and Watson each carry an `unbubble_editorial` side today (centre, right,
  centre) with no invented number, and Corriere del Ticino and Watson also carry
  a fög Jahrbuch quality score. The rule the sentence was defending is intact:
  no unsourced number, ever.
- **Schaffhauser AZ was dropped on 2026-09-10** to respect the publisher's
  stated wish, so the prose above that treats it as an ingested source describes
  a source we no longer read. The reasoning is kept because it is the clearest
  worked example of the rule it produced: judge a candidate on subject reach
  before politics. See [`legal.md`](legal.md) 2.1 for what its robots.txt said
  and [`runbook.md`](runbook.md) for how a source is dropped and purged.
- **The newsroom counts in 3.3 predate three additions.** The measurement that
  "we track seven German-language newsrooms against two French and two Italian"
  was made before Blick Romandie, watson Romandie and Le Courrier existed as
  rows; the reachable French figure is higher now. The argument it supports, that
  a threshold nothing can meet is an exclusion rather than a standard, is
  unaffected.
