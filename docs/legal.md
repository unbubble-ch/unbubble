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
  - **Schaffhauser AZ contradicts itself, and unbubble does not read it — this is the worked example to put in front of counsel.** Its robots.txt sets `User-agent: *` to `Disallow:` with nothing excluded, and then blocks `Google-Extended`, `CCBot` and `cohere-ai` by name while explicitly *allowing* `GPTBot` and `PerplexityBot`. That is the training-versus-retrieval line drawn deliberately, and on the retrieval side of it we are permitted. But every article page carries, twice — in `og:description` and in a styled block — the sentence *"This content is protected against AI scraping."*, injected by an anti-scraping plugin as `<div class="asp-protected-content" data-protected="true">`. The RSS feed serves the same articles **without** that notice and with full text, 7600–13900 characters an entry.
    So the machine-readable policy permitted us, the human-readable notice did not, and the publication channel we actually read carried neither obstacle. No hard rule stood in the way — robots.txt allowed it, there was no paywall, Switzerland has no TDM opt-out and such unilateral clauses are widely considered ineffective against the Art. 24d exception. The outlet was ingested for one trial period on that reasoning and **dropped on 2026-09-10**: a sentence a publisher puts on every article is a stated wish whatever its legal weight, and a product whose pitch to newsrooms is that it works in their interest (2.3) cannot open the conversation by having overridden one. It cost nothing to respect — the trial also showed a regional weekly clusters no stories ([`sources.md`](sources.md)) — but the order would be the same at a price. The rule it leaves behind, and the reason counsel should still see the sentence verbatim: **a machine-readable permission does not cancel a human-readable refusal, and where the two disagree unbubble follows the refusal.** The outlet is out of the seeds and its articles, full texts and feed are purged from every database; [`runbook.md`](runbook.md) has the procedure, which is what any later withdrawal request runs.
  - Consequence: UnbubbleBot must remain a genuinely distinct, honestly identified user agent. It must never masquerade as a browser, and never as one of the banned AI crawlers.
  - `partnermanagement@srgssr.ch` is SRG's stated contact for permission requests. SRG runs a credentialed API covering SRF, RTS, RSI and SWI — three of our newsrooms in one place — and its "SRGSSR Articles" endpoint is exactly what we ingest. That is the concrete thing to ask for in the Phase 6 publisher letters rather than to engineer around, but it is a **negotiated agreement, not a signup**: the endpoint is flagged *Private* in the catalogue, and the developer portal's own terms (§3.1) restrict the data to "research or development purposes", forbid commercial use and forbid storing it. A self-serve key could not lawfully back this product even while it is free.
- **robots.txt handling is fail-closed.** If robots.txt cannot be read (401, 403, 5xx, network error) we do not fetch; a 404 is the conventional "no rules". Parsing uses Protego, not `urllib.robotparser`, which lacks longest-match precedence and wrongly returns ALLOW for paths a publisher closed. Two real rules that a naive path-prefix check would miss: RTS disallows `/*?*rts_source=` while every link in its feeds carries `?rts_source=rss_t` (so the query string must be stripped before fetching), and RSI disallows `/*1000`, which matches any URL *containing* 1000, including article ids.
- **One narrow exception to fail-closed:** a sitemap URL named in an outlet's own robots.txt is honoured even when it sits on a host that serves no robots.txt. Corriere del Ticino's sitemap CDN returns 403; fail-closed would drop the outlet, yet the publisher explicitly named that URL in the file whose purpose is to say where to fetch. The grant covers only that directory; article pages are always checked against their own host.

### 2.2 The two-store architecture (legal design made structural)

- **Analysis store:** full article text lives in a dedicated table (`article_content`) with no API code path to it, ever. A retention job purges full text after a fixed window (default 30 days after publication).
- **Display store:** everything the API can serve: headline, publisher-visible preview capped at 400 characters, URL, outlet metadata, ratings with citations, and the AI-generated comparative synthesis.
- Quotes in syntheses are capped at 25 words, always attributed, max one per newsroom per synthesis.
- A quoted *term* -- at most four words of a newsroom's vocabulary, e.g. «belle» (schön) -- is proved against the article at Stage 1 and capped at two per newsroom per text. Whether it counts against the one-quote rule is open: [decision 0018](decisions/0018-quoted-terms-and-tagged-prompts.md).
- This makes "we process but do not republish" a structural property a lawyer can verify in the schema, not a policy promise.

### 2.2b Photographs (a lettered section: this is newer than the numbering)

**The argument that covers the text does not cover the pictures.** Everything in
2.1 rests on brevity -- a headline is too short to attract protection, a quote is
covered by Art. 25 URG. A photograph has no brevity defence: there is no short
excerpt of an image, you either show it or you do not. And a press photo on a
Swiss news page is usually not the outlet's work at all. It is licensed from
Keystone-SDA, AFP or Reuters, so the outlet cannot consent on the agency's
behalf, and no permission from a publisher can settle it.

What unbubble does, and why each part is defensible:

- **Only the image the publisher nominates** via `og:image`, `twitter:image` or
  JSON-LD. That tag exists so that messengers, search engines and social
  networks can render a link preview; publishing it is an invitation to do
  exactly that. Never an image from the article body.
- **A URL, never a copy.** Nothing is fetched, resized, cached or re-hosted.
  The reader's browser loads the file from the publisher's own server, so the
  publisher serves it, counts the traffic, and can withdraw it at any time by
  changing one header. This is the distinction that matters most: it is the
  difference between the *Svensson* line of reasoning and *Renckhoff*, where a
  downloaded and re-uploaded photograph was held to be a fresh communication to
  the public. If a publisher blocks hotlinking, the picture disappears and the
  page carries on -- and that mechanism must never be worked around.
- **No credit, no image.** The photograph is shown only when the publisher's own
  page states an attribution we can read, and the credit is printed on the
  picture with a link to the article it ran with. Art. 9 Abs. 1 URG gives the
  photographer the right to be named, and naming is also what distinguishes a
  preview from an appropriation. Measured over 180 article pages across all 15
  outlets, 34% state a readable credit and 81% of published stories keep a
  picture, because a story has several member articles and the first that can be
  credited is the one shown
  ([`evaluations/2026-09-12-image-credit-availability.md`](evaluations/2026-09-12-image-credit-availability.md)).
- **Never a substitute.** No stock photograph, no CC-licensed picture of
  something else, no generated image. A picture that is not of the event
  misrepresents the source, and a licence-clean photograph of the wrong thing
  fails that test as badly as an unlicensed one.

**What to put to counsel.** Two things, neither settled here. First, whether the
implied consent in an `og:image` tag -- which plainly covers a messenger
unfurling a link -- extends to a news surface that shows the picture beside its
own headline. Second, the agencies rather than the publishers: a Keystone-SDA
photograph displayed on unbubble.ch is Keystone's to object to, and the
publisher's goodwill does not answer for it. The letters in 2.3 should ask about
images specifically rather than in passing.

### 2.3 Publisher relations

Before or at launch, send short letters to all covered publishers: what unbubble is, that it links out and does not republish, a contact for concerns, an offer to talk. unbubble's pitch to publishers is genuinely friendly ("we send readers to your best work, and every instruction we give a model is published at /ai"). It said "built on the Swiss sovereign stack" until 2026-09-16; generation had moved off a Swiss-hosted model well before that, so the sentence would have gone out in writing to the newsrooms we cover and been false (docs/decisions/0016). Written permission from even two or three houses turns gray zones into non-issues. CH Media and SRF are plausible first movers.

---
