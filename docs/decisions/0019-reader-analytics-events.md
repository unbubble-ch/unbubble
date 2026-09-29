# 0019 — Count what readers do, anonymously, not only which pages they open

Date: 2026-09-29
Status: accepted

## Context

docs/product.md 8.3 said "minimal or no analytics, self-hosted Plausible at
most". What shipped was a self-hosted Umami instance counting page views, and
nothing else.

Page views cannot answer the questions the product is judged by:

- Do readers go on to the newsrooms' articles? That is rule 1, and the outbound
  link is the page's primary call to action. Nothing counted it.
- Do they leave their own language region or political bubble when they do?
  That is the product's reason to exist.
- Which front-page blocks lead to a story being read, and how far down a story
  page readers get?
- Did a reader read a story or bounce? A page view is the same event for both.

Those numbers are also what newsrooms and supporting foundations will ask for:
"how many readers did you send us" is the case for a newsroom tolerating an
aggregator, and it is only answerable if the click is counted.

It also went unnoticed for nineteen days (2026-09-10 to 2026-09-29) that the
site's own Content-Security-Policy blocked the tracker. A dashboard nobody reads
reports nothing wrong.

## Decision

The site sends a small, fixed set of anonymous events to the same self-hosted
Umami instance. `app/composables/useAnalytics.ts` defines the whole vocabulary
as a typed map, and `track()` accepts nothing outside it.
[`docs/analytics.md`](../analytics.md) explains each event and the questions it
answers.

The limits are part of the decision, not a matter of taste:

- **No identity.** No `umami.identify()`, no distinct ids, no accounts, no
  cookies. Umami's own visitor hash is the only grouping. It is built from IP
  address, browser and a salt that changes every calendar month (Umami's
  `SALT_ROTATION`, default `month`), so the same person is a new visitor each
  month, and no report can follow anyone past that.
- **No reading history.** Article ids never leave the browser. An outbound
  event names the newsroom, the languages and where on the page the link was.
  It does not name the article. The read marks stay in `localStorage`, as the
  privacy notice promises.
- **No recordings.** Umami's session replay stays off, and so do heatmaps until
  someone has shown they record nothing a reader typed.
- **No free text, no exact times.** Numbers that could single a reader out are
  bucketed (a story's age is `<6h`, `6-24h`, `1-3d` or `>3d`).
- The privacy notice names these categories in all three languages.

## Alternatives

- **Page views only.** This is what ran. It answers none of the questions above.
- **Plausible**, which product.md named. Its event model is the same shape as
  Umami's. Umami was already deployed, backed up and behind the rate limits;
  a second system would buy nothing.
- **Counting on our own server**, for example a redirect through `/out/…` for
  every outbound link. It is exact and needs no script. It would also make every
  outbound link ours rather than the newsroom's: a reader hovering the link would
  see our domain, and the newsroom would see our redirect as the referrer rather
  than the story page. Rule 1 says the link belongs to the newsroom.

## Consequences

- product.md 8.3 now points here instead of saying "minimal or no analytics".
- The events are defined before any traffic exists: the site is a private alpha
  behind a password, so every number is from a handful of testers until it
  opens. Reports built on them should show their visitor count.
- Public dashboards, one for supporting foundations and one per newsroom, are a
  separate question. What Umami can share publicly, and what that would expose,
  is not settled here.
