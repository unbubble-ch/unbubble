# Framing verification evaluation — 6 September 2026

> Correction from the subsequent model comparison: paragraph dictionaries were
> serialized with alphabetically sorted keys (1, 10, …, 2, …, 9). This distorted
> the order presented to models. Structure/ending failures below are confounded
> by that evaluator bug and must not be used to rank model ability. Source input
> now uses an ordered list of numbered paragraphs, with a regression test.

## Decision

Keep the lens-based approach and the verification code experimental. Nothing in this evaluation is publication-approved. A same-model checker caught a conspicuous company-name hallucination but accepted subtler false contrasts and attribution errors. Passing this checker is not evidence of production readiness.

## Implementation

The opt-in evaluator now runs evidence extraction → per-finding source audit → card writing → final-card source audit. Unsupported and uncertain findings are excluded. Missing/duplicate finding checks, absent supporting references, invalid paragraph references, contradictory card verdicts and nonempty issue lists cannot pass. An empty supported finding set withholds the card. Both audits see the numbered article independently of outlet reputation; final writing retains sourced outlet context.

Structured response failures are now logged as failures with usage retained, rather than being recorded as successful calls. Reservation estimates include response-schema bytes. Thinking defaults to off; cards-only runs do not require pre-existing collection extracts and do not generate a gap paragraph.

Following the first six cases, source input was amended to supply the explicit stored headline and warn about embedded links/audio teasers. The writing step also receives the actual article headline as identity context. This is a limited input fix, not a page-structure parser.

## Sample and independent source checks

| Story / outlet | Automated result | Assessment against stored source |
| --- | --- | --- |
| VW / SRF (DE) | Candidate | Closing union emphasis is observable, but the evidence audit accepted the misleading direct-union/indirect-company contrast despite a direct company quotation elsewhere. Final wording still risks upgrading emphasis to editorial endorsement. |
| VW / Tages-Anzeiger (DE) | Withheld | The final card invented Thyssenkrupp as the company. Final audit correctly caught this. Some additional audit objections were themselves overly broad, so this is not an infallible reviewer. |
| EU treaties / RSI (IT) | Candidate | An embedded audio teaser was misidentified as the headline. Both audits initially missed this. Explicit headline input removed that particular error in a follow-up. |
| EU treaties / Watson (DE) | Candidate | Claims a direct union quotation and an ending focused on union opposition. The source uses reported speech and continues beyond that passage with polls, referendum positions and the parliamentary timetable. The wage-protection section also gives substantive context that the analysis discounts. |
| Bondo / Le Temps (FR) | Candidate | The short legal-report description is broadly grounded, but largely describes sourcing and neutral legal language. It is not a strong demonstration of nuanced ideological analysis. |
| Bondo / RTS (FR) | Candidate | The card generalises legal doubt across differentiated acquittals, invents a female identification for the victims' lawyer not established by the text, and upgrades late placement of the emergency-plan criticism to being at the end and diminished in significance. The audit accepted it. |

All 23 evidence findings in the initial six-article run were accepted by the evidence audit. Five of six final cards passed its automated gate; this is NOT five correct cards. There was no blind human-labelled benchmark or measured precision/recall.

The sample spans three stories and three source languages, but all output cards are German. It is a small reporting-focused diagnostic sample, not a representative test of political positions, opinion genres, translated output quality, or all eight lenses. Gap generation was deliberately excluded because untrustworthy card inputs would confound that evaluation.

## Initial generated cards — unapproved

### srf-news

> Der Artikel stellt die Einigung als Erfolg der Gewerkschaft dar, indem er betont, dass die Kernmarke nicht ausgelagert wurde und keine Werksschliessungen besiegelt sind. Die Sicht des Unternehmens, die den Plan als notwendig für die Wettbewerbsfähigkeit darstellt, wird zwar erwähnt, aber die Gewerkschaftsstimme erhält durch direkte Zitate und die abschliessende Position im Text mehr Gewicht. Die Wortwahl der Gewerkschaft, die dem Vorstand einen «Konfrontationskurs» vorwirft, bleibt als deren Bewertung erkennbar und wird nicht vom Erzähler übernommen.

### tages-anzeiger

