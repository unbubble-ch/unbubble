# Photo credits on publisher pages — 12 September 2026

## What it settled

Front-page tiles show a publisher's nominated preview image. Whether that reads
as a link preview or as an appropriation turns on attributing the photograph,
and a press photo is usually the agency's work rather than the outlet's, so the
outlet's name is not the answer ([`legal.md`](../legal.md) 2.1). The proposed
rule was **no credit, no image**. This measured whether that rule leaves a front
page.

It does, but not by the route the page-level number suggests. Only **61 of 180
article pages (34%)** state a photo credit a machine can read. But a story has
several member articles and the preview selector can choose among them, so at
the level the page actually consults, **311 of 371 published stories (84%)**
carry a member from an outlet that credits reliably and **339 (91%)** one from
any outlet that credits at all — against 367 of 371 (99%) that have some image
today. **32 stories would lose their picture**, and 19 of those 32 are stories
with Italian-language coverage, because neither Italian outlet is readable.

So the rule costs roughly one story in twelve its picture, not two in three.
The selector is what buys that back, which is the argument for replacing
"first member with an image" with "first member with a *creditable* image".

## Method

180 article pages, 12 per outlet across all 15 active outlets, drawn from the
production corpus on 12 September 2026. Every sampled article already carries a
`preview_image_url`, so the sample is the population that would be displayed
rather than the archive. Story members first, then most recent. URLs
deduplicated — see *What it does not show*.

Fetched through the ordinary `PoliteFetcher`: `UnbubbleBot`, robots.txt checked
per URL, 2 s crawl delay per host. No image file was fetched; the credit is read
from the page. HTML was held in memory and dropped, so the measurement created
no second store of full text ([`legal.md`](../legal.md) 2.2).

A page counts as creditable when `crawl.credit.find` returns an attribution: a
schema.org `ImageObject` credit, an element whose class names a credit or
(paired with caption furniture) a source, a photo-credit meta tag, or the
attributing fragment of a `<figcaption>`. Deliberately excluded, each because it
names the wrong party: the site-wide `<meta name="copyright">`, the article
byline, and a bare agency name found loose in the page.

## Results

| Outlet | Creditable | Mechanism that fired | Agencies named on the page |
| --- | ---: | --- | --- |
| Le Temps | 11/12 | figcaption | afp 11, ap 11, keystone 11 |
| Tages-Anzeiger | 11/12 | credit element, figcaption | afp 4, dpa 3, getty 2 |
| watson | 10/12 | **image payload** | ap 12, keystone 12, sda 12 |
| watson Romandie | 9/12 | **image payload** | ap 12, keystone 8, sda 8 |
| SRF News | 8/12 | caption source, figcaption | keystone 6, reuters 4, sda 3 |
| P.S. Zeitung | 5/12 | figcaption | — |
| NZZ | 3/12 | figcaption | epa 12, ap 12, imago 12, reuters 12 |
| WOZ | 3/12 | credit element, figcaption | imago 2, keystone 1 |
| Le Courrier | 1/12 | figcaption | ats 11, keystone 10, afp 6 |
| Blick | 0/12 | none | keystone-sda 2, imago 1 |
| Blick Romandie | 0/12 | none | keystone 7, afp 6, ats 6 |
| Corriere del Ticino | 0/12 | none | ats 5, keystone 4 |
| RSI News | 0/12 | none | ats 12, keystone 12, unsplash 5 |
| RTS Info | 0/12 | none | ap 12, keystone 11, afp 6 |
| Weltwoche | 0/12 | none | keystone 3, ap 1 |

**A zero is this project's reader, not the publisher's silence.** That is what
the last column is for: RSI, RTS and Blick Romandie name a picture agency on
nearly every page. The credit is stated; it is merely somewhere a careless
reader would not go.

