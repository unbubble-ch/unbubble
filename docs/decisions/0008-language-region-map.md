# 0008 — The language-region map, and its base map's licence

Date: 2026-08-21
Status: accepted

## Context

Every story tile carries a small map of Switzerland showing which language
regions covered the story: pale for none, mid for one newsroom, solid for
several. It answers the question the product exists for at a glance, so it sits
on every tile and therefore in the bundle of every page.

The first version was hand-drawn — about twenty points per region. It read as
Switzerland only after several attempts, and on a site whose subject is Swiss
media a hand-waved outline is a poor look. Real geometry was wanted instead.

## Decision

Derive the three regions from a published cantons map at build time, in
`tools/geo/build_language_regions.py`, and commit the generated output as
`apps/web/app/assets/geo/language-regions.json`.

Two Wikimedia base maps were compared on licence, fidelity and output size.

| | `Kantone der Schweiz.svg` | `Suisse cantons.svg` |
|---|---|---|
| Author | KarzA | Pymouss44 |
| Licence | **public domain (`PD-self`)** | CC BY-SA 2.0/2.5/3.0/4.0 or GFDL 1.2+ |
| Attribution required | no | yes, plus ShareAlike |
| Cantons identified by | fill colour + label position | two-letter `id` |
| Output | 11.2 kB of path data | 10.3 kB |

**We ship the public-domain one.** The licences are not close and the geometry
is: both show the Geneva arm, the flat northern border, Ticino below the Alps
and Graubünden filling the east, and their language boundaries are effectively
identical at the sizes we draw. The CC BY-SA alternative would have put a
ShareAlike obligation on our own derived geometry, on a commercial product whose
legal posture is "we process but do not republish". Paying that for a marginally
crisper eastern frontier on a 52px map is a bad trade. Commons reports the
chosen file `License=pd`, `Copyrighted=False`, `AttributionRequired=false`,
verified against the API rather than read off the description page.

We credit KarzA on the methodology page anyway. The generated asset records
whether attribution is *required*, and the page drops the "no credit is owed"
sentence by itself if the base map is ever swapped for a licensed one.

The losing candidate stays in `SOURCES` with its own extractor, so the
comparison is reproducible and the choice is reversible.

## What the numbers turned on

* **Union before simplify, not after.** Concatenating separately simplified
  canton outlines is the obvious order and is wrong twice: the internal borders
  survive as strokeable outlines, which at 52px turns the Deutschschweiz's 19
  cantons into lace; and neighbouring cantons drift apart under independent
  simplification, opening slivers along the Röstigraben exactly where the two
  regions are meant to meet. Dissolving first fixes both, and shrinks the
  output by 27%.
* **The map is drawn over a country-shaped base layer.** The three regions are
  still simplified independently, so their shared borders can disagree by a
  fraction of a unit. Over the base, such a gap shows a neutral tone instead of
  a white crack through the middle of the country.
* **The seam is stroked in the surface colour, at a non-scaling width.** The
  regions must stay distinguishable even when all three carry the same tone,
  or a story covered everywhere reads as one undivided shape and the map says
  nothing. A scaled stroke would vanish at 36px in a list row and fatten into a
  border at 180px on a story page.
* **Simplification is tuned to the largest size we draw, not the smallest.**
  2.2 source units on a ~1000-unit-wide base. Finer detail is invisible at
  every size we use and is paid for on every page that shows a tile.

## Consequences

* `shapely` is needed to build the asset and is pulled in ephemerally
  (`uv run --with shapely …`) rather than added to the workspace: nothing at
  runtime wants it, and the artefact that ships is the generated JSON.
* The chosen file has no canton `id`s, so its extractor keys on the six-colour
  cantonal palette and matches each canton to the abbreviation label inside it,
  with three hand-picked seed points — Geneva carries no label at all, and
  Basel-Stadt's and Schaffhausen's label baselines fall outside their small
  polygons. That is more fragile than reading ids, but it is a build-time
  fragility: it fails loudly, and it cannot break the site.
* Assigning cantons by majority language means Fribourg, Valais, Bern and
  Graubünden appear in one colour although they are multilingual. The
  methodology page says so, and says the map indicates coverage rather than
  being a language census.