> Der Artikel beleuchtet die Krise bei Thyssenkrupp vor allem aus der Perspektive des Managements und der Finanzplanung: Er betont die Notwendigkeit von Effizienzsteigerungen und die Zielrendite von 9 Prozent. Die Kritik der Gewerkschaften wird zwar zitiert, erscheint aber erst spät und knapp. Die Ankündigung von Stellenabbau wird als „härtester Einschnitt“ beschrieben, wobei der Konzernchef betont, Werksschliessungen seien eine letzte Option, die er vermeiden wolle. Die menschlichen Folgen der Krise bleiben dabei im Hintergrund.

### rsi-news

> Der Artikel berichtet über eine Empfehlung der Kommission für ein Ja, während die Schlagzeile von einem «neuen Hindernis» spricht – ein Kontrast, der die Sache negativer erscheinen lässt, als sie im Text dargestellt wird. Die Berichterstattung fokussiert auf Themen wie dynamische Rechtsübernahme, Lohnschutz und eine Schutzklausel zur Migration, wobei die Frage nach einem obligatorischen Referendum als offener Punkt hervorgehoben wird. Der Aufbau endet mit der Unsicherheit über den Referendumstyp, was trotz der klaren Ja-Empfehlung den Eindruck eines ungewissen Ausgangs hinterlässt.

### watson

> Der Artikel stellt die Zustimmung der vorberatenden Kommission als klares Zeichen für eine Stabilisierung der Beziehungen dar, relativiert dies aber durch den Hinweis auf die Zusammensetzung des Gremiums und die unklare dritte Nein-Stimme. Die Struktur betont die Opposition: Nach der Darstellung der Kommissionsmehrheit folgen die Detailkonflikte und schliesslich die Ablehnungsdrohung der Gewerkschaften, deren Position direkt zitiert wird, während die Kommission nur indirekt zu Wort kommt. Die inhaltlichen Argumente hinter der Drohung bleiben jedoch unerwähnt.

### le-temps

> Die Berichterstattung stützt sich fast ausschliesslich auf das Urteil und die Anklageschrift; Stimmen der Angeklagten oder Angehörigen fehlen. Die Eröffnung mit dem Freispruch und der Schluss mit dem Antrag der Staatsanwaltschaft auf bedingte Geldstrafen setzen einen Kontrast, ohne ihn zu bewerten. Die Sprache bleibt juristisch-neutral, mit klarer Zuschreibung der Begründungen an das Gericht («a souligné», «selon le tribunal»).

### rts-info

> Der Artikel stellt die Freisprüche im Bondo-Prozess primär als Ergebnis rechtlicher Zweifel dar und betont das Prinzip "im Zweifel für den Angeklagten". Auffällig ist die prominente Darstellung der Erleichterung der Freigesprochenen, während die Reaktion der Staatsanwaltschaft knapp ausfällt und die Anwältin der Opfer nur schriftlich Stellung nimmt. Die Kritik der Richter am fehlenden Notfallplan wird erst am Ende erwähnt und dadurch in ihrer Bedeutung relativiert.

## Explicit-headline follow-up: RSI only

The false “new setback” headline contrast disappeared. The revised card is below, still unapproved. The evidence limits incorrectly said the headline was not supplied despite its explicit field, so input awareness remains imperfect.

> Der Artikel stellt die positive Empfehlung der Kommissionsmehrheit (9-3-1) in den Vordergrund, ohne die Minderheitsposition direkt zu Wort kommen zu lassen. Die Berichterstattung konzentriert sich auf die politischen Streitpunkte (dynamische Rechtsübernahme, Lohnschutz, Schutzklausel) und die Verfahrensfrage des Referendums. Der Schluss betont die politische Hürde, nicht den Inhalt der Abkommen – die Zustimmung ist also nicht das letzte Wort, sondern der Beginn einer Debatte.

## Tests and usage

Full Python test suite passed with eight skips; focused audit/schema tests, lint and evaluator type checks passed. These tests validate the gates, not LLM truthfulness.

Initial six cases: 24 calls, estimated USD 0.0287255. RSI follow-up: four calls, estimated USD 0.0034025. Total approximately USD 0.032128. Prices are conservative application estimates, not provider invoice totals. Some calls reported small cache hits; the estimates do not subtract cache discounts.

## Recommended next decision

Do not wire this evaluator into automatic publication. First build a small manually adjudicated regression set from the errors above, then compare a genuinely different verification model or approach on the same cases. A second call to the current model is not consistently independent in judgement. Keep publication review manual, and retain the lens-based analysis as the useful editorial direction. More general page-structure preservation remains a separate input-quality task.
