# unbubble.ch - Project Handover Document

Version 1.0, August 2026
Audience: contractor building the MVP. This document contains the product vision, the reasoning behind every major decision, the technical specification, and the implementation plan. Where a decision is still open it is marked OPEN.

---

## 1. What unbubble.ch is and why it exists

### 1.1 The idea in one paragraph

unbubble.ch is a Swiss news perspective platform. It ingests articles from a hand-selected set of high-quality Swiss news outlets across all three major language regions (German, French, Italian), clusters articles about the same event into "stories", and for each story generates a trilingual, AI-written comparison of how different newsrooms frame the topic. Each outlet is labeled with a political lean based on published academic research (fög, University of Zurich) and with ownership and quality information. The product's job is to give Swiss readers perspective across political and language bubbles and to send them to well-written original articles. It is inspired by Ground News but is not a clone: the cross-language dimension, the academic rating provenance, the Swiss sovereign AI stack, and the direct-democracy focus are the differentiators.

### 1.2 Why Switzerland needs this

- Three language regions that barely read each other's media. A reader in Lausanne almost never learns how Deutschschweizer papers frame a topic, and vice versa. Nobody offers this today.
- Direct democracy: citizens vote on complex Vorlagen four times a year. Framing differences between outlets directly affect opinion formation.
- Heavy media concentration: Tamedia, CH Media, and Ringier own most mastheads. The same article is often syndicated across many titles, creating an illusion of plural coverage. Surfacing this ("7 articles, but only 3 newsrooms") is itself a media-literacy feature.
- Legitimacy advantage over Ground News: instead of fuzzy third-party ratings (AllSides, Ad Fontes), unbubble uses peer-adjacent academic research about the exact outlets covered, with citations.

### 1.3 Product philosophy (binding design constraints)

1. **Drive readers TO articles, never replace them.** The AI summary explains differences between coverage. It is never a retelling of the news that makes reading the original unnecessary. Outbound links are the primary call to action on every story page.
2. **Reward quality journalism.** Deeply reported articles get prominence. Commodity content (20 Minuten style) is at most detection fuel, visually de-emphasized.
3. **Never judge, always attribute.** unbubble never says an outlet is right or wrong, or left or right, in its own voice. The fög study says it, with citation. The AI output describes framing differences with attribution and explicitly renders no verdict.
4. **Trilingual natively.** UI, syntheses, and methodology pages exist in DE, FR, and IT for every story, regardless of which languages covered it.
5. **Swiss sovereign stack.** Apertus (Swiss open LLM, Apache 2.0) for all generation, Infomaniak for hosting and inference, data stays in Switzerland. This is a trust argument for a media-criticism product: the whole pipeline is inspectable.

### 1.4 What "out of the bubble" means concretely (the owner's framing, and the tie-breaker for later decisions)

Stated once, in the owner's words, so that every later argument about a threshold
or a section can be settled against it rather than re-derived.

**The job is to elevate stories you would probably not have read if you only read
your own bubble.** That splits into two axes, and both matter:

1. **Which stories you see at all** — the front page.
2. **Which outlet you end up reading for a given story** — the story page.

**The blind-spot sections are about who is *not* talking, not who is.** If you
read only very left media, the stories worth surfacing to you are the ones
covered by the centre and the right — *excluding* centre-only, which is nobody's
bubble in particular. `for_the_left` and `for_the_right` exist for exactly that,
and they stay keyed on the **extremes**.

**The same argument applies to language regions.** A story that surfaced in only
one language region is a bubble in precisely the same sense, and should be
surfaced the same way. The catch is that it only works if the headline is
translated — otherwise a reader who does not read French gets nothing from a
French headline and stays inside the bubble this product exists to open (8.2).

**Broadly covered stories are still valuable, for the other axis.** When almost
everybody reports something, the interesting question moves to the story page:
*how* the newsrooms differ. That is what the bubble tabs and per-outlet cards are
for.

**A story is multiple outlets writing about the same thing, so grouping is by
event — and that is structurally unfair to weeklies and magazines**, which write
about topics and subjects rather than events. Those pieces must still reach the
story they belong to, matched on **subject** where the event does not match, which
is what `story_commentary` is for. It follows that the window for a
subject-related essay should be **wider** than the window for same-event
coverage: an essay responding to last week's news is still a perspective on it.

*Measured, and the window turns out not to be the lever.* Sweeping
`commentary_window_days` over the live corpus: 3d → 78 links on 40 stories, 7d →
79, 14d → 80, 21d → 80, and the three magazine outlets (WOZ, Weltwoche, Republik)
stay at **exactly 3** at every width. Widening it is nearly free and nearly
pointless; what keeps those outlets out is the absence of an opinion gate and the
topic floor, not the calendar (4.4).

**Why the moderate bands would have stayed empty, checked rather than assumed.**
This is the measurement that decided the rollback above, and it outlives it: it
is the general rule for judging any future addition to the source list. The fög chart's rows divide cleanly: entries
carrying `.ch` are websites, entries without are print editions. `Le Matin
Dimanche` (−11) and `Schweiz am Wochenende` (+14) are print, measured separately
from `lematin.ch` (−9) and `aargauerzeitung.ch` (+1). Four things were checked,
because the last time this came up the answer took a specific test to settle:

| checked | result |
|---|---|
| `lematindimanche.ch` | 301 → `epaper.` — an e-paper reader. robots `Allow: /`, no `Sitemap:` line, no `<link rel="alternate">` |
| `schweizamwochenende.ch` | 301 → `abo.` — a subscription page. No robots.txt (404), no feed link |
| `lematin.ch/sitemaps/fr/news.xml` | 50 entries, **all** `<news:name>Le Matin</news:name>` |
| `aargauerzeitung.ch/sitemap/news.xml` | 57 entries, **all** `<news:name>Aargauer Zeitung</news:name>`, zero URLs containing `wochenende` |

So neither has a feed of its own, and neither is separable from the daily's feed
that carries its newsroom. **This is the SonntagsBlick test giving the same
answer a third time, which makes it a rule rather than three coincidences: the
study's print titles are systematically unreachable, because Swiss publishers
fold the weekend and Sunday mastheads into the daily's web presence and declare
the daily's name on every entry.** Treat a fög row without `.ch` as un-ingestible
until a specific check says otherwise.

Reaching them anyway would mean going through a paywall, which is a hard no
(2.1), and attaching a print title's score to a website that carries its own
measured value is the transfer 3.1 forbids. So of the titles the study measured,
only `blick.ch` (−12) sits in a moderate band and the right moderate band is
empty — the same shape as open item 9.

**Five bands were tried for the visualisation, and rolled back.** Cutting only at
the extremes does make many stories look like "centre and right only", so display
was split into very left (≤ −15), left (−15, −10], centre (−10, 10), right
[10, 15) and very right (≥ 15), with five columns on the story page. It was built,
measured and reverted, and the reason is the table below: **of the titles the
study measured, exactly one — `blick.ch` at −12 — falls in either moderate band,
and the right moderate band is empty.** Two new categories carrying one outlet
between them is not a smoother gradient, it is two mostly-empty columns and a
second vocabulary to keep in step with the first.

The cost of keeping it was not hypothetical either: the same fact has to be
spelled the same way on the outlet badge, the column heading, the coverage panel,
the axis and inside the Stage 2 prompt, and the first implementation got three of
those five wrong in a way a reader could see. Revisit only if the moderate bands
become populated.

**The blind-spot sections therefore keep the centre rule** (8.2b): the side making
the claim has to be at least as present as the centre. The bands were the
alternative way to buy that honesty — with Blick in a *left* band, Blick coverage
disqualifies "the left is not covering this" on its own — and with the bands gone
the centre rule is what stands between the section and 41 falsifiable headings.

**The risk this whole approach runs is washing out the niche.** Anything that
rewards breadth suppresses subjects only one outlet went near. So a niche subject
that is also left or right must still surface, as a single-source story in those
sections — and because unrated or centrist outlets can equally hold a perspective
nobody else offers, single-source stories from them get their own section rather
than being discarded.

**Consequences that are features, not defects.** No two outlets sit on the very
left, so the very left can *only* ever appear as single-source stories, selected
on other metrics. The mirror of that is what makes the right side easy to fill:
one newspaper is enough.

**Placement order follows scarcity.** Sections that are hard to fill —
`for_the_left`, `for_the_right` — choose their candidates first; sections that are
trivial to fill, like the single-source outliers, are not the constraint. The rest
are scored (language region, big news, and so on). The aim is to fill every
category and then sort by recency. See 8.2b for the two placement designs that
were tried and measured before this, because "scarce sections first" is only safe
where the scarce section's own fit is a **hard exclusion** rather than a low
score — otherwise protection turns back into priority, which is one of the two
recorded failures.

**Commentary belongs on the story page, marked as such.** The wish is that a good
share of stories carry a linked commentary piece, listed among the other articles
but labelled *commentary*, so the reader can see that this particular choice is
less about getting informed and more about getting a perspective on the wider
subject.

**In one sentence:** a broad spectrum of stories, and for each story a broad
spectrum of opinions where they exist, while still making sure the niche subject
and the niche opinion get seen.

### 1.5 Competition (as of mid-2026)

- Ground News: covers Swiss outlets poorly, no Swiss ratings, no cross-language features. Not a real competitor in this market.
- fög Jahrbuch Qualität der Medien and Medienqualitätsrating (MQR): annual academic reports, not products. They are data sources and potential partners, not competitors.
- SRF/SWI Einordnung formats, Republik, Heidi.news: quality journalism, not comparative aggregation.
- The space is open. The hard parts are economics, legal design, and credibility, not competition.

### 1.6 The "Swiss twist" roadmap feature (post-MVP, but shapes the design)

Abstimmungs-Mode: for every federal Volksabstimmung, a dedicated page showing how each outlet across the language regions frames the Vorlage, tied to the fög methodology. Recurring, high-stakes, uniquely Swiss, with a built-in marketing calendar. The data model must not preclude a future `vote` entity linked to stories.

---

## 2. Legal design (this shapes the architecture, read carefully)

Disclaimer: this section summarizes research and reasoning, it is not legal advice. A session with a Swiss IP lawyer is a mandatory pre-launch task (Phase 6).

### 2.1 The Swiss legal situation

