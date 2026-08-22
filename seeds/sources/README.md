# Published tables the ratings are derived from

The seeded numbers in `seeds/outlets.yaml` are copied from these files. They
live here so a rating can always be traced back to what a study actually
printed, rather than to whoever transcribed it (CLAUDE.md 3.1: a rating is
never a bare number).

## `foeg-jahrbuch-2025-qualitaetsscore.csv` — in use

fög, *Jahrbuch Qualität der Medien*, Gesamtausgabe 2025. Qualitätsscore 0–10
aggregated from Relevanz, Vielfalt, Einordnungsleistung and Professionalität.
This is what currently backs `dimension: quality`, for 8 of the 11 outlets.

Format note: it is not a valid CSV. The title is comma-separated from the
scores, but the five scores are space-separated and each is a German decimal
written with a comma — `cdt.ch, 5,5 5,5 5,8 4,8 6,0` is one title and five
values, not eleven fields.

## `mqr-gesamtscores-nach-medienmarken.tsv` — NOT in use yet

Medienqualitätsrating (MQR): rank, Berichterstattungsqualität, Gesamtqualität
and Qualitätswahrnehmung per Medienmarke, on a 0–100 scale, plus the change
against the previous period. Converted from UTF-16 to UTF-8 as received;
content untouched.

Not seeded, because adopting it is a decision rather than an import:

- **It covers different outlets.** MQR has `srf.ch/news` (70) and `rts.ch/info`
  (68), which the Jahrbuch table lacks entirely — so it would fill the
  broadcaster gap. But it has no RSI and no Corriere del Ticino, and the
  Jahrbuch has cdt.ch. Neither source covers all eleven; together they miss
  only RSI.
- **The scales differ** (0–100 against 0–10) and so do the methodologies, so
  the two cannot be mixed inside one `quality` dimension without inventing a
  conversion nobody published.
- **It rates brands, not always websites.** MQR lists `Neue Zürcher Zeitung`
  and `Blick`, where the Jahrbuch distinguishes `nzz.ch` from the print title
  and `Blick.ch` from `Blick`. unbubble ingests the websites, and the two
  numbers are different claims about different products.
- **The edition year is unknown**, and a citation without one is not shippable.

CLAUDE.md 3.1 names MQR as the intended source for quality, so this probably
*should* become the primary — but which study backs a published rating is the
owner's call, not a detail to settle silently.