**watson was a zero for that reason, and is now the best-attributed outlet
here.** It ships one entry per photograph — url, creator, credit, description —
URL-encoded inside an attribute. The first draft of this measurement refused to
read it, on the grounds that a reader of a framework's private payload works
until the framework changes and then fails silently. That reasoning was
backwards. The failure is *fail-closed*: the field disappears, no credit is
found, the image is not shown. The dangerous failure is a confident wrong
credit, and a named `"credit"` field is markedly safer against that than the
caption heuristics — which are the readers that actually produced wrong credits
(below). Reading it also produced the only **bound** attribution in this
measurement: the nominated image URL carries an id that reappears in the same
payload object, so the credit belongs to the photograph being shown rather than
to whichever one the page mentioned first.

RSI encodes its credit by index into a flat Nuxt payload array
(`"credits":146`), which needs the whole array resolved before a name comes
out, and nothing binds the result to the nominated image. Left unread. It, and
the five remaining zeros, are the concrete thing to ask for in the publisher
letters (roadmap Phase 9, item 5).

Credits that were extracted are clean and correctly cut: `© ENNIO LEANZA /
KEYSTONE`, `KEYSTONE / ANTHONY ANEX`, `Foto: Urs Flüeler (Keystone)`,
`Gage Skidmore, Imago`, `keystone-sda.ch / Aaron Favila`.

## What it does not show

**The first two runs of this measurement were wrong, and how they were wrong is
the useful part.** An initial reader scored 24/120 and the second 39/120; both
numbers were inflated by false positives that only appeared on inspection:

- NZZ's `<meta name="copyright">` carries `2026 Neue Zürcher Zeitung AG,
  Schweiz` on every article, which scored NZZ 8/8 while naming the publisher as
  the photographer of pictures it had licensed.
- Tages-Anzeiger states its credit at the end of a descriptive caption, so
  taking the caption tail printed `Schriller Lautsprecher von Donald Trump:
  Howard Lutnick, Handelsminister der USA. Foto: Imago` — a sentence of the
  publisher's prose under our tile.
- RTS files its translation byline (`Adaptation web: ld`) under a class matching
  `credit`.

Each is now a regression test. The lesson for the next reader: a credit
extractor's failure mode is not a missing credit, it is a confident wrong one,
and only reading the extracted strings catches it.

**Six outlets are still unread, and they are not evenly distributed.** Both
Italian-language outlets are among them, which is why 19 of the 32 stories that
would lose their picture carry Italian coverage. A rule that silently makes the
Italian region the one without pictures sits badly beside trilinguality by
construction, and that is a product decision rather than a measurement.

**Sample size is thin and one publisher is unstable.** 12 pages per outlet
supports "Le Temps credits, Blick does not"; it does not support the difference
between 8/12 and 11/12. An earlier 8-per-outlet sample contained duplicate URLs
(4 distinct of 8 for Le Temps — the known double-URL defect), and across two
runs of that sample Le Temps returned different HTML, scoring 8/8 and then 2/8:
the agency names it mentions fell from 8 pages to 4, so the page content itself
differed, not the reader. It did it again on the deduplicated sample, scoring
11/12 and then 7/12 with agency mentions moving in lockstep. Treat per-outlet
rates as ±1 category, not as percentages.

**A creditable page is not a credited picture.** `find` reads the credit the
page states; nothing verifies that it belongs to the `og:image` rather than to
another photograph on the same page. On a single-image article page they
coincide, which is the common case, but the binding is inferred.

**The 73% and 85% story figures assume the selector prefers a creditable
member.** They are what the rule makes reachable, not what today's code shows —
`_preview` currently takes the first member with any image at all.

## Reproducing it

    make survey-image-credits ARGS="12"                  # samples from the local database
    make survey-image-credits ARGS="--targets=FILE.json" # or from a prepared list

The target file is `{outlet_slug: [[article_id, url], ...]}`, which is how this
run read a sample drawn from production. Readers and their regression tests are
`unbubble_pipeline.crawl.credit` and `services/pipeline/tests/test_image_credit.py`.