- **Ingesting and analyzing free articles is on solid ground.** Art. 24d URG (Wissenschaftsschranke) permits reproductions for text and data mining for scientific research with lawful access, explicitly including commercial research, and Switzerland has no EU-style TDM opt-out; contractual clauses forbidding such use are widely considered ineffective against the statutory exception. Art. 24a URG covers temporary technical copies. Switzerland has no sui generis database right. Whether an ongoing consumer product counts as "wissenschaftliche Forschung" is debatable, so do not rely on 24d alone; the bias-measurement layer has genuine scientific character and a future academic collaboration (fög/ZHAW) would strengthen this.
- **Display is where constraints bite.** Short snippets (headline + teaser + link) are currently unprotected due to brevity. The proposed Leistungsschutzrecht targets only services reaching at least 10 percent of the Swiss population annually, far above unbubble's horizon. Own-words comparative summaries are unbubble's own expression (copyright protects expression, not facts). Short attributed quotes are covered by the Zitatrecht (Art. 25 URG). Long extractive summaries that substitute the article drift toward unfreie Übernahme and UWG Art. 5 problems and are forbidden by product design anyway.
- **Watch item:** the Bundesrat/IGE will present a URG revision draft in 2026 (Motion Gössi) explicitly regulating AI training and retrieval with a collective-licensing model. Aimed at large model providers, but build so a ProLitteris licensing layer could be bolted on later.
- **Lawful access is a hard requirement.** Never circumvent paywalls or registration walls. Respect robots.txt. Identify the crawler (user agent "UnbubbleBot" with contact URL) and honor crawl delays.
- **What the publishers actually say (read in Phase 1, quote to counsel verbatim).** Several launch outlets ban AI-training crawlers by name and then carve out precisely what unbubble does:
  - **SRF, RTS and RSI** — all three, not just the two originally checked — `Disallow: /` for `gptbot`, `claudebot`, `ccbot`, `google-extended` and others. Each of the three then states the training prohibition, in identical wording, and names `partnermanagement@srgssr.ch` for permission requests inside the file itself. The prohibition *"does not apply to automated access for the sole purpose of retrieval-augmented generation (RAG) or grounding, provided that such access complies with the technical directives specified in this file and that the content is attributed to its original source."* unbubble trains nothing, attributes everything and links out — but the carve-out is **conditional on honouring the technical directives**, which turns robots.txt compliance from good manners into a licence condition.
  - **Le Temps** serves `Content-Signal: search=yes,ai-train=no,use=reference`. Again: no training, and `use=reference` describes the product.
  - **Schaffhauser AZ contradicts itself, and it is ingested anyway — quote this one to counsel first.** Its robots.txt sets `User-agent: *` to `Disallow:` with nothing excluded, and then blocks `Google-Extended`, `CCBot` and `cohere-ai` by name while explicitly *allowing* `GPTBot` and `PerplexityBot`. That is the training-versus-retrieval line drawn deliberately, and on the retrieval side of it we are permitted. But every article page carries, twice — in `og:description` and in a styled block — the sentence *"This content is protected against AI scraping."*, injected by an anti-scraping plugin as `<div class="asp-protected-content" data-protected="true">`. The RSS feed serves the same articles **without** that notice and with full text, 7600–13900 characters an entry.
    So the machine-readable policy permits us, the human-readable notice does not, and the publication channel we actually read carries neither obstacle. Neither hard rule is broken — robots.txt allows it and there is no paywall — and Switzerland has no TDM opt-out, with such unilateral clauses widely considered ineffective against the Art. 24d exception. The owner's decision was to ingest as an experiment and approach the publisher with evidence rather than a hypothesis, which is a defensible order given a small left weekly is the likeliest of any house to welcome a product that sends readers to its work (2.3). It is recorded here rather than settled: **this is the first source we ingest against a stated wish, and counsel should see the sentence verbatim before launch.** Reversible today by dropping the outlet and purging; less so once published stories rest on it.
  - Consequence: UnbubbleBot must remain a genuinely distinct, honestly identified user agent. It must never masquerade as a browser, and never as one of the banned AI crawlers.
  - `partnermanagement@srgssr.ch` is SRG's stated contact for permission requests. SRG runs a credentialed API covering SRF, RTS, RSI and SWI — three of our newsrooms in one place — and its "SRGSSR Articles" endpoint is exactly what we ingest. That is the concrete thing to ask for in the Phase 6 publisher letters rather than to engineer around, but it is a **negotiated agreement, not a signup**: the endpoint is flagged *Private* in the catalogue, and the developer portal's own terms (§3.1) restrict the data to "research or development purposes", forbid commercial use and forbid storing it. A self-serve key could not lawfully back this product even while it is free.
- **robots.txt handling is fail-closed.** If robots.txt cannot be read (401, 403, 5xx, network error) we do not fetch; a 404 is the conventional "no rules". Parsing uses Protego, not `urllib.robotparser`, which lacks longest-match precedence and wrongly returns ALLOW for paths a publisher closed. Two real rules that a naive path-prefix check would miss: RTS disallows `/*?*rts_source=` while every link in its feeds carries `?rts_source=rss_t` (so the query string must be stripped before fetching), and RSI disallows `/*1000`, which matches any URL *containing* 1000, including article ids.
- **One narrow exception to fail-closed:** a sitemap URL named in an outlet's own robots.txt is honoured even when it sits on a host that serves no robots.txt. Corriere del Ticino's sitemap CDN returns 403; fail-closed would drop the outlet, yet the publisher explicitly named that URL in the file whose purpose is to say where to fetch. The grant covers only that directory; article pages are always checked against their own host.

### 2.2 The two-store architecture (legal design made structural)

- **Analysis store:** full article text lives in a dedicated table (`article_content`) with no API code path to it, ever. A retention job purges full text after a fixed window (default 30 days after publication).
- **Display store:** everything the API can serve: headline, publisher-visible preview capped at 400 characters, URL, outlet metadata, ratings with citations, and the AI-generated comparative synthesis.
- Quotes in syntheses are capped at 25 words, always attributed, max one per newsroom per synthesis.
- This makes "we process but do not republish" a structural property a lawyer can verify in the schema, not a policy promise.

### 2.3 Publisher relations

Before or at launch, send short letters to all covered publishers: what unbubble is, that it links out and does not republish, a contact for concerns, an offer to talk. unbubble's pitch to publishers is genuinely friendly ("we send readers to your best work, built on the Swiss sovereign stack"). Written permission from even two or three houses turns gray zones into non-issues. CH Media and SRF are plausible first movers.

---

## 3. Launch sources

Selection criteria: span the measured left-right spectrum, cover all three languages, favor quality, respect the newsroom-vs-masthead distinction, and ensure enough free full text for synthesis.

### 3.1 Rating provenance

Primary source: fög (Forschungszentrum Öffentlichkeit und Gesellschaft, UZH) study on the political positioning of journalistic media in Volksabstimmungen: manual content analysis of 44 federal votes 2018-2023 across 23 German- and French-language titles, left-right scale from -100 to +100. Secondary: Medienqualitätsrating (MQR) for quality scores. Important: no Italian-language outlets were scored by fög. Italian outlets carry "no fög rating" honestly in the UI plus documented own research. Scores are per measured title: do not transfer nzz.ch's score to NZZ am Sonntag or vice versa; store the exact measured title in the citation.

### 3.2 The launch set (17 outlets, 15 newsrooms, 13 owners)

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
- Tages-Anzeiger (-9) and Le Temps (-10) now carry measured `left_right` values, read off the study chart; the table above still shows them in prose only and is the stale half. Eight of the eleven outlets are rated. The three that are not — RSI, Corriere del Ticino, Watson — carry an explicit empty `ratings` list with the reason inline, because an unsourced badge is exactly what unbubble must never ship.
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
carries *everything the publisher released*. Every source here was verified
against the publisher's own sitemap, and eight of fifteen were losing articles —
including one masthead we held **none** of. The trigger was noticing that three
outlets held exactly 10 articles.

**Round numbers are the tell.** An item count of 10, 25, 50 or 100 is a CMS
default until proven otherwise, and the heuristic held every time it applied:
10 (Le Courrier, P.S., Schaffhauser AZ — all WordPress `posts_per_rss`), 25 (RTS,
on all six feeds tested), 50 (Blick RSS, WOZ), 100 (RSI, Republik). Two of those
were harmless — a 100-item feed at Republik's ~2/day is a 52-day buffer — which
is the reason to measure rather than assume in both directions.

**The four rules this produced:**

1. **Ask what a feed's window is in hours, not items — then ask whether that
   window is shorter than the longest window in which the article is still
   usable.** Both halves matter, and skipping the second produces busywork.
   Le Courrier's 10 items were a ~12-hour buffer on a daily and held 10 of the 19
   articles its sitemap listed for that same day: a real loss. The other two
   scares were not, and both were checked rather than assumed:

   - **WOZ's hard 50 with no pagination is harmless.** `?page=1` returns bytes
     identical to page 0, so there is genuinely no deeper path — but those 50
     items span **35 days**, against `cluster_window_days` 7,
     `singleton_window_days` 21 and `fulltext_retention_days` 30. Whatever falls
     off the end is already too old to cluster, too old to promote alone, and
     its body would have been purged. A sitemap second-source was added here on
     the strength of the cap and removed the same day on the strength of the
     span.
   - **RTS's 8.1-hour front feed is the wrong number.** The front feed is a
     strict *subset*: of its 24 articles, **0** were absent from the 17 section
     feeds, which carry 362 more. So the rollover costs latency, not coverage.
     The real buffer is the busiest section's — `monde` at 2.8 days, `suisse`
     4.3, `economie` 19.5, `jura` 74. Exposure is therefore a multi-day outage
     against `cluster_window_days` 7, and since robots.txt forbids every
     pagination and date parameter and RTS publishes no news sitemap, there is
     no lawful fix to build. That one is an uptime concern, not an engineering
     one, and the existing 12-hour staleness warning is the right guard for it.
2. **Check whether the publisher publishes in another language.** The single
   largest gap was **Blick Romandie: ~73 articles a day, of which we held zero**,
   because we polled `news.xml` and never asked about `/fr/news.xml` — which
   Blick names in its own robots.txt. watson was the same story (102 French URLs
   a day). Both now have their own outlet row sharing the German newsroom, so the
   gate still counts the house once while `newsrooms_tracked` for the Romandie
   rises to 4 — which in turn lets `reachable_floor` return French-only stories
   to the ordinary three-newsroom gate, exactly as its docstring promised.
3. **Check whether the feed is a *selection* rather than the stream.** watson's
   configured feed was `?tag=Front`, an editorial front-page pick: 85 articles
   against 156 in its Google News sitemap over the same 48 hours, with whole
   sections (`blogs`) never appearing. No window widening fixes a selection.
   Tages-Anzeiger's RSS was worse than partial — it redirects to a Tamedia
   channel serving *daily digests* ("Das Wichtigste des Tages", five headlines in
   one description), and five had been stored as articles, four of which had
   clustered into stories. A digest is the perfect blob-chaining seed: its text
   genuinely is five unrelated stories.

   **And we already knew that, one layer too high.** `_DIGEST_HEADLINE` exists in
   `assets/clustering.py` and matches these titles — it was added after an SRF
   roundup produced the slug `kulturnews-in-kurzform-zz-top-drummer-frank-beard`.
   So the digests were correctly barred from *naming* a story while still being
   admitted as members of one. A guard that knows a document is a digest should
   probably not stop at the slug; whether it should also bar story membership is
   a real product question, because SRF's roundups are genuine journalism and
   dropping them loses coverage, whereas a Tamedia feed digest is not an article
   at all. Retiring the feed fixes the second and leaves the first open.
