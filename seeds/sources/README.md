# Published tables the ratings are derived from

The seeded numbers in `seeds/outlets.yaml` are copied from these files. They
live here so a rating can always be traced back to what a study actually
printed, rather than to whoever transcribed it (CLAUDE.md 3.1: a rating is
never a bare number).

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
