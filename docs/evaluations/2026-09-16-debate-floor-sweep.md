# Why one debate: the debate floor and newsroom rule swept on the labelled pool

Date: 2026-09-16, morning. The first sweep on a fully labelled corpus; the
2026-09-14 sweep behind decision 0012 ran on 900 fresh labels and a backlog
labelled later that day.

## Setup

Production database and vectors synced to the laptop at 06:40 UTC. Pool:
opinion-labelled syndication primaries, published within the window, not a
member of any story and not linked as commentary. The grouping is the
pipeline's own (`topic_edges`, `group`, `decide`), run at four floors and two
windows. Sport groups are listed but would be filtered by `is_sport`.

| Window | Unhomed opinion pieces | With vectors |
| --- | --- | --- |
| 14 days | 295 | 295 |
| 21 days | 306 | 306 |

## Three-newsroom rule (decision 0012)

| Floor | Debates formed | Held: below 3 newsrooms | Held: digest | Held: sport |
| --- | --- | --- | --- | --- |
| 0.62 (live) | 0 | 28 | 4 | 1 |
| 0.60 | 0 | 33 | 3 | 1 |
| 0.58 | 2 | 40 | 3 | 1 |
| 0.56 | 1 | 47 | 4 | 2 |

The 21-day window gives the same counts. The two debates at 0.58: the food
initiative (Tages-Anzeiger, Le Courrier, Watson) and a «party leadership»
group spanning the German CDU and the Swiss FDP and Mitte, which reads as a
grab-bag. The one existing production debate had already absorbed its pieces
and is not in the pool.

## What the newsroom floor holds back

At the live floor of 0.62, twelve groups have exactly two newsrooms; eleven of
them span two measured sides or two languages. Read one by one:

| Pair | Sides | Subject | Verdict |
| --- | --- | --- | --- |
| Le Temps · Tages-Anzeiger | centre · centre, de/fr | assisted dying in Zurich | debate |
| WOZ · Blick | left · centre | health premiums, compulsion or hope | debate |
| Le Courrier · Watson | left · centre | food initiative | debate |
| NZZ · Blick | right · centre | VW and the German car industry | debate |
| NZZ · Tages-Anzeiger | right · centre | Zurich teachers' pay law | debate |
| Le Temps · Le Courrier | centre · left | PISA results | debate |
| NZZ · Corriere del Ticino | right · right | domestic violence and origin | same side |
| Tages-Anzeiger · NZZ | centre · right | a «Tatort» episode | culture, harmless |
| Blick · Blick Romandie · Corriere | | Formula 1 at Monza | sport, filtered |
| Watson · Blick | | FC Basel | sport, filtered |
| Watson · Blick Romandie | | ice hockey | sport, filtered |

At 0.58 the two-newsroom groups grow to 23, and the additions are looser
(Weltwoche and Le Temps on «democracy» in Germany, Le Courrier and Corriere on
Berlin and Europe).

## Conclusion

The floor is right where it is; the newsroom count is what starves the
section. Two newsrooms on different measured sides is a stricter and more
meaningful condition than three newsrooms of any colour, and it admits the
pairs above while a same-side pair still waits for a third voice. Decision
0014.

## After the deploy

Count debates by newsroom count and by whether they are two-sided pairs;
read every pair once for grab-bags. The section should hold three or more
within a day.