4. **Never trust a sitemap index's own `lastmod`.** Three different ways it
   lied, on three different outlets:
   - **It can be a page-1 alias.** Weltwoche's un-numbered `daily-sitemap.xml`
     advertises the *newest* child's timestamp while containing 2020–2022
     content, so `max_children: 2` was already spending one slot on 2021.
   - **It can be constant.** All fifteen of WOZ's children carry one generation
     timestamp, so the ranking is pure noise.
   - **It can be unparseable, which is the dangerous one, because the failure
     inverts rather than degrades.** Le Temps writes `2023-06-10 19:52:44 UTC` —
     a space separator and a zone *name*, which `datetime.fromisoformat` rejects.
     Every child parsed as `None`, the sort collapsed to document order, and the
     index begins at 1998-03: so the poll fetched **the year 2000, twice an
     hour**, ingested nothing, and reported a healthy 200 with zero
     `consecutive_failures` throughout. Le Temps sat at 15.8 articles/day against
     ~49 published, and the feed looked fine the whole time. Parsing the format
     took the same call from 0 entries to 568.

   Rank on content dates where you can, pin the children where you cannot, and
   treat an unparseable timestamp as a reason to fail loudly rather than sort
   arbitrarily — `None` sorting last is not a safe default when the caller is
   about to take the top two.

**`make ingest-status` now prints source depth**, because none of the existing
checks could have caught any of this: every failing feed returned 200 with zero
`consecutive_failures`, and the articles it did return were minutes old. A
ten-item feed on a daily is perfectly fresh and perfectly healthy while losing
half of every day. Depth — distinct days held — is the number that makes
truncation visible without the coincidence of a round number catching someone's
eye.

**One consequence for the record:** Weltwoche's `child_pattern` excluded all 71
`weekly-sitemap*` children, i.e. the print magazine, ~25% of its output and
precisely the magazine-grade opinion writing. For the only right-hand measured
pole in the corpus, and given that 4.4 identifies commentary linking as the
feature the poles need, half that supply was switched off in a config string.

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

## 4. Architecture

```
Dagster (scheduled assets, hourly)
 ├─ rss_poll          new article URLs + teasers from RSS/Atom feeds
 ├─ sitemap_poll      same, from Google News sitemaps and sitemap indexes
 │                    (primary path for several outlets, not a fallback)
 ├─ fetch_fulltext    trafilatura extraction (free articles only,
 │                    robots.txt respected, paywall = teaser only)
 ├─ normalize_dedupe  syndication detection
 ├─ embed             multilingual embeddings into Qdrant
 ├─ cluster_stories   rolling 7-day window: retrieve, rerank, group
 ├─ story_gate        ≥3 newsrooms -> promote to story (2 if one-sided)
 ├─ link_commentary   topically related non-coverage, counted nowhere
 ├─ extract_article   Apertus structured extraction (Stage 1), story members only
 ├─ synthesize        Apertus trilingual synthesis (Stage 2), 3 calls per story
 └─ retention_purge   nightly full-text purge

Postgres   system of record (everything except vectors)
Qdrant     vectors only, fully rebuildable (derived data, no backup needed)
FastAPI    read API, display-safe schemas only
Nuxt 4     trilingual frontend
Caddy      reverse proxy, automatic TLS
Docker Compose on one Infomaniak VPS
```

### 4.1 Why Dagster and not Celery

The workload is a scheduled, dependency-ordered, retryable batch pipeline, not user-triggered async jobs. Dagster's asset model provides schedules, retries, lineage, observability, date partitioning, and backfills ("re-cluster last week with new thresholds") out of the box. Backfills are used constantly during tuning; hand-rolling them is worse than running Dagster's three containers. If request-triggered background work in FastAPI ever appears, use `arq` or FastAPI BackgroundTasks. Do not introduce Celery.

### 4.2 Inference

Do not self-host models. Use the Infomaniak AI API (OpenAI-compatible) for Apertus and embeddings, with the Public AI Inference Utility configured as a fallback provider. litellm sits in front of all LLM and embedding calls so providers and models are config, not code. Apertus 70B for Stage 2 synthesis (low volume, nuance matters), Apertus 8B or Apertus Mini for Stage 1 extraction and cheap classification (opinion vs report, topic tags). Cost at MVP volume (roughly 30 stories/day x 3 languages x ~4k input tokens) is trivially small; do not prematurely optimize.

### 4.3 Embeddings

Cross-language clustering is the riskiest technical component: a German and a French article about the same event must land close in vector space.

**Benchmarked and decided** (`docs/decisions/0002`): `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`, self-hosted via Hugging Face text-embeddings-inference, threshold 0.52, 768 dimensions.

Two findings from the benchmark are worth carrying forward:

- **Every candidate model retrieved perfectly at k=30**, which is what the pipeline actually queries. Choosing on recall would have optimised a number the architecture never consults. The differentiator was *separation* — the gap between the weakest true pair and the strongest false one, i.e. the room a threshold has to live in. mpnet's is +0.046; BGE-M3's is negative; the e5 models push everything into 0.77–0.88, where a 0.02 threshold error flips the whole system.
- **Hard negatives carry the experiment.** Without pairs that share entities but not events — two different Trump stories — a model that maps all political coverage into one blob scores perfectly and is useless.

Infomaniak's own embedding offering was not benchmarked: it needs an API key we do not have. litellm fronts the call, so switching is config plus one re-embedding backfill.

**Re-run and answered (2026-08-24), and the answer reverses the choice.** With 3440 of 5005 articles now carrying a body, `bge-m3` on title+teaser+body beats mpnet on title+teaser at every measure — best F1 0.929 against 0.854 on the harder 72-pair labelled set. Body text helps both models, so the input matters more than the architecture; the decisive combination is body text *and* a window that can read it.

The sharper finding is about a feature that did not exist when the benchmark was first run. Ranking boilerplate against reported pieces by cosine, mpnet on title+teaser puts substance above boilerplate in **3 of 12** comparisons — the ordering is inverted, with a free-tickets notice scoring 0.863 above every real article — while bge-m3 with bodies gets **12 of 12**. That is what put junk at the top of every singleton-selection experiment, and it corrupts `connectedness` and `commentary_topic_min` rather than any same-event threshold.

**Not yet switched, deliberately.** It invalidates every threshold tuned against mpnet (`cluster_similarity_threshold`, `cluster_blob_threshold`, `syndication_similarity_threshold`, `commentary_topic_min`, `singleton_connectedness_min`), so it is a retune plus a backfill rather than a config swap. Details and the numbers in `docs/decisions/0002`.

### 4.4 Clustering

Rolling 7-day window over a sparse kNN graph from Qdrant. Thresholds are config values. Clusters are disposable and recreated by backfills; published stories are stable (see data model).

Retrieval and discrimination are **separate stages with separate models**: a bi-encoder retrieves candidates into Qdrant, and a cross-encoder reranker (`BAAI/bge-reranker-v2-m3`) decides which candidate pairs are actually the same event. This split is not an optimisation, it is the difference between working and not working. Cosine similarity cannot make the second decision at all: measured over real clusters it scores genuine pairs 0.845 and junk pairs 0.843. The reranker scores the same sets 0.835 and 0.032. Adding it took cross-language stories from 5 to 18 and eliminated every incoherent cluster.

Reranker scores are cached in `pair_score`, keyed on the ordered article pair and the model name. Article text never changes, so the cache is trivially correct, and it is what keeps an hourly run proportional to newly arrived articles: a full re-score of one day is ~4 minutes on a GPU, the second run is under 4 seconds.

If the reranker is unreachable the asset fails rather than falling back to cosine. Degrading to a scorer that cannot tell a story from a junk cluster would publish incoherent stories; failing leaves the last good clustering in place.

**Two windows, not one, and the difference cost an outlet most of its corpus.** The embed asset selected `published_at >= now - cluster_window_days`. Those are different questions wearing one setting: clustering asks "is this recent enough to be the same event", embedding asks "have we indexed this yet". Because the filter is on publication date it moves *away* from a late arrival rather than towards it, so anything not embedded before the window passed it was orphaned permanently — and an article with no vector can never be a clustering candidate however well it would have matched.

Measured share of articles that arrived already older than seven days: **WOZ 54%, RTS 44%, Weltwoche 22%, Tages-Anzeiger 3%, Blick and NZZ 0%.** It reads as a weekly problem and is really a back-issue problem — WOZ's feed carries several weeks at once, and RTS, a daily, is second worst. Any gap in pipeline execution does the same to any outlet. Embedding now looks back 30 days for outlets whose **measured** cadence is weekly and 7 for the rest, matched to the retention window: no point indexing an article whose text is about to be purged, no reason to stop short of it.

The seed label is not trusted for that split, because it was wrong exactly where it mattered. `seeds/outlets.yaml` called the Weltwoche a weekly; it published on all seven weekdays, 182 articles inside seven days. The WOZ put 63 of its 65 articles on a Thursday. One is a weekly and the other runs a daily online operation under a weekly masthead.

**Why one outlet still barely clusters, decomposed.** Auditing all 65 WOZ articles against the corpus: 19 outside the 30-day window, 35 with nothing the reranker calls the same event in either direction, 1 lost to the min-of-directions rule, 3 clustered. Of the articles that *can* be evaluated, 83% are genuinely exotic — Politour, Fotokolumne, Leser:innenbriefe, essays. The comparison outlet, also nominally a weekly, is 72% exotic. So the difference in kind is real but modest; the dominant factor is volume, and the second is the window: **WOZ holds ~15 articles inside the 7-day clustering window against Blick's 1152.** Per article the odds are fine — real matches have a median gap of 1–3 days — but a weekly holds one issue where a daily holds seven days of output.

**The min-of-directions rule has a bias worth knowing.** Confirming an edge from both directions and keeping the lower score is right for the gate — one 0.983 in the wrong direction once merged three unrelated fires. But it systematically penalises stylistically atypical writing: a WOZ essay used as the query scores 0.807 against a news report, while the report used as the query scores the essay 0.13. A long analytical piece is a poor "answer" to a news-shaped query, so the outlets that write differently from the dailies — the measured poles — are what the rule filters out.

**Standing alone is a third question, and it needs a third window.** `cluster_window_days` asks "is this recent enough to be the same event as that"; embedding asks "have we indexed this yet" (4.4 above); and a single-article story asks neither — a WOZ essay from three weeks ago is still a perspective nobody else offered, and it is not competing to be the same event as anything. Reusing the clustering window is the same mistake `embed_backfill_days` was created to fix, one question further on, and it cost the same outlet the same way. Eligible WOZ articles, after the fulltext, standing-column and already-in-a-story filters:

| window | 7d | 10d | 14d | 21d | 30d |
|---|---|---|---|---|---|
| WOZ | 2 | 2 | 9 | 16 | 16 |
| Republik | 5 | 9 | 21 | 37 | 47 |

The WOZ pool **was** two, and both had already been promoted — selection was never the constraint, the window was. `singleton_window_days` is 21: it reaches the WOZ maximum while leaving nine days before `fulltext_retention_days` purges the body, so a promoted article always still has text to synthesise from. Membership of *any* story now counts as already-clustered, not just the current run's grouping, because outside the seven-day window that grouping is silent by construction.

**Commentary is linked, never counted.** Event clustering has no room for a piece whose subject is the story but whose content is an argument about it, and that gap fell almost entirely on one outlet: over the first corpus the Weltwoche appeared in 46 stories and the WOZ in one. `story_commentary` links such articles to a story under their own heading, counting towards no gate and no newsroom total. The matching rule uses each signal for what it is good at — **cosine measures topic, the reranker measures event**. Cosine is useless for clustering precisely because it scores genuine and junk *event* pairs at 0.845 against 0.843, which is what makes it the right instrument for "same subject": a WOZ commentary on the Neutralitätsinitiative scored cosine 0.63 and reranker 0.12 against the story about the poll, and 0.13 / 0.00 against an unrelated story. Anything at or above `rerank_threshold` is a clustering miss rather than a commentary and is left alone. It uses the *higher* scoring direction, unlike clustering, because a label claiming topical relevance and counted towards nothing needs no protection that strict.

