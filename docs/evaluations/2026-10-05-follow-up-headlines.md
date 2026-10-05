# Follow-up headlines that name their own step

Date: 2026-10-05. Corpus: the 28 published stories on the production copy of
2026-10-05 12:50 UTC that have an earlier story in their subject
(decision [0032](../decisions/0032-evolving-subjects.md)). German only; one
main writer call per story, no newsroom cards, nothing written.

## The problem

Every article on a later step of a subject recaps the first one, so the
writer named the first step again. The subject block then showed the two
headlines side by side. Word overlap with the closest earlier headline (the
share of the shorter headline's words over two letters):

| Overlap | Current headline | Earlier step |
| --- | --- | --- |
| 0.88 | Misslungene Hinrichtung in Tennessee löst Debatte über Todesstrafe aus | Gescheiterte Hinrichtung in Tennessee löst Debatte über Todesstrafe aus |
| 0.88 | Angriff im Cockpit eines Flydubai-Flugs nach Tel Aviv | Messerangriff im Cockpit eines Flydubai-Flugs nach Tel Aviv |
| 0.83 | Externe Untersuchung zu Cornell nach Vorwürfen der Gruppenvergewaltigung | Nach Vorwürfen der Gruppenvergewaltigung an der Cornell University |
| 0.80 | Nachfolge für SVP-Bundesrat Guy Parmelin nach dessen Rücktritt | Nachfolge von Guy Parmelin im Bundesrat |
| 0.78 | Flydubai-Copilot soll Anschlag auf Flug nach Tel Aviv geplant haben | Flydubai-Copilot attackiert Piloten auf Flug nach Tel Aviv |

The first four read as the same headline. The fifth names a new step. That
puts the repeat threshold at 0.80 (`guardrails.steps.SAME_HEADLINE`).

## What was tried

1. **The earlier headlines in the prompt** (`<earlier_steps>`, newest first,
   in the writer's language), with a rule to name what this story adds.
   Better headlines on 8 of the first 16 stories read. Three were worse,
   in two patterns: vague filler («Neue Details zum Flydubai-Copiloten») and
   a dispute restated as the proposal it was about.
2. **Two more rules**: name the new thing itself, and call a dispute a
   dispute («Streit um …»). The dispute headline was fixed. «Neue Details»
   came back twice.
3. **A guardrail with one retry** (`guardrails.steps`): a vague opening or
   a repeat above 0.80 asks for one more attempt and never vetoes. Both
   «Neue Details» headlines became concrete: «Copilot von Flydubai war
   zuvor als Sicherheitsrisiko eingestuft», «Copilot soll Anschlag auf
   Ben-Gurion-Flughafen geplant haben».

## Result with all three, read by the agent (28 stories)

- **About 11 better**: «Swissair-MD-11 fliegen bis 2032 für Fedex» (was
  «25 Jahre nach dem Swissair-Grounding: …»), «Emirate stufen
  Flydubai-Angriff als Terrorakt ein», «Russische Drohne beschädigt
  Nordbrücke in Kiew», «Martullo-Blocher verzichtet auf
  Bundesratskandidatur», «Debatte um Hinrichtungsmethode nach gescheiterter
  Exekution», «Bundesrat verteidigt Mehrwertsteuererhöhung für 13. AHV-Rente».
- **About 12 the same.**
- **4 slightly vaguer than before**: the G7 release lost its 100 million
  barrels, the prison director's resignation lost the prison director, the
  Dettling story lost Dettling (an earlier run had named him), and «reagiert
  … mit Massnahmen» names no measure.
- **No new headline repeats an earlier step.**

The writer runs at temperature 0.2, so single headlines vary between runs;
the counts are one run.
