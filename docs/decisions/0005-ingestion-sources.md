# 0005 — How each outlet is actually ingested

Date: 2026-08-18
Status: accepted

Supersedes the feed assumptions in CLAUDE.md 3.2, which were explicitly marked
unverified (open item 10.1).

## Context

The handover listed one RSS URL per outlet and noted that feed availability had
not been checked. It had not: of the eleven guessed URLs, **four returned 404,
two returned 200 with zero entries, and only five worked**. Two outlets — RTS
and RSI — had no discoverable feed at all on first inspection, which would have
left Romandie and Ticino covered by a single metered outlet each.

Investigating properly changed the shape of the ingestion layer.

## Decisions

### 1. Sitemaps are a primary path, not a fallback

Phase 1 was scoped to treat sitemaps as "a fallback for WOZ/Weltwoche". In
practice:

* **SRF, Tages-Anzeiger and Blick publish Google News sitemaps.** These carry
  `<news:title>`, `<news:publication_date>` and `<news:language>` over a rolling
  two-day window. They are strictly better than those outlets' RSS: more items,
  structured dates, and a language field.
* **Weltwoche and Corriere del Ticino have no working RSS at all.** Their
  sitemaps are the only way in.

So `sitemap_poll` is a first-class asset beside `rss_poll`, and both feed the
same upsert. Where an outlet offers both, we take both: the second source
enriches rows the first left incomplete rather than duplicating them.

### 2. Feed URLs come from the site, never from convention

Every guessed URL that followed a convention (`/feed`, `/rss.xml`,
`/news.xml`) failed. Every URL that came from the site itself worked:

* `<link rel="alternate">` on the homepage gave WOZ and Watson.
* `Sitemap:` lines in robots.txt gave every sitemap we use.
* Publisher documentation gave RSI (`?f=rss`, documented at
  `rsi.ch/la-rsi/Feed-Rss--947722.html`).
* RTS uses `?flux=rss` — *flux* is French for feed. No amount of guessing
  English conventions would have found it.

`seeds/outlets.yaml` records a `probe:` result per feed so this is auditable
rather than folklore.

### 3. robots.txt handling fails closed, with one narrow exception

If robots.txt cannot be read — 401, 403, 5xx, or a network error — we do not
fetch. A 404 is the conventional "no rules" and is treated as permission.

The exception: **a sitemap URL named in an outlet's own robots.txt is trusted
even when it lives on a host that serves no robots.txt of its own.** Corriere
del Ticino advertises `naxos-cdn01.gruppocdt.ch/cdt/sitemaps/sitemap.xml`, and
that CDN returns 403 for `/robots.txt`. Fail-closed would drop the outlet
entirely, yet the publisher has explicitly named that URL in the one file whose
purpose is to say where to fetch. The grant is limited to the directory of a
sitemap the publisher named; article pages are always checked against their own
host's rules.

### 4. Protego, not `urllib.robotparser`

The stdlib parser does not implement longest-match precedence. On RSI's
robots.txt it returns ALLOW for `/api/*`, because `Allow: /` appears first.
Getting this wrong means fetching paths a publisher explicitly closed.

Two rules found in the wild that a naive path-prefix check would miss:

* `Disallow: /*?*rts_source=` (RTS) — **every `<link>` in RTS's feeds ends in
  `?rts_source=rss_t`.** Fetching a feed link verbatim breaches robots.txt.
  Stripping the query is a compliance requirement, not tidiness, and is
  enforced in `ingest.canonicalise` and covered by a test.
* `Disallow: /*1000` (RSI) — blocks any URL *containing* `1000`, including
  article ids like `...--3441000.html`. Every article URL is checked
  individually before fetching rather than by path prefix.

### 5. Paywall detection is layered and conservative

In order: the publisher's own `isAccessibleForFree` in JSON-LD; structural
markers; an explicit "subscribers only" phrase in DE/FR/IT inside the text we
would otherwise store; then length against the outlet's declared model.

The third layer exists because Weltwoche served 1623 characters of navigation
chrome ending in *"nur für Abonnenten zugänglich"*, which cleared the length
threshold and was stored as though it were an article. It is length-guarded so
a subscribe call-to-action in the footer of a complete free article does not
trip it.

Separately, an extraction under 600 characters is not stored at all. Blick's
video and gallery pages yield 180–390 characters: not paywalled, simply too
thin to be worth a retention window. `paywalled` records what the publisher
does; it is not a dumping ground for "we didn't get much".

## Legal notes for the Phase 6 session

Three findings that bear directly on CLAUDE.md section 2 and should be quoted
to counsel verbatim:

1. **RTS and RSI both ban AI-training crawlers by name** (`gptbot`,
   `claudebot`, `ccbot`, `google-extended`, …) — and both then carve out
   exactly what perspekt does. RTS's robots.txt states the training
   prohibition *"does not apply to automated access for the sole purpose of
   retrieval-augmented generation (RAG) or grounding, provided that such
   access complies with the technical directives specified in this file and
   that the content is attributed to its original source."* perspekt trains
   nothing, attributes everything and links out — but note that the carve-out
   is *conditional on complying with the technical directives*, which is what
   makes the `rts_source` stripping above a legal requirement.
2. **Le Temps serves `Content-Signal: search=yes,ai-train=no,use=reference`.**
   Again: no training, and `use=reference` describes the product exactly.
3. **PerspektBot must stay a genuinely distinct user agent.** It must never
   masquerade as a browser, and never as one of the banned AI crawlers.

`partnermanagement@srgssr.ch` is the stated contact for permission requests at
SRG. Since SRF, RTS and RSI are three of our newsrooms, and SRG operates a
credentialed API covering all of them plus SWI, they are the obvious first
target for the Phase 6 publisher letters.

## Consequences

Ten of eleven outlets ingest reliably; 1666 articles across DE/FR/IT were
collected in the first real run. NZZ is thin (16 items) because its feed is,
and Le Temps at 21 is likewise feed-limited — both are candidates for a
sitemap-based second source later.

The SRG credentialed API remains unused: it requires registration and keys,
which the no-authentication constraint excludes for now. It is the right thing
to ask for in a publisher conversation rather than to work around.
