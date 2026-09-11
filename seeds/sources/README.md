# Published tables the ratings are derived from

The seeded numbers in `seeds/outlets.yaml` are copied from these files. They
live here so a rating can always be traced back to what a study actually
printed, rather than to whoever transcribed it (docs/sources.md 3.1: a rating is
never a bare number).

## Why only some rows are here

Each file holds the header and **only the rows unbubble actually cites** --
eight of 56 in the Jahrbuch table, four of 42 in the MQR one. Both studies
publish under terms that do not permit wholesale republication by a commercial
project (below), and copyright protects a compilation's selection and
arrangement rather than the measurements themselves. A short excerpt of the
rows a citation names is reporting the numbers with attribution; a copy of the
whole table is reproducing someone else's work. Regenerate an entry by reading
the published source named below, never by widening these files.

## Sources and terms

**fög Jahrbuch Qualität der Medien 2025** -- fög, Forschungszentrum
Öffentlichkeit und Gesellschaft, Universität Zürich, published by Schwabe on
behalf of the Kurt Imhof Stiftung für Medienqualität.
<https://doi.org/10.24894/978-3-7965-5366>,
PDF at <https://www.foeg.uzh.ch/de/jahrbuch-qdm/gesamtausgabe.html>.
Licensed **CC BY-NC-ND 4.0**, and the imprint adds that commercial exploitation
needs the publisher's prior consent and that using the content to develop or
train AI systems is prohibited without it. unbubble trains nothing on it; it
reads eight measurements and cites them. Getting written consent for the
excerpt is a Phase 6 task, alongside the other publisher conversations.

**Medienqualitätsrating (MQR-24)** -- Verein Medienqualität Schweiz.
<https://medienqualitaet-schweiz.ch/medienqualitaetsrating-mqr-24/>.
No licence is stated; the site carries a bare copyright notice, so the same
excerpt-not-reproduction reasoning applies with less to go on. Note the
association resolved on 2026-05-20 to dissolve at the end of 2026, so the
published source may not stay reachable -- which is a reason to keep the
citation precise, not a reason to mirror more of the table.

## `foeg-jahrbuch-2025-qualitaetsscore.csv` — the primary source for `quality`

fög, *Jahrbuch Qualität der Medien*, Gesamtausgabe 2025. Qualitätsscore 0–10
aggregated from Relevanz, Vielfalt, Einordnungsleistung and Professionalität.
It measures websites, not brands (`nzz.ch` separately from the print NZZ), so
it is preferred over MQR below wherever both cover the same outlet: unbubble
ingests the website, and MQR's row would be a different, merged-brand claim.

Updated 2026-09-09: this now backs `dimension: quality` for eight outlets --
`corriere-del-ticino` (cdt.ch, MQR has no row for it at all), `nzz` (nzz.ch),
`tages-anzeiger` (tagesanzeiger.ch), `le-temps` (letemps.ch), `watson`
(watson.ch), `blick` (Blick.ch), `blick-romandie` (blick.ch/fr) and `republik`
(republik.ch, under the CSV's "Online Pure" category). The last three were
previously unrated: MQR does not separately measure the Romandie mastheads
or Republik at brand level with a matching CSV row this precise, and the
Jahrbuch's website-specific rows were only found and adopted on this date.

Format note: it is not a valid CSV. The title is comma-separated from the
scores, but the five scores are space-separated and each is a German decimal
written with a comma — `cdt.ch, 5,5 5,5 5,8 4,8 6,0` is one title and five
values, not eleven fields.

## `mqr-gesamtscores-nach-medienmarken.tsv` — the fallback for `quality`

Medienqualitätsrating (MQR): rank, Berichterstattungsqualität, Gesamtqualität
and Qualitätswahrnehmung per Medienmarke, on a 0–100 scale, plus the change
against the previous period. Converted from UTF-16 to UTF-8 as received;
content untouched. Rates *brands* (print+online merged, per MQR's own
methodology note), which is why the Jahrbuch above wins wherever both cover
an outlet.

Backs `dimension: quality` for the four outlets the Jahrbuch has no
website-specific row for: `srf-news` (srf.ch/news), `rts-info` (rts.ch/info),
`woz` (WOZ - Die Wochenzeitung) and `weltwoche` (Weltwoche) -- all four
broadcast, weekly print-descended, or otherwise without a plain `.ch`-domain
row of their own in the Jahrbuch CSV. `rsi-news` is rated by neither study and
carries no quality score at all.

This file briefly said "NOT in use yet" and, later the same review, described
the Jahrbuch-vs-MQR choice above as still open with no decision recorded.
Neither was ever true for long: the seeds moved to this file's numbers, then
the open question was resolved the same day (2026-09-09, owner's decision:
prefer the Jahrbuch's website-specific row wherever one exists). Kept here as
the record of that decision, not as a live question.
