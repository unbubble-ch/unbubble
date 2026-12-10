# Product

What unbubble is, who it is for, and the rules the reader-facing surfaces have
to keep. Sections 1 and 8 are lifted unchanged out of the old `CLAUDE.md`
handover document and keep their original numbering, because the source cites
them by number: a comment reading `CLAUDE.md 1.3` means section 1.3 here.

The system that produces all this is described in
[`ARCHITECTURE.md`](ARCHITECTURE.md); the constraint that shapes it is in
[`legal.md`](legal.md); the outlets and their ratings are in
[`sources.md`](sources.md).

---

## 1. What unbubble.ch is and why it exists

### 1.1 The idea in one paragraph

unbubble.ch is a Swiss news perspective platform. It ingests articles from a hand-selected set of high-quality Swiss news outlets across all three major language regions (German, French, Italian), clusters articles about the same event into "stories", and for each story generates a trilingual, AI-written comparison of how different newsrooms frame the topic. Each outlet is labeled with a political lean based on published academic research (fög, University of Zurich) and with ownership and quality information. The product's job is to give Swiss readers perspective across political and language bubbles and to send them to well-written original articles. It is inspired by Ground News but is not a clone: the cross-language dimension, the academic rating provenance, the published prompts and model ledger, and the direct-democracy focus are the differentiators.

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
5. **Open weights and a replaceable provider.** Every generation model has openly licensed weights and is served by more than one provider, so the provider is configuration and moving does not change what the site says. Within that, the cheapest provider for this workload wins; today that is DeepSeek's own API, for its prompt cache (docs/decisions/0016). The trust argument is that the pipeline is inspectable — `/ai` publishes every prompt with the digest each generated text records — and *not* that it runs in Switzerland. It no longer does, and article full text is sent outside it. The original constraint here named Apertus, Infomaniak and Swiss-resident data; Apertus was tried and was not good enough for the task, and the loss that followed is stated on `/ai` rather than dropped quietly.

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

**A subject that keeps producing stories is one row, not several cards** ([decision 0032](decisions/0032-evolving-subjects.md), 2026-10-05). Five of 34 cards were about one federal councillor's resignation, and the owner could not tell from their near identical headlines which to open. When two or more stories that reached the page share a named subject («Parmelin-Rücktritt und Nachfolge»), they render together directly under «Breit berichtet», in one band with a row per subject: the name, then the stories on a dated hairline, newest first, three across with the rest scrolling sideways (the one exception to the home page's no-sideways-scroll rule), at most three subjects of six stories. They appear in no section below. Any step that reaches the page through the balanced selection anchors its subject, and the row brings the subject's latest steps with it, so a subject stays as long as new steps keep coming ([decision 0034](decisions/0034-subjects-anchored-on-a-step.md)); the page's printed balance counts them.

**Three changes on 2026-09-10, each measured before and after**: every section now renders every day rather than one facet a day, the `public_only` section is gone because only 4 of 294 published stories ever qualified for it, and the scarce sections no longer age out at all. Together they took the page from 29 filled slots to 38. The before-and-after numbers are in [`evaluations/2026-09-10-frontpage-sections.md`](evaluations/2026-09-10-frontpage-sections.md).

**Since 2026-12-10 the scarce sections age out after 30 days** ([decision 0036](decisions/0036-scarce-stories-age-out.md)). Exempt from the 72-hour window as before, but not for ever: three months on, "no age limit" had put blind spots of 38 to 52 days and a debate of 74 days on the page.

**The exemption itself is replaced by floors** ([decision 0037](decisions/0037-old-stories-enter-through-floors.md)): the 72-hour window applies to every story, and a blind-spot, single-voice or debate row short of its floor is topped up, this week's candidates first. Exempt stories had been taking whole turns in the selection: a class with no news that week filled eight places from the archive.

**Where the fög scale is cut is unbubble's decision, not the study's**, and it is stated on the methodology page. At ±15 the eight measured titles fall out as one left (WOZ −80), five centre (blick.ch −12 … SRF 0) and two right (nzz.ch +20, Weltwoche +56). Two consequences follow and both are recorded in tests:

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
- Impressum, privacy (nDSG; anonymous, self-hosted analytics of page views and a fixed set of events, no identity and no reading history, see decision 0019 and [`analytics.md`](analytics.md)), contact, visible feedback channel.
- Internal (authed): review UI (7.4), dead-letter queues, story merge proposals, weekly quality report.
