# Ingestion completeness — 24 August 2026

> Moved here on 2026-09-11 from `CLAUDE.md` 3.2, unchanged. The four rules it
> produced are summarised in [`../sources.md`](../sources.md) 3.2; this is the
> audit itself.

## What it settled

Eight of fifteen sources were losing articles, one masthead was missing
entirely, and none of the existing health checks could have noticed: every
failing feed returned HTTP 200 with zero `consecutive_failures` and articles
minutes old. `make ingest-status` gained a source-depth column as a result, and
four rules now govern how any feed is judged.

---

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