**And nothing displays it.** `story_commentary` has no Pydantic schema, no API field, no endpoint and no frontend component: the asset writes 78 links and a reader sees none of them. 1.4 asks for the opposite — a linked commentary listed among the other articles on the story page, labelled *commentary*, so the reader can tell that this choice is about perspective rather than information. Until that exists, the whole matching design in `clustering/commentary.py` is unobservable, which is also why both faults below went unnoticed.

**Commentary has no opinion gate, and it shows.** Measured over 71 links on 36 stories, the suppliers are watson 20, SRF 13, Blick 9, RTS 8, RSI 7 — and **Weltwoche 2, WOZ 1**, the two outlets the feature exists for. Topic-plus-not-the-same-event admits a *related news report* just as readily as an argument about the story, and the dailies file far more of those. The gate CLAUDE.md 4.2 earmarks for this (Apertus Mini, "opinion vs report") exists as `article.is_opinion` but is written only by Stage 1, which runs only on **story members** — so a commentary candidate, being a non-member by definition, can never carry it. Corpus-wide that leaves 3260 of 5005 articles unclassified and 35 flagged opinion in total, Republik 0 of 100. Fixing it means classifying candidates before linking, not tuning a threshold.

**Simple threshold grouping alone does not work either**, and this was measured rather than guessed. Union-find over a thresholded graph is single-linkage clustering, and it chains: at 0.52 one "story" swallowed 855 of 1077 articles, while at 0.80 no ground-truth event survived intact. No threshold sits in between. So grouping runs in three stages:

1. **Blobs** — union-find at a generous threshold. Over-merges on purpose; this stage only has to avoid losing articles that belong together.
2. **Split** — average-linkage agglomerative clustering inside each blob. Average linkage does not chain, and blobs are small enough for an O(n²) distance matrix.
3. **Bound** — anything still oversized is re-split at tighter cuts, and dropped if it will not split. A cluster of 54 unrelated culture briefs is a catch-all, not a story.

The bias throughout is towards splitting rather than merging. A split story is two smaller stories; a merged story is incoherent, and publishing it is a credibility failure.

**But the bound must be applied to the oversized part, not to its blob.** Stage 3 lowered the cut until the blob's *largest* part fitted `cluster_max_size`, which made one sprawling part set the threshold for every well-formed story beside it: a coherent eight-article story sharing a blob with 200 articles of rolling war coverage was re-cut at 0.10 and shredded, and every resulting fragment of size one was then dropped silently, because `group()` never emits a singleton. Measured over one window, 16 blobs exceed the bound and hold **912 of 3969 articles**. Confining the tightening took strong same-event articles sitting outside any story from **152 to 71**, and it cannot merge anything the looser cut did not already merge — so the recall costs no precision.

**How complete are the clusters, measured.** Reranker scores are cached for every pair ever scored, which makes false negatives auditable after the fact: take every pair the reranker calls the same event at ≥0.50 where one side is in a story and the other is in none. Of 71 such pairs, **only 11 would add a newsroom, across 10 of 212 stories** — the rest are additional articles from a newsroom the story already counts, which move "7 Artikel" but not "3 Redaktionen". Of the 12 newsroom-adding cases, 5 are simply older than the seven-day clustering window. The residue skews towards **RSI, Corriere del Ticino and Weltwoche**, which is the worst place for it: an Italian outlet dropping off a cross-language story is this product's differentiator failing, and Weltwoche is a measured pole. Story snapshots are clean — 0 stories hold fewer members than their cluster.

**The lexical entity boost does not help.** Measured across three models and two boost weights, it raises mean separation slightly while narrowing the usable band and lowering F1 every time — hard negatives share entities by construction, so the boost lifts false pairs as much as true ones. The mechanism is kept but defaults to 0.0. spaCy DE/FR/IT remains useful for Phase 3 extraction.

---

## 5. Technology choices (all decided, with rationale)

### Python side

- **uv** exclusively: workspace, committed lockfile, `uv run` in Docker. No poetry, no pip-tools.
- **SQLAlchemy 2.0** typed declarative style (`Mapped[str]`, `mapped_column`), **Alembic** migrations. Not SQLModel (lags SQLAlchemy, awkward relationships). DB models and API schemas are deliberately separate: what is stored (full text, internal scores) and what is exposed differ by legal design, and the split is visible in the types.
- **Pydantic v2** at every boundary: FastAPI schemas, Dagster asset configs, LLM output parsing. LLM outputs are schema-validated; on failure retry once with the validation error injected into the prompt, then dead-letter for review. Never publish unvalidated output.
- **Strict typing from day one**: mypy strict or pyright, ruff for lint and format. In this product, typing catches whole classes of "French article got German summary" bugs.
- Shared package `packages/core` (models, schemas, clients) imported by both Dagster and FastAPI via uv workspace. No copy-pasted models.
- Libraries: **feedparser** (RSS), **trafilatura** (extraction, best-in-class for news), **httpx** (fetching, per-domain rate limits), **protego** (robots.txt; the stdlib parser is wrong on real files), **lxml** (sitemap parsing, entity resolution disabled), **spaCy** DE/FR/IT (NER), **litellm** (LLM/embedding gateway).

### TypeScript side

- **pnpm**, **Nuxt 4**, **Nuxt UI**, **Tailwind**, TS strict.
- **hey-api** (`@hey-api/openapi-ts`) generates the typed client from the committed OpenAPI spec, with the **Pinia Colada plugin** generating query options and mutations. CI regenerates the spec from FastAPI; frontend CI must break when backend schemas change. End-to-end typing chain: SQLAlchemy -> Pydantic -> OpenAPI -> hey-api -> Pinia Colada -> Nuxt UI.
- **Pinia Colada** for data fetching, staleTime tuned to pipeline cadence (5-15 min). Caution: its SSR/hydration path is younger than the rest of the stack; test it on the SEO-critical feed and story routes first. Fallback per route: `useAsyncData` with the hey-api SDK directly. Both consume the same generated client.
- **@nuxtjs/i18n**, locales de/fr/it, prefix routing (`/de/story/...`), hreflang alternates. No English at launch.

### Deployment

- **One Infomaniak VPS + Docker Compose** is the correct architecture, not a compromise: batch pipeline plus read-mostly site, no scaling problem. Start 8 GB RAM / 4 vCPU, Ubuntu LTS. Sovereignty (data and compute in Switzerland) is part of the product pitch.
- Compose services: `caddy`, `postgres`, `qdrant`, `api`, `web`, `dagster-webserver`, `dagster-daemon`, `dagster-code`. Dagster UI never public: behind Caddy basic auth on ops.unbubble.ch or WireGuard only.
- CI/CD: GitHub Actions, images to GHCR, deploy via SSH + `docker compose pull && up -d`. Explicit deploys, no Watchtower.
- Backups: nightly `pg_dump` to Infomaniak Object Storage. Qdrant is not backed up: vectors are derived and rebuilt via one Dagster backfill.
- **Dagster's run and event storage lives in its own database** (`unbubble_dagster`), not alongside the application tables. Sharing one database makes Alembic autogenerate treat Dagster's ~20 internal tables as unknown and propose dropping every one of them. Alembic's `include_object` filter enforces the same boundary a second time.
- Dagster schedules are defined with `default_status=RUNNING`. The Dagster default is STOPPED, which means a fresh deployment silently does nothing until someone clicks a toggle.
- Secrets: `.env` on the server, outside git.
- **Operations lessons from the 2026-08-27 audit — the pipeline had not run on its schedule since 23 August, and every container reported healthy throughout.** Four facts, each a rule now:
  - **The `DefaultRunLauncher` cannot notice a dead run.** Run workers are child processes of the `dagster-code` gRPC container; a restart or image recreate orphans whatever is running, the run stays `STARTED` forever and keeps its `max_concurrent_runs` slot. `run_monitoring` does not help — the launcher never implements `check_run_worker_health` (base class returns `False`), so it only catches runs that never *start*. Four zombies from 23 August held all four slots for four days with 69 hourly runs queued behind them; recreating the container on the 27th made two more in a minute. **Cancel in-flight runs before recreating `dagster-code`**, and treat `QUEUED` age as a health signal. The durable fix is `DockerRunLauncher` (dagster-docker), which does implement the health check.
  - **`docker compose up -d` does not rebuild.** Config is bind-mounted and picks up edits instantly; code is baked into `unbubble-pipeline:latest` and does not. The three Dagster containers ran an image from 24 August for two days while the API and web images were rebuilt around them — no Qwen, no fence fix, no `exclude_pattern`, so the first scheduled run after the un-jam ingested 25 NZZ am Sonntag URLs under `nzz` (deleted). Use `make stack` (`--build`) or rebuild `dagster-code` explicitly after any Python change.
  - **Models and hosts, as of 2026-08-28:** `deepseek/deepseek-v4-flash` via OpenRouter for every stage, thinking off, priced from the response in USD. Chosen by a same-story A/B against GLM 5.3 flash (raised by the triage at every temperature: truncation, CJK fragments, repetition) and Qwen 3.5 flash (no usable output): DeepSeek approved 6 of 6 at $0.005–0.012 a story. Four switches in one day taught that on OpenRouter the *host* matters as much as the model: one host returned empty bodies, another literal placeholders, latencies ranged 0.5–35 s for the same call. Hence `require_parameters`, per-model `order`/`ignore` lists, `max_tokens` on every structured call, a placeholder-refusing perspective schema, and prompts ordered stable-prefix-first with `cached_prompt_tokens` recorded per call. Details in `docs/runbook.md`.
