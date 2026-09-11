# Legal design

Why unbubble is built the way it is. The two-store split in
[`ARCHITECTURE.md`](ARCHITECTURE.md) section 6 exists because of this section,
not the other way round, and the reasoning below is what a lawyer or a
publisher should be handed first. Section 2 keeps its original numbering from
the `CLAUDE.md` handover document, because the source cites it by number.

**This is a summary of research and reasoning, not legal advice.** A session
with a Swiss IP lawyer is a mandatory pre-launch task.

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