- **Every `OPENAI_*` variable the code reads must be forwarded in the compose `python-env` anchor.** `OPENAI_MODEL_NAME` was not, so containers pointed Infomaniak's URL at the Apertus model name while host-side `uv run` (which reads `.env` directly) used Qwen. Two different models, one config file.
  - **Runs now execute in their own containers (`DockerRunLauncher`, since 2026-08-27 deploy #5/#6).** The daemon starts them with `dagster api execute_run` *directly*, not via `uv run`, so the image must have `/app/.venv/bin` on `PATH` — the first launched runs died at container init with `exec: "dagster": executable file not found`. The launcher implements `check_run_worker_health`, which is what finally lets run monitoring fail a run whose container is gone.
  - **`dagster asset materialize` from the host bypasses the run queue.** Four days of manual runs kept `make ingest-status` and `make health` looking perfect while the scheduler was wedged. `make health` *would* have said STALE on the first evening — nothing runs it, and Sentry has no DSN. Detection exists; alerting does not.
- Hardening: SSH keys only, ufw, fail2ban, unattended-upgrades, container resource limits, healthchecks, external uptime monitoring on `/` and `/api/health`.
- **Failures are loud, and every swallow is approved in writing (`docs/decisions/0010`).** A misconfiguration fails at startup (`Settings._guards`, the API's `assert_ready`); a service response is shape-checked, not trusted; an asset that attempted work and achieved none is red; per-item degradation is counted into run metadata, never dropped. `BLE001` is a lint error, so a blind `except Exception` needs `# noqa: BLE001  # <why, and where it is made visible>` — that comment *is* the approval. The audit that produced this found 49 hidden failures; the worst was that four independent nulls could disarm the daily spend cap.
- **Operating surface, as of 2026-08-27** (details in `docs/runbook.md`): two scheduled lanes — `ingest` at :07/:37 and `synthesise` at :12 — each limited to one run at a time by a queue tag and a schedule guard that skips ticks while its lane is busy; `make deploy` builds SHA-stamped images, cancels in-flight runs, recreates and verifies the running SHA; `make health` reads Dagster's own run table (queue age, zombies, last success per lane) and today's spend against a CHF 25 cap that the LLM assets honour; `ops-monitor` sends `make health` problems to Telegram every 15 minutes; `make ops ARGS="backfill --limit N --max-usd X"` is the only sanctioned way to re-synthesise in bulk; three asset checks (NZZ am Sonntag exclusion, stories have members, published stories are synthesised) run beside their assets. The weeks-scale guards — log rotation on every service, image pruning in `make deploy`, a free-disk line in `make health` — are in `docs/runbook.md` under *Disk and growth*; all three were missing until the 2026-08-27 audit asked what fills a VPS disk in week three.
- **Sentry** or self-hosted GlitchTip for Python and Nuxt. Silent pipeline failures are stories that never publish.
- Postgres full-text search suffices for MVP search. No Meilisearch/Typesense until users ask.

---

## 6. Data model

Core structural decisions: newsroom vs masthead separation, the display/analysis split, versioned append-only syntheses, provenance on every score, disposable clusters vs stable stories.

```
owner               publishing house / holding
  id, name, legal_form, notes_md          ownership research lives here
  ownership_type      'public_broadcaster' | 'listed_company' |
                      'private_company' | 'foundation' | 'cooperative'
                      The same fact as legal_form, bucketed. legal_form reads
                      well ("Aktiengesellschaft (Familienbesitz)") and cannot
                      be filtered on; this can.
  for_profit, publicly_traded
  controlled_by       Named only where control sits with a small, nameable set.
                      Empty for a broadly held company, because "the
                      shareholders" tells a reader nothing.
  shareholders jsonb  [{name, percent?, note?}] -- rendered as a bar, because a
                      share split is a quantity. A holder with no published
                      percentage still appears, hatched: Swiss AGs need not
                      publish a share register, so "not disclosed" is the
                      commonest honest answer and the chart must be able to
                      say it.
  key_people jsonb    [{name, role, wikidata_qid?, note?}] -- public record
                      only. QIDs are hand-verified and never matched by name.
  ties jsonb          co-holdings with other publishers we track. An empty list
                      is a checked emptiness, not an unresearched one.
  wikidata_qid, logo  CC0 facts and a Commons logo with its credit

newsroom            the actual editorial unit
  id, name, owner_id -> owner

outlet              the masthead readers know
  id, newsroom_id -> newsroom
  name, slug, url
  language           'de' | 'fr' | 'it'
  region             optional ('ZH', 'Romandie', ...)
  paywall_model      'free' | 'metered' | 'hard'
  cadence            'daily' | 'weekly'   weeklies are expected to go quiet

outlet_rating       never a bare number, always with provenance
  id, outlet_id -> outlet
  dimension          'left_right' | 'factuality' | 'quality'
  value              e.g. -79 .. +59
  scale              'foeg_-100_100' | 'mqr_2024' | ...
  source_citation    study name, exact measured title, year, URL
  valid_from, valid_to

feed
  id, outlet_id -> outlet
  url, kind ('rss'|'sitemap'), active, etag, last_modified
  crawl_delay_seconds              honours robots.txt Crawl-delay
  consecutive_failures, last_error isolate a broken source, keep the rest
  config jsonb                     sitemap traversal options:
                                   child_pattern, max_children, lookback_days

article
  id, outlet_id -> outlet, feed_id -> feed
  url (unique), canonical_url
  title, teaser                    display-safe, public preview <= 400 chars
  language, published_at, fetched_at
  is_opinion                       classified by Apertus Mini
  paywalled                        what the publisher does, NOT "we got little"
  is_syndication_primary           the copy chosen to represent its group
  syndication_group_id             nullable
  fulltext_status                  'fetched' | 'teaser_only' | 'purged'
  gists jsonb                      one-line gist in the other two languages
                                   (from Stage 1 extraction)

article_content     ANALYSIS STORE. No API schema, no API code path. Ever.
  article_id -> article (PK)
  fulltext
  purge_after                      published_at + 30 days (default)
                    No `extracted_entities`: the entity boost computes spaCy
                    output at scoring time and never persisted it, so the
                    column was written by nothing for its whole life and was
                    dropped on 2026-09-10. The boost itself defaults to 0.0
                    (4.4), which is why nobody noticed.

cluster             raw clustering output, mutable, recreated by backfills
  id, window_start, window_end, params_hash

cluster_member
  cluster_id, article_id, similarity

story_article       mutable working membership for the next release
  story_id, article_id, added_at
                    Clustering may add members here. The API never reads this
                    table; release publication snapshots it below.

story_commentary    articles about the story's subject that are not reports of
                    its event. A SEPARATE TABLE, and the separation is the
                    point: the gate counts newsrooms through story_article and
                    the page shows both counts as its transparency feature, so
                    nothing here may touch either number. A commentary is
                    context, not coverage.
  story_id, article_id
  topic_similarity  bi-encoder score -- how close in subject
  event_score       reranker score, the higher direction. Kept to prove the
                    link never crossed rerank_threshold: anything that did
                    belongs in story_article instead.
  added_at

story               a cluster promoted past the gate; the stable public unit
  id, cluster_id -> cluster
  slug (language-neutral), status  'candidate'|'published'|'held'|'retracted'
  source_revision                  monotonic working-input version
  published_release_id -> story_release
  newsroom_count                   denormalized at promotion; distinct
                                   newsrooms, syndication groups collapsed
  language_coverage                e.g. ['de','fr']
  first_published_at
  topic_tags text[]                plain tags for MVP; a real `vote` entity
                                   comes with Abstimmungs-Mode post-MVP

story_release       immutable public version; one atomic pointer switch makes
                    its sources and three syntheses visible together
  id, story_id -> story, version, source_revision, created_at
  language_coverage, topic_tags    copied from working state at release

story_release_source
  release_id, article_id, is_commentary
  topic_similarity, event_score   present only for commentary

story_merge         log table for "these two stories are actually one"
  id, from_story_id, into_story_id, reason, created_at

synthesis           versioned, per language, append-only, never overwritten
  id, story_id -> story
  release_id -> story_release      null until atomically released
  language           'de' | 'fr' | 'it'
  version
  model, prompt_version            prompt_version = hash of prompt file
  input_snapshot jsonb             exact structured extracts fed to Apertus
                                   (extracts, not full articles, so retention
                                   holds while syntheses stay reproducible)
  output_md                        the comparative perspective text
  claims jsonb                     [{claim, outlet_ids, quote?}]
  status             'draft' | 'published' | 'rejected'
  created_at

synthesis_review    the eval harness
  id, synthesis_id -> synthesis
  reviewer, faithfulness (1-5), notes, created_at
```

Rules the contractor must respect:

- The gate counts distinct `newsroom_id` through outlet -> newsroom, with syndication groups collapsed. Denormalize onto `story` at promotion and display both article and newsroom counts.
- Re-clustering may propose merges into existing stories (logged in `story_merge`) but never deletes or silently changes a published story, its slug, or its URL.
- Clustering and commentary modify working state only. Publication locks the story, verifies all three syntheses still describe its current `source_revision`, snapshots the exact reader-facing sources, and atomically moves `published_release_id`. The API reads only that immutable release. A failed or superseded build leaves the previous release unchanged.
- Qdrant point payload: article_id, outlet_id, language, published_at only. Nothing display-worthy, nothing full-text.
- Labeled reference data (rating dimension labels, topic tags, later the vote entity) carries trilingual names as an i18n jsonb on the row: `{"de": ..., "fr": ..., "it": ...}`.

---

## 7. The synthesis pipeline (the heart of the product)

### 7.1 Two stages, extract once, synthesize per language

Do NOT generate one language and translate. Instead:

**Stage 1, per article** (Apertus 8B or Mini, in the article's language): structured JSON with key_claims[], frame (e.g. "costs", "EU relations", "security"), tone, one notable quote (optional), is_opinion, and one-line gists in the other two languages. Pydantic-validated; one retry with the validation error in the prompt, then flag to dead-letter.

**Stage 2, per story, three calls** (Apertus 70B, one per output language): identical input each time, only the output language differs. Input: the story's Stage 1 extracts in their original languages (Apertus reads DE/FR/IT natively; original wording preserves nuance), plus outlet metadata and ratings with citations. Output: the synthesis in the target language plus the `claims` structure.

### 7.2 Fixed output structure (enforced by prompt)

1. **What it is about** (Worum es geht / De quoi il s'agit / Di cosa si tratta): 2-3 sentences of shared facts all outlets agree on.
2. **Perspectives**: per newsroom (not masthead), one short paragraph on framing, max one attributed quote in its original language with a translation in parentheses. Example register: "NZZ rahmt die Vorlage primaer als Kostenfrage (quote), waehrend Le Temps die Europapolitik ins Zentrum stellt."
3. **Blind spots** (Was fehlt): which language region or political side has not covered the story, or covered it thinly. This section is unique to unbubble.
4. **No conclusion, no verdict.** The prompt explicitly forbids judging who is right.

### 7.3 Guardrails (mechanical, not LLM-judged)

Post-generation validation on every synthesis:

- Every outlet named in the output exists in the input extracts. A hallucinated "Blick schreibt..." is the worst possible failure mode.
- Quote length <= 25 words, and every quote is actually present in the source extracts.
- Output language matches the requested language.
- Two validation failures -> the synthesis is rejected and flagged for review. An existing story stays on its previous complete release; a new story remains private until a valid three-language release exists.

### 7.4 Versioning and evaluation

- Prompts are files in `prompts/` (e.g. `synthesis_v3.md`); their hash goes into `prompt_version`. Prompt improvements are shipped as backfills generating new synthesis versions; old versions keep their reviews. Review scores decide whether v(n+1) beat v(n). No vibes-based prompt changes.
- Every LLM call logs cost and latency to Postgres — in **USD** since 2026-08-28 (`llm_call.cost_usd`): models are reached through OpenRouter, which returns the exact cost on every response (`usage.cost`, requested via `usage.include`), so no rate table is maintained for them; `pricing.RATES` is the fallback for gateways that report nothing.
- Publication policy: launch in "human approves everything" mode via the review UI. Relax to auto-publish (validation passed + rolling faithfulness average high, still spot-reviewed) only when the numbers justify it. Credibility is the one asset that cannot be rebuilt after a public screwup.
- **Revised 2026-08-28, owner's decision: LLM triage, human on exceptions.** "Human approves everything" assumed ~30 stories a day; the pipeline produced 284 synthesised stories in one day and a 208-story queue the morning after a bulk approval. An LLM now reads each story's three syntheses against the Stage 1 extracts and the coverage list (`prompts/review_v1.md`, `synthesis/triage.py`) and records `approve` or `raise` per draft; approved stories publish immediately, raised ones go to Telegram with the reason at the top of the card. The mechanical guardrails remain the hard floor. `UNBUBBLE_REVIEW_AUTO_PUBLISH=false` restores the old policy without removing the triage. Raise rate is in `make health`; the prompt hash travels with every verdict so changes are measurable.
- **Only complete story releases are served.** A new story stays private until its first three-language release. For an existing story, source changes build beside the last release; readers keep seeing that internally consistent version until the replacement atomically commits. A synthesis may never be shown with article cards from another release.

---

## 8. Frontend and product surface

### 8.1 Trilingual by construction

- All UI chrome, syntheses, and methodology content in DE/FR/IT. Prefix routing, hreflang alternates linking the three versions of each story, language-neutral story slugs.
- The language switcher preserves the current page (same story, other language).
- The reader's language does NOT filter the feed by default. The default feed shows the whole country; that is the product thesis. A filter exists but is opt-in.

### 8.2 The story page (the centerpiece)

- Synthesis in the reader's language, structured as in 7.2, with source chips: tapping a claim reveals which articles back it (rendered from `claims` jsonb).
- Member articles listed with the headline **in the reader's language first**, the newsroom's own original underneath it (tagged with its language code), and a one-line gist below that. This reverses the original rule, which showed only the untranslated original on the argument that seeing the actual French headline is part of the bubble-breaking experience. Half of that is right and the other half backfires: a reader who does not read French gets nothing from a French headline and stays inside exactly the bubble this product exists to open. Both, in that order, does the job — you understand what the newsroom said, and you can see that it said it in French. Translations come from Stage 1 (`article.title_translations`), preserve the newsroom's angle rather than neutralising it, and fall back to the original whenever a slot is missing or fails its language check.
- Per outlet: lean badge with citation tooltip ("according to foeg 2023, scale -100..+100"), owner, paywall marker.
- "X Artikel, Y Redaktionen" syndication transparency.
- Outbound links styled as the primary action. Reading the original is the conversion metric, not time on unbubble.

### 8.2b The front page

**Nothing is a fixed slot, and no story appears twice.** The page was a set of named slots filled in priority order, which failed in both directions: on a small corpus the later sections came back empty because the specific ones consumed everything, and one story appeared three times — 21 slots holding 13 distinct stories. A reader scrolling past the same headline three times does not read it as a thorough facet, they read it as a page that cannot count.

Placement is now two separate decisions, and keeping them apart is what makes a section's contents explainable:

1. **Which stories reach the page**, balanced across seven coverage classes — `all_sides`, `left_lean`, `right_lean`, `left_only`, `right_only`, `centre_only`, `unrated` — round-robin, most relevant unpicked story from each in turn. **This is the load-bearing part.** The Weltwoche publishes on all seven weekdays and the WOZ on one, so ranking by relevance alone fills the page with right-only stories — not because they matter more but because there are more of them. A product about media bias cannot let the highest-volume outlet set its agenda by volume. A class that runs dry donates its slots; balance is a target, not a quota enforced against reality. The page prints its own balance counts, because that claim is worth more as a number a reader can check than as a promise here.
2. **Where each story goes**, from a fit score per (story, section) where **zero is a hard exclusion, never a low score** — a story the left did cover can never appear under "the left is not covering this", however empty that section is.

Relevance is recency (exponential, 36-hour half-life), prestige and reach. Prestige is the **best** quality score among covering outlets, not the mean: one deeply reported piece is what makes a story worth a click, and averaging lets a swarm of commodity coverage drag down a story the NZZ also carried. Unrated outlets count neutral rather than zero, or the public broadcasters get pushed off the page on a number nobody published about them. Reach saturates at eight newsrooms — one against four is niche against national, eight against eleven is noise.

Distribution is best-fit then rebalance: everyone to their highest-scoring section, then while any section holds two more than another, move the story that *loses the least* fit. Two earlier designs are recorded in `unbubble_core.frontpage` because both looked right and each failed a test: draining "protected" sections first turned protection back into priority, and least-loaded-section-first balanced well but placed badly — a rare section, being empty, gets first pick and takes a story that fitted a later section far better.

Layout: hero (most relevant **and at most 24 hours old**, because prestige and breadth outlive the recency term and a page headed by last week reads as abandoned), then the broad stories as a horizontal carousel, then the two blind-spot sections **vertical and side by side, left on the left**. Stacked pages apart they are two lists; level with each other they are the comparison this product exists to make. Then the rest. Each section has its own cap rather than a shared one — 12 for `latest`, 6 for the broad row, 2–4 elsewhere — totalling 41 plus the hero, and every row states how many it left out, because a capped row that looks complete is a quiet lie about how much coverage exists. The count a reader sees is `len(PAGE_BLOCKS)`, **six**, not the ten sections: the two blind spots render as one side-by-side comparison and the language sections share one ground. The methodology page said seven for a while, because it counted the blind-spot pair twice.

**Three changes on 2026-09-10, each measured before and after.**

- **Every section renders every day.** A one-facet-per-day rotation hid stories that fitted a section perfectly — a French-only story landed in `latest` on any day the language facet was not drawn — and the owner wants the page's own structure to be the same every morning. The page grew from ~30 slots to 42.
- **`public_only` is gone.** "Only the licence-funded broadcasters covered it" had **4 qualifying stories in the entire 294-story published corpus**, against a cap of 4. Three of fifteen newsrooms are public broadcasters, so the row was structurally near-empty rather than temporarily thin, and no window or cap change reaches it. Its `ledger` layout went with it.
- **Scarce sections no longer age out at all.** They had a seven-day window against the general 72 hours, on the theory that those pools refill weekly. Measured, the window was not the constraint: at any age the corpus holds ~50 single-voice and ~45 right-blind-spot candidates, while seven days left **one of each** and both rows rendered empty. Removing the limit took the page from 29 filled slots to 38, with `unique_perspective` going 0 → 4 and `latest` 4 → 12. The general window still governs everything else, because the failure it guards against — a page headed by last week — is real. The justification is the one already in the copy: a blind spot does not stop being one after a week.

Worth keeping in view: the remaining gaps are ordinary recency on a thin corpus, not design. Publication is gated by review throughput, so on any given day fewer stories exist than the page has room for.

**Where the fög scale is cut is unbubble's decision, not the study's**, and it is stated on the methodology page. At ±15 the eight measured titles fall out as one left (WOZ −79), five centre (blick.ch −14 … SRF −1) and two right (nzz.ch +17, Weltwoche +59). Two consequences follow and both are recorded in tests:

- **Only one tracked title is left of the cut**, so no left-only story can exist under the two-rated rule and the section showing them stays honestly empty until a second is tracked.
- **Centre coverage alone is not a blind spot.** It used to qualify, which was harmless when two titles were centre and useless once five were: most stories became centre-only, and centre-only satisfied "the left is not covering this" *and* "the right is not covering this" at the same time. Both sections filled with identical stories under opposite captions. A blind spot now requires the other side to actually be present.
- **And the other side must be at least as present as the centre.** Requiring it merely to be *present* was not enough. With five of eight rated titles in the centre, "the left is not covering this" stayed true of nearly everything: **77 stories qualified and 41 published**, headed by Trump/Iran and Nord Stream pieces carried by eight rated newsrooms — a claim the byline list printed directly beneath it disproves. The alternatives were measured rather than argued (qualifying / published): centre allowed 77/41, centre ≤ 1 18/1, **other side ≥ centre 23/4**, other side > centre 5/1, no centre at all 2/0. The chosen rule is the weakest one that still states something true — *this is more a right-side story than a centre one, and the left is absent* — and it balances best against the mirror section's 11.
- **The centre rule stands, and the alternative to it was measured and rejected.** 1.4 wants a story covered by the centre *and* the right to surface for a left reader, excluding only centre-only, which is looser than what ships. Measured over 234 stories (published / all):

  | rule for `for_the_left` | `for_the_left` | `for_the_right` |
  |---|---|---|
  | left absent, some right present | 43 / 77 | 34 / 103 |
  | left absent counting a *moderate*-left band too | 12 / 36 | 34 / 103 |
  | **plus right ≥ centre — what ships** | **3 / 19** | **12 / 49** |

  The middle row needs Blick in a **left** band rather than the centre, which is
  the five-band display that 1.4 records as built and rolled back: one outlet in
  either moderate band did not justify two more categories. Without the bands the
  middle row and the first are the same expression, so the centre rule is what
  keeps the section honest — drop it and the section is back to 41 published
  stories headed "von links nicht berichtet" over a byline list naming Blick,
  Tages-Anzeiger and Le Temps.

  Worth knowing if this is revisited: the two rules are not both available. Either
  Blick counts as left — and then Blick coverage alone disproves the heading, no
  centre rule needed — or it counts as centre and the centre rule is required. The
  failure mode is taking the looser rule while Blick is still centre.

- **That rule existed in two places and they disagreed.** The card badge derived it in the API from bucket counts alone, keeping only the two-rated floor, so "Für Linksleser" rendered on **all nine cards of the big-stories row**, several of them carried by five centrist newsrooms and one right-rated one. Same drift `LeanScale` produced with the threshold, and the same fix: one predicate, `ratings.is_blind_spot`, called by both the section fit and the badge.

**The threshold is served, never assumed by the client.** `LeanScale` kept its own ±10 default, so moving the cut left every badge reading "Mitte" inside an axis still shaded as "links". Deriving the same boundary in two places is the drift `unbubble_core.ratings` exists to prevent, and the frontend was the second place.

### 8.3 Other pages

- **Publisher profiles**, one per house: who controls it, in what legal form, which newsrooms and mastheads answer to it, and who it co-owns things *with* — concentration is not only what a house owns outright, and co-holdings with the competition are the part a masthead never shows you. Ownership renders as a proportioned bar rather than a sentence, with undisclosed holdings hatched. A foundation gets no bar at all: it has no owners, and rendering one would say it owns itself. Every claim travels with its source, and the source order that worked is **Impressum for the newsroom, investor relations or the annual report for the ownership**, with medienmonitor as a stale map only — its data was up to three years old on every house checked, and NZZ's own Art. 322 declaration lists two German subsidiaries because the declaring party is the operating company, not the group.
- **Source filters** on ownership type and quality, persisted to the reader's browser. Filtered sources are **dimmed and sorted last, never removed**: a product whose thesis is that you should read across your bubble cannot ship a control that builds a tighter one. An empty filter means everything, and unrated titles pass a quality threshold unless the reader excludes them.
- Outlet profiles: ownership, ratings with citations, what unbubble does and does not claim, recent articles. This doubles as the transparency layer and the answer to "who are you to call NZZ right-leaning" (answer: we do not, the study does).
- Methodology page in three languages: the foeg scale, the newsroom gate, exactly what the AI does and does not do.
- Impressum, privacy (nDSG; minimal or no analytics, self-hosted Plausible at most), contact, visible feedback channel.
- Internal (authed): review UI (7.4), dead-letter queues, story merge proposals, weekly quality report.

---

## 9. Implementation plan

Detailed acceptance criteria per phase are in the companion document
`docs/unbubble-implementation-plan.md`, which now covers Phases 5 to 10 and the
measured running costs; summary here.

- **Phase 0 (week 1), walking skeleton — DONE:** monorepo (uv + pnpm workspaces, strict tooling, CI to GHCR), VPS provisioned and hardened, full Compose stack deployed with placeholder app, Caddy TLS on unbubble.ch, Dagster UI secured, nightly pg_dump from day one. Deployment is never a big-bang event.
- **Phase 1 (weeks 2-3), ingestion — DONE, except Sentry:** schema v1 + Alembic, seed data as YAML, rss_poll / sitemap_poll / fetch_fulltext / retention assets, robots.txt and rate-limit compliance, paywall detection. First real run collected 1666 articles across DE/FR/IT from all eleven outlets. Sitemap ingestion turned out to be a primary path rather than a WOZ/Weltwoche fallback. Error tracking is deferred until Sentry vs GlitchTip is decided (open item 6); the hooks exist and no-op without a DSN, so pipeline health currently comes from the Dagster UI and `make ingest-status`.
  - Paywall detection is layered and conservative: the publisher's own `isAccessibleForFree`, then structural markers, then an explicit subscribers-only phrase in DE/FR/IT, then length against the declared model. The phrase layer exists because Weltwoche served 1623 characters of navigation chrome ending in "nur für Abonnenten zugänglich", which cleared the length threshold and was stored as though it were an article.
  - Extractions under 600 characters are not stored at all. Blick's video pages yield 180-390 characters: not paywalled, simply too thin to earn a retention window. Keep `paywalled` meaning what the publisher does.
- **Phase 2 (weeks 4-5), clustering — SUBSTANTIALLY DONE:** benchmark run and decided (4.3), embed / syndication_detect / cluster_stories / story_gate assets implemented, `make stories` for eyeballing. Over one real news day: 13 stories, 5 cross-language, 2 spanning all three languages, syndicated copies collapsed. Genuinely good stories include Swiss asylum returns to Italy (5 newsrooms, DE/FR) and Travail.Suisse's wage demand (DE/FR/IT).
  - **Cross-encoder reranking closed the quality gap.** The first implementation produced 13 stories of which 4 were incoherent; adding a reranker gave 29 stories, 18 cross-language, 9 in all three languages, and no incoherent clusters. Details and numbers in `docs/decisions/0002`.
  - **Tuned** on 72 hand-labelled pairs reweighted to the real score distribution: `rerank_threshold` 0.35 → 0.15 (the old value discarded ~47% of genuine pairs) and, more importantly, the average-linkage split was still computing distances from *cosine* — silently undoing the reranker's decisions, breaking one Kushner story into two clusters and a fatal-accident story into three. It now splits on reranker distance. Result: 54 stories, 37 cross-language, 14 in all three languages.
  - **Still to do:** evaluate over a full news week rather than two days. Note the reranker score is not monotonic (the 0.10–0.20 band is 78% same-event, 0.20–0.35 only 56%), so it must not be treated as a calibrated probability.
- **Phase 3 (weeks 6-7), synthesis — SUBSTANTIALLY DONE:** Apertus 70B reached via the Public AI Inference Utility (`docs/decisions/0007`), Stage 1 + Stage 2 assets, mechanical validation, append-only versioned syntheses with frozen input snapshots, prompts as versioned files, cost logging in `llm_call`. Trilingual output is good: real per-newsroom differentiation, correct section order, no verdict.
  - **The prompt iteration is measurable**, which is the point of hashing prompts: acceptance across three versions of `synthesis_v1` went 44% → 50% → 100% on the same stories, and the versioned append-only design meant each rerun added a version rather than overwriting one.
  - **Quotes were the whole difficulty.** Two guardrail holes had to be closed before the pass rate moved. First, quotes were checked against the *pooled* text of all sources, so a real sentence moved from one newsroom to another passed — Apertus did exactly that, attributing an RTS quote in French to SRF. Second, and more subtly, the model was condensing our own Stage 1 `key_claims` into plausible-looking quotations. Claims are unbubble's paraphrase, so quoting one attributes wording to a newsroom that never wrote it. Only `notable_quote` is verbatim, and it is now the only quotable material; an outlet with none is explicitly marked unquotable.
  - **A third hole: prose was never checked.** The guardrails validated `outlet_slug` fields but never read the text, so the model could name any outlet it liked in a paragraph. It copied an example sentence out of the prompt — naming NZZ and Le Temps in a story about the SRG president — and validation passed it. Outlet names that did not cover a story are now rejected in prose too, minus a documented list of names that are also ordinary words (`Blick` is German for glance).
  - **Still to do:** ten stories reviewed by a human for faithfulness (Phase 5's review UI), and neutral slug generation (`docs/decisions/0006`).
  - **Prompts v2 (`extract_v2`, `synthesis_v2`), and what the model does and does not see.** Stage 1 always saw article *full text*, not just the teaser — but capped at 6000 characters, which truncated 22 of 773 story members, and those are exactly the long features where framing lives. Raised to 20000 (corpus mean 2542, max 56101), so the cap now binds on almost nothing while still stopping one pathological page from eating a batch. **The real limit is paywalls, not the cap: 197 of 970 story members are teaser-only, and NZZ is 55 of 55.** For a measured pole and a quality anchor, the bias analysis is reading a teaser. That cannot be fixed by engineering — circumventing a paywall is a hard no (CLAUDE.md 2.1) — so it is a licensing conversation (Phase 6) or a permanent, disclosed limitation.
  - **Stage 1 gained `headlines`, `diction` and `omissions`.** `headlines` is the reader's-language headline per article. `diction` is how a piece *argues* as against how it sounds, and `omissions` is what it leaves out — together the evidence for the "by language" and "what is not said" axes of the story insight. Both taught the same lesson twice over: **a specimen answer in a prompt gets copied.** The first `diction` example produced the identical sentence for almost every article, including a phrase about casualty figures on a story about an opinion poll. Replaced with questions to answer rather than a sentence to imitate, and the field immediately started varying per article and per language. `omissions` needed the same treatment plus explicit permission to return nothing.
  - **Stage 2 gained `insight`,** the lead paragraph: what happened, then where the coverage divides — by content, by register, and by what is unsaid — naming newsrooms as it goes, rendered with each publisher's favicon inline. Two guardrails specific to it: no quotation marks (a quote there carries no slug, so nothing can verify who said it), and it must name at least two covering newsrooms. The naming rule exists because the model's default is "die deutschsprachigen Redaktionen betonen…", which a reader cannot check and we cannot verify. Naming is always available — "A, B und C berichten übereinstimmend" names three and claims no divide — so the rule cannot push the model into inventing a disagreement.
  - **Validation now distinguishes false from merely weak.** A hallucinated outlet, a moved quote, the wrong language or a false blind spot vetoes the whole synthesis: a document containing a lie cannot be part-published. A failure of the insight's own quality bar clears *that field* and publishes the rest, because vetoing everything threw away good perspectives and blind spots over a lead paragraph that named nobody — and the page already falls back to the shared-facts section, which is what it showed before the field existed. Guardrail failures also get one retry with the errors fed back, which is what CLAUDE.md 5 specifies for LLM output and what the schema path already did; without it a guardrail was a one-strike rejection.
  - **The region check had to be narrowed before it was usable.** Its first version fired on "Keine Sprachregion ist ohne Berichterstattung" and "aucune région ne manque de couverture" — sentences asserting the *opposite* of a blind spot — and rejected two of three otherwise-perfect syntheses. A guardrail that punishes the most accurate phrasing available teaches you to ignore it. It now requires a negation governing a noun of *existence* (`Berichterstattung`, `Artikel`) beside the region name, and excludes negations governing the word "region" itself. `Redaktion` was dropped from the noun list on purpose, because "keine Redaktion nennt die Kosten" is a claim about content; the resulting known miss is recorded in a test so the trade-off stays a decision rather than a surprise.
  - **Headline translation needed its own call.** Asked for as one field among ten, the 70B model reliably translated the Italian slot and returned the untouched French original in the German slot, in the same response, and kept doing so after the instruction was sharpened twice and a self-check added. `translate_headline` now fills only the slots Stage 1 could not, one focused call per gap, so a correct extraction costs nothing extra. Slots that come back identical to the original, or that `langid` positively identifies as the wrong language, are discarded rather than shown — a French string presented as the German headline is worse than none.
  - **A fourth hole, found after ratings-with-citation shipped: a blind spot can be false.** A synthesis said "keine Berichterstattung aus der Romandie" while RTS Info sat three paragraphs above it in the same output, covering the story in French. The guardrails checked outlet names and quotes but never checked the one claim this section exists to make. Fixed two ways: `stage2.coverage_breakdown()` now tells the model, per language region, exactly which newsrooms covered the story (syndication collapsed) and instructs it that "keine Berichterstattung" is only sayable for a region listed with zero — inference from the extracts was what produced the false claim in the first place. And `validate_synthesis` gained a mechanical check: a region mention within 80 characters of a negation word ("keine", "aucune", "nessuna", ...), for any region `story.language_coverage` says is genuinely covered, fails the synthesis. Same principle as the outlet-name and quote checks, applied to regions.
- **Phase 4 (weeks 8-10), API + frontend — SUBSTANTIALLY DONE:** display-safe read endpoints, committed OpenAPI spec, hey-api + Pinia Colada client generation wired into CI, trilingual Nuxt app with the story page as specified, SSR on feed and story routes, outlet profiles, methodology and legal pages.
  - **The story page went through three shapes before settling.** First it split unbubble's framing paragraphs (Perspektiven) from the source list (Originalartikel) into separate tabs, which meant a reader had to hold one open in their head to check whether a framing matched its source. That was married into one card per outlet -- newspaper, headline, abstract and the fög score alongside unbubble's own reading of that specific article, labelled "Unsere Einordnung" so the two voices never blur (CLAUDE.md 1.3). The tabs became the two lenses this product actually offers over that one set of cards: **Politik-Bubble** (left/centre/right, unrated shown as its own strip rather than folded into the middle) and **Sprach-Bubble** (de/fr/it, an uncovered region stated rather than left blank) -- the cross-language dimension is the one no competitor offers and it deserves equal footing with the political one (CLAUDE.md 1.1). Grouping comes from `outlet.lean` and `outlet.language`, not from the synthesis, so both bubbles render even while a synthesis is still pending. Cards carry the publisher's own favicon (`outlet.favicon_url`, hotlinked exactly like preview images, discovered by hand once per outlet and recorded in `seeds/outlets.yaml`) and a real border and surface -- a hairline-only card blurred into the next one in a stacked column, and it was unclear where one article ended and the next began.
  - **"How many newsrooms covered this" was computed three times and disagreed.** The pipeline denormalised one number onto the story, the API summarised coverage from the articles, the browser grouped the same articles again for the source list — so a page could read "11 Artikel, 8 Redaktionen" above a filter counting eleven sources beside a sidebar saying seven, with one newsroom listed twice. The rule now lives once, in `unbubble_core.sources.group_sources()`, keyed by newsroom with syndication collapsed, and all three read it. The refactor surfaced a real bug, not just duplication: the old rule skipped an article whose syndication group it had seen, but a *later* article could still add that newsroom, so the count depended on database row order. Grouping in publication order fixed it and made the representative article meaningful — whoever published first, which the UI now marks.
  - **Read-inline embedding was tried and dropped.** Checked by hand against each outlet's response headers: only 6 of 11 outlets carried neither `X-Frame-Options` nor an enforced `frame-ancestors`, and the other 5 -- including SRF with a flat `DENY` -- refused it. A feature that worked for barely half the launch set, closed by default and requiring per-outlet header upkeep, was not worth keeping; `outlet.embeddable` and the component behind it were removed rather than left half-working. The outbound link is the only "read it" action now, which is also the simpler position to defend to a publisher (CLAUDE.md 1.3, Phase 6).
  - **The home hero is one full-width block, not a split panel.** The template it started from paired a text half with an image half, and on every lead story with no publisher-nominated image the image half was just the branded fallback wordmark -- which reads as an unfinished page, not a deliberate design. One headline at full width, with the coverage bar and region map underneath, carries the same information without the empty half.
  - **The map's shading is a share, not a count.** Six steps instead of three, because three could not distinguish "one of seven" from "five of seven" — and the reason for a share is stronger than legibility: unbubble tracks seven German-language newsrooms against two French and two Italian, so shading by raw count would leave the Romandie pale even when both titles tracked there covered the story, printing a gap in our own source list as indifference in Suisse romande. `Coverage.newsrooms_tracked` carries the denominator so the sidebar can state "1/2 Romandie" rather than leave the share unexplained.
  - **Story page order: abstract, then insight, then the bubbles.** The abstract runs 4–8 sentences and has to stand alone, because the reader has read none of the articles — telling them who framed what before telling them what happened put the interpretation ahead of the facts it interprets. The blind-spot section is generated and validated but no longer shown at the top: one line about a language region was crowding out the two things the page is for.
  - **The insight groups explicitly by measured position and by language region** — "rechts eingestufte Medien wie die Weltwoche", "in der Romandie berichten RTS Info und Le Temps" — with a named newsroom inside each group so the claim is checkable. Each extract block therefore states its `Einstufung` (links/Mitte/rechts/nicht eingestuft) and `Sprachregion` outright, rather than leaving the model to derive a bucket from a raw score and a threshold it cannot see. The measurement stays audible in the wording: "rechts eingestufte", never a bare "rechte Medien" in unbubble's own voice (CLAUDE.md 1.3).
  - **Newsroom names in the insight are links, not favicons.** Six logos inside one paragraph read as noise and competed with the sentence; emphasis and a link do the same job quietly.
  - **Cards in a bubble column sort by quality first, recency second.** Quality is the default because unbubble exists partly to reward deeply reported journalism (CLAUDE.md 1.3), and ordering by recency alone puts whoever republished an agency take most recently at the top of every column. Recency stays one click away, since on a breaking story it is the more useful order. Outlets the Jahrbuch does not rate sort *after* the rated ones rather than as zero: a missing score is an absence in our data, not a low mark, and ranking the public broadcaster last on a number nobody published about it would be exactly the unsourced judgement this product refuses to make.
  - **The score shows as stars with the citation in the tooltip.** Drawn with the ★ glyph and a clipped overlay, not an icon: lucide's star is a stroke shape rendered as a CSS mask, so a "filled" one still read as an outline and the whole scale was illegible at 12px. Stars are a reading aid — the exact value, the scale and the measured title are one hover away, so nobody has to decode a bare "6,6" and nothing is asserted without its source.
  - **Card meta is two fixed lines, not one wrapping row.** Outlet and age on the first, stars and owner on the second. Allowed to wrap, "Corriere del Ticino" plus "Fondazione Corriere del Ticino" pushed the age onto a second row while "Blick / Ringier AG" did not, so every card in a column started its headline at a different height and the grid looked broken.
  - **The UI says "Story", not "Geschichte".** German only: French already used *sujet* and Italian *storia* reads naturally, and widening a German-language instruction into the other two on a guess is how vocabulary drifts.
  - **Still to do:** a test user per language region walking the whole flow (browse, understand, click through, switch languages).
- **Phase 5 (week 11), quality loop — SUBSTANTIALLY DONE:** review over Telegram rather than a web UI, human-approves-everything publication mode, cost and latency priced per call, weekly quality report, `make health`. Acceptance still open: one full week fully reviewed, one data-driven improvement. The original "50+ reviews" was written when a review carried a faithfulness score; now that approval is a single binary tap the meaningful number is a week's decisions and the rolling approval rate they produce.
  - **Review is one tap, and the score was removed on purpose.** A reviewer who does not think a synthesis is good enough does not approve it, so asking for a 1-to-5 faithfulness score afterwards asks the same question twice and doubles the taps on a queue whose bottleneck is human attention. The signal that would ever justify auto-publish is the rolling approval rate. Approving publishes all three languages, so the other two are one tap away — it would be dishonest to make approving three languages easy and reading two of them hard.
  - **The bot speaks first.** Reply-only meant the queue advanced exactly as often as someone remembered it existed, which defeats the point of reviewing on a phone. It offers the next story after four hours of silence, with the clock running from the reviewer's *last interaction* rather than the last nudge, quiet hours 22–08 local (deferred, not dropped), and a restart earning a full interval of silence so a crash loop cannot ping.
  - **A stale card cannot act on fresh text.** A card is a photograph and its buttons act on live state. A story was queued with an empty Perspektiven section, the bug was fixed, the story was re-synthesised — and the old card still carried a Reject button that would have rejected the repaired text and, with two attempts already recorded, locked the story out of re-synthesis. Approve and reject now carry a digest of the draft versions the card was built from, re-checked on the tap.
  - **The queue counts work, not history.** Approving leaves superseded drafts at `draft` — syntheses are append-only — so counting any story with a draft re-queued every story ever approved: it reported 54 stories where 12 were real, and the draft it offered was then *older* than the published one. A language awaits review only when its newest draft is newer than its newest published synthesis, which still correctly re-queues a prompt backfill.
  - **Two guardrail lessons from reading actual cards.** The per-newsroom paragraphs come from their own calls and are attached after the main one returns — but a guardrail failure retries the *main* call, whose prompt no longer asks for perspectives, so taking the retry discarded all eight paragraphs and every other check passed because none of them looked. An empty Perspektiven is now a hard failure: without it a synthesis is an abstract and a blind-spot line, which is what any aggregator already gives you. And the card rendered raw outlet slugs — `**corriere-del-ticino**` — because the website looks the display name up itself, so the only rendering with slugs in it was the one a human reads before publishing.
- **Phase 6 (weeks 12-13), hardening + launch:** restore drill on a scratch VPS (documented runbook), resource limits and monitoring, Swiss IP lawyer session, publisher letters, UnbubbleBot transparency page, two weeks of seed content including one strong cross-language story, announcement in Swiss tech/media circles (the Apertus/sovereign angle is the press hook).

**Deferred post-MVP:** Abstimmungs-Mode with a `vote` entity (first priority after launch, target the next Abstimmungstermin), 20 Minuten and regional dailies as detection sources, accounts and bubble-nudges, Capacitor mobile app, fact-checking, digests, formalized foeg collaboration.

**Resources:** ~13 weeks solo at serious part-time; pipeline and frontend parallelize from Phase 4 with two people. Running costs: VPS CHF 30-60/month, inference in the tens of francs monthly at MVP volume, marginal storage/DNS. The scarce resource is human review time in Phase 5 (30-60 min/day during calibration).

---

## 10. Open items requiring decisions or verification

1. ~~Per-source RSS feed quality and paywall behavior.~~ **RESOLVED in Phase 1.** All eleven outlets ingest; see 3.2 and `docs/decisions/0005`. Two follow-ups remain: NZZ (16 items) and Le Temps (21) are feed-limited and would benefit from a sitemap-based second source, and Corriere del Ticino's sitemap lags roughly a day.
2. ~~Embedding model choice.~~ **RESOLVED**: mpnet, self-hosted (`docs/decisions/0002`). Reopens only if body text is embedded, where the 128-token limit would bind.
3. Pinia Colada SSR behavior on the SEO-critical routes (test early in Phase 4; per-route fallback defined).
4. Exact retention window (default 30 days; confirm with the lawyer in Phase 6).
5. mypy vs pyright (either is acceptable; pick one in Phase 0 and enforce).
6. GlitchTip self-hosted vs Sentry free tier (sovereignty vs convenience; owner's call). **Still open and now blocking:** Phase 1 shipped without an error-tracking backend, so a silently failing feed is only visible by looking.
7. Analytics: none vs self-hosted Plausible (owner's call, nDSG-compliant either way).
8. ~~Story slugs derived from one member article's headline.~~ **RESOLVED**: neutral slugs generated with Apertus and validated against invented proper nouns (`docs/decisions/0006`).
9. **Only one tracked title sits left of the ±15 cut** (WOZ, −80), and it distorts both blind-spot sections at once: `for_the_left` ("the left is absent") is nearly vacuous while `for_the_right` is nearly unreachable. No cut fixes both — measured across all stories, ±15 gives 73/0, ±10 gives 32/88, ±5 gives 11/115. The right side is *identical* at ±10 and ±15 because NZZ (+20) clears both, so the cut changes exactly one bit: whether Blick (−12) counts as left. **Moving it was rejected** — a "links" badge on Blick is precisely the unsourced judgement 1.3 forbids — which leaves single-source stories as the mechanism that fills the left side, and that is what `singleton_window_days` unblocked. Remaining ways to widen it, all product decisions: track a second left-of-15 title, or source SonntagsBlick's positioning figure and add it as a separate measured outlet (the study's value for it is not in the repo, so it cannot be added without inventing a number). A third, now visible: **Weltwoche is the mirror mechanism and is excluded from singletons** by `singleton_cluster_rate_max` (18.7% against a 10% bar), so the right pole has no way to appear alone. Admitting it would need a per-outlet cap, since it publishes 359 articles to the WOZ's 65 and would otherwise set the page's agenda by volume.
10. **`for_the_right` is empty and `breaking`/`latest` can be**, both consequences of a small published corpus rather than of the algorithm: 13 published stories against 203 candidates, and the gap is entirely human review throughput. Re-check once a week has been reviewed before touching any threshold.
11. ~~The corpus has more sport in it than a perspective product wants.~~ **RESOLVED 2026-08-28**: `story_gate` refuses clusters whose member URLs sit ≥50% in a publisher sport section (`unbubble_core.topics`); measured beforehand at 14.7% of articles and 73 of 486 published stories. Earlier sport stories retracted via `make ops ARGS="retract-topic sport --apply"`. The original note: Tightening the one-sided gate exposed ~50 Blick/watson football-transfer clusters passing the *ordinary* three-newsroom gate. They are legitimately clustered and legitimately multi-newsroom; they are simply not what this product is for. Worth deciding whether a topic filter belongs before launch or whether the front-page relevance score already buries them adequately.

## 11. Definition of done for the MVP

unbubble.ch is publicly reachable, trilingual, showing real stories from the launch sources with reviewed Apertus syntheses, every rating carries its citation, no full article text is served anywhere, backups restore in a drill, publishers have been informed, and a stranger in each language region can find a story, understand the perspectives, and click through to an original article.
