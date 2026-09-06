# Typed review and one-repair pilot — 6 September 2026

## Implementation status

Implemented in the opt-in evaluation flow, not wired into production synthesis or automatic publication.

- Concrete factual errors, attribution errors and unsupported claims block a card and can trigger one targeted repair.
- Missing evidence or incomplete checks block the card without speculative repair.
- Interpretive disagreements and stylistic preferences remain visible advisory notes for human review, rather than automatic vetoes.
- Only concrete issues reach the repair prompt. It includes the actual source and allows removal/narrowing, not invention.
- A corrected card is checked once more. No loop retries until approval.
- Candidates still explicitly require human approval. Advisory classification by a model is not proof of safety.
- Explicit excerpt markers ([…] or [...]) stop source analysis before model calls. The stored source is not deleted. This is a conservative narrow screen, not comprehensive contamination/paywall detection.
- Repair metadata distinguishes an attempted repair from actual text change.

Tests cover advisory-only acceptance without rewriting, concrete-issue blocking, reference validation, no repair for missing evidence/incomplete checks, source screening, writer/verifier model isolation and exactly one rewrite even when its second check fails.

## Live regression outcome

Eleven source/outlet cases were planned. Eight cards completed one repair plus recheck and remained withheld. One RSI EU audit failed before repair, so its paired Watson article was not reached in that invocation. Le Courrier was screened out before model calls because its stored text has an explicit excerpt marker followed by related-story teasers.

Some concrete fixes improved cards, but the checker still misclassifies supported statements as factual errors, contradicts its earlier quotation judgments, and mistakes editorial disagreements for concrete problems. Several repairs did not change the card at all. These results do not establish eight bad cards or a reliable verifier; they establish that the bounded repair flow works and that semantic model quality still needs human adjudication.

Examples:
- SRF VW: initial audit correctly detects a direct union quote; the recheck then wrongly denies the same quote exists.
- Le Temps Bondo: recheck labels several claims factual_error while its explanations explicitly say they are accurate.
- RTS Bondo: reviewer first says the prosecutor's reasoning is included, then claims it is absent.
- RSI autopsy: after asking for the quoted headline to be described as quoted, the recheck wrongly says the explicit headline has no quotation marks.
- Geneva policing: the headline itself attributes the assessment to the canton, but the checker treats it as unattributed.
- Le Courrier: source screen works as intended; this input should not support whole-article structural analysis.

The temporary local run used a USD 1 daily ceiling, retaining the per-story reservation. No .env file or production cost limit was changed. All application tests passed with eight skips; lint and type checks passed. Nothing was published or deployed.

## Human-review comparison

All cards below are unapproved. The second column is a proposed correction, not a proven improvement.

### volkswagen-aufsichtsrat-beschliesst-50-000-weiteren-stellenabbau / srf-news

Language: de. Outcome: withheld.

Original:

> Der Artikel übernimmt weitgehend die Unternehmensperspektive: Die Notwendigkeit des Sparplans wird mit VW-eigenen Begründungen dargestellt, während die Gewerkschaftsreaktion nur knapp und indirekt zu Wort kommt. Auffällig ist die Wortwahl «Sparplan» statt des offiziellen Begriffs «Zukunftsplan 2030», was den Kostensenkungscharakter betont. Die Struktur priorisiert die Ankündigung des Konzerns, räumt der Gewerkschaft aber am Ende einen positiven Schlusspunkt ein, da sie Werksschliessungen und Outsourcing verhindern konnte.

After one repair (changed):

> Der Artikel berichtet überwiegend aus der Unternehmensperspektive, wobei die Notwendigkeit des Sparpakets mit VW-eigenen Begründungen dargestellt wird. Die Gewerkschaftsreaktion kommt jedoch durch ein direktes Zitat und eine Zusammenfassung zu Wort, was als ausführlich gelten kann. Die Wortwahl im Text variiert zwischen 'Sparpaket', 'Sanierungsplan' und 'Zukunftsplan 2030', wobei der Begriff 'Sparplan' nur in der Überschrift erscheint. Die Struktur priorisiert die Konzernankündigung, räumt der Gewerkschaft aber am Ende einen positiven Schlusspunkt ein, da sie Werksschliessungen und Outsourcing verhindern konnte.

Final typed issues:

- factual_error: The union's reaction is presented via a direct quote and summary, which can be considered detailed. — The source text does not contain a direct quote from the union. Paragraph 13 uses indirect speech ('heisst es in einer gemeinsamen Erklärung') to report the union's stance. The card incorrectly identifies this as a direct quote.
- factual_error: The term 'Sparplan' appears only in the headline. — The term 'Sparpaket' (austerity package) appears in the headline and in paragraph 1. The card claims 'Sparplan' is only in the headline, but 'Sparplan' is not used in the body, while 'Sparpaket' is. More importantly, the card implies a variation in the body ('Sparpaket', 'Sanierungsplan') but misidentifies the specific term 'Sparplan' as being headline-only, whereas 'Sparpaket' is in the lead. The distinction is minor but the claim about 'Sparplan' being the only headline term ignores 'Sparpaket' in the lead.
- unsupported_claim: The union's reaction is considered detailed. — The union's input is limited to a brief reaction in paragraph 13 and a statement in paragraph 14. Describing this as 'detailed' (ausführlich) is an unsupported claim. The text provides very little space to the union compared to the company's press release details.

### volkswagen-aufsichtsrat-beschliesst-50-000-weiteren-stellenabbau / tages-anzeiger

Language: de. Outcome: withheld.

Original:

> Der Artikel stellt den Stellenabbau als wirtschaftlich unausweichlich dar, ohne diese Einschätzung einer Quelle zuzuordnen. Die Schlagzeile fokussiert auf die 50'000 Stellen, während die im Text genannten Einschränkungen – keine betriebsbedingten Kündigungen bis 2031 und offene Werksfragen – in den Hintergrund treten. Management und Unternehmensmeldungen erhalten deutlich mehr Raum als die Stimmen von IG Metall und Betriebsrat, die erst spät und knapp zu Wort kommen.

After one repair (changed):

> Der Artikel stellt den Stellenabbau als wirtschaftlich unausweichlich dar, wobei diese Einschätzung auf Unternehmensangaben beruht. Die Schlagzeile fokussiert auf die 50'000 Stellen, während die im Text genannten Einschränkungen – keine betriebsbedingten Kündigungen bis 2031 und offene Werksfragen – in den Hintergrund treten. Management und Unternehmensmeldungen erhalten deutlich mehr Raum als die Stimmen von IG Metall und Betriebsrat, die erst spät und knapp zu Wort kommen.

Final typed issues:

- attribution_error: The article presents job cuts as economically inevitable, based on company statements. — Paragraph 8 attributes the necessity of job cuts to 'economic reality' and 'competitive pressure' as a justification by the board/Blume, not as an objective narrator assertion. The earlier finding incorrectly labeled this as a narrator assertion; it is an attributed corporate claim.
- interpretive_disagreement: Management and company statements receive significantly more space than IG Metall and works council voices. — While management is quoted extensively, the article dedicates paragraphs 17-18 to union reactions, including direct quotes and analysis of their success in blocking spin-offs. This is not 'briefly' or 'late' in a way that implies marginalization; it is a substantial section. The claim of disproportionate space is an interpretive disagreement regarding editorial balance.
- interpretive_disagreement: The headline focuses on 50,000 jobs, while restrictions (no compulsory redundancies, open plant questions) recede into the background. — Paragraph 2 explicitly states 'without compulsory redundancies until 2031' and 'future of four German plants remains open' in the lead. These are not in the background but are central qualifying facts presented immediately after the headline's main claim. The framing is balanced, not misleadingly narrow.

### staenderatskommission-stimmt-fuer-eu-vertragspaket / rsi-news

Language: it. Outcome: incomplete.

Original:

> L'articolo riporta la raccomandazione della commissione a favore del pacchetto di accordi, attribuendola alla maggioranza (9-3-1) e citando il tema del referendum obbligatorio come sollevato da 'numerosi membri' del Consiglio degli Stati, senza però fornire citazioni dirette o fonti nominate. Il sottotitolo 'Nuovo intoppo' introduce una possibile connotazione negativa, ma il corpo del testo mantiene un tono neutro, limitandosi a descrivere i punti di dibattito senza approfondire l'eventuale ostacolo. La selezione editoriale evidenzia la controversia sul referendum, ma la mancanza di dettagli nel corpo lascia aperta l'interpretazione.

### freispruch-fuer-alle-angeklagten-im-bondo-prozess / le-temps

Language: fr. Outcome: withheld.

Original:

> L'article présente l'acquittement comme une décision juridique fondée sur l'absence de preuve de prévisibilité et de négligence, sans explorer d'autres interprétations comme d'éventuelles défaillances systémiques. Il ne donne la parole qu'au tribunal et au narrateur, sans citer le ministère public, les prévenus ou les familles des victimes. En outre, il ne précise pas si ce jugement est définitif ou susceptible d'appel, laissant en suspens la question de la clôture juridique de l'affaire.

After one repair (changed):

> L'article présente l'acquittement comme une décision juridique fondée sur l'absence de preuve de prévisibilité et de négligence, sans explorer d'autres interprétations comme d'éventuelles défaillances systémiques. Il ne cite pas directement le ministère public, les prévenus ou les familles des victimes, bien que leurs positions soient mentionnées dans le récit. En outre, il ne précise pas si ce jugement est définitif ou susceptible d'appel, laissant en suspens la question de la clôture juridique de l'affaire.

Final typed issues:

- factual_error: The article does not cite the prosecution, defendants, or victims' families directly. — The source text contains no direct quotes from any party. While the prosecution's charges are summarized, no direct speech is present. The claim is factually accurate regarding the absence of direct citations.
- factual_error: The article does not specify if the judgment is final or subject to appeal. — The source text does not mention the finality of the judgment or appeal possibilities. This is a correct observation of omission, but it does not constitute a factual error in the card's description of the text's content.
- factual_error: The article frames the acquittal based on lack of evidence of foreseeability and negligence. — Paragraph 2 explicitly states the court emphasized no proof of clear signs of catastrophe and no negligence in not closing paths. The card accurately reflects this framing.
- factual_error: The article mentions the positions of the prosecution, defendants, or families in the narrative. — The source mentions the prosecution's indictment (Para 3) and the defendants' roles (Para 1, 3). It does not mention the families' positions. The claim that their positions are mentioned is partially false.

### freispruch-fuer-alle-angeklagten-im-bondo-prozess / rts-info

Language: fr. Outcome: withheld.

Original:

> L'article met en avant le soulagement des acquittés et de leurs proches, avec des citations directes, tandis que la réaction du procureur est traitée brièvement et celle de l'avocat des victimes se limite à une réponse écrite. La conclusion, qui donne la parole à l'avocat des victimes, tempère toutefois cette focalisation. Le raisonnement du tribunal est rapporté de manière neutre, sans commentaire critique explicite, mais la critique du juge sur l'absence de plan d'urgence est incluse, offrant un certain équilibre.

After one repair (changed):

> L'article met en avant le soulagement des acquittés, avec des citations directes d'Anna Giacometti et d'Urban Maissen, tandis que la réaction du procureur est rapportée de manière substantielle, incluant son étonnement limité et son raisonnement. La réponse écrite de l'avocat des victimes, qui tempère la focalisation, est également incluse. Le raisonnement du tribunal est rapporté de manière neutre, mais la critique du juge sur l'absence de plan d'urgence est mentionnée, offrant un certain équilibre.

Final typed issues:

- factual_error: The prosecutor's reaction is reported substantially, including his limited astonishment and reasoning. — The source states the prosecutor was 'peu surpris' (not very surprised), not astonished. Furthermore, the text provides no details on the prosecutor's reasoning, only his reaction to the verdict. This contradicts the card's claim of substantial reporting including reasoning.
- attribution_error: The judge's criticism regarding the absence of an emergency plan is mentioned. — The source attributes the surprise at the lack of a binding emergency plan to 'Les juges' (The judges) in paragraph 16, not to a specific judge's criticism mentioned in the context of the reasoning for acquittal. The card misattributes the source of this observation.

### guerra-ibrida-russa-l-ue-valuta-nuove-sanzioni / rsi-news

Language: it. Outcome: withheld.

Original:

> L'articolo presenta la pressione russa come un dato di fatto, usando termini come 'guerra ibrida' e 'sabotaggi' senza attribuzione, mentre la smentita del Cremlino è solo accennata. La narrazione enfatizza l'urgenza di una risposta europea coordinata, definendo il momento come 'critico' e una 'corsa contro il tempo', con sanzioni e difesa come soluzioni. La citazione finale di von der Leyen sulla resilienza offre una nota positiva, ma non bilancia la cornice di minaccia prevalente.

After one repair (unchanged):

> L'articolo presenta la pressione russa come un dato di fatto, usando termini come 'guerra ibrida' e 'sabotaggi' senza attribuzione, mentre la smentita del Cremlino è solo accennata. La narrazione enfatizza l'urgenza di una risposta europea coordinata, definendo il momento come 'critico' e una 'corsa contro il tempo', con sanzioni e difesa come soluzioni. La citazione finale di von der Leyen sulla resilienza offre una nota positiva, ma non bilancia la cornice di minaccia prevalente.

Final typed issues:

- attribution_error: The article presents Russian pressure as a fact, using terms like 'hybrid war' and 'sabotage' without attribution. — Paragraph 1 states these as narrator assertions. However, Paragraph 2 clarifies that 'authorities' suspect these activities fit a Russian strategy, and the drone attack is attributed to Moscow with a Kremlin denial. The card ignores this sourcing nuance, implying a lack of attribution where one exists.
- factual_error: The Kremlin's denial is only mentioned in passing. — Paragraph 2 explicitly states the Kremlin denies the attribution of the drone attack. While brief, it is a direct counter-claim to the accusation, not merely an 'aside'. The card minimizes the presence of this counter-evidence.
- interpretive_disagreement: The final quote from von der Leyen offers a positive note but does not balance the prevailing threat frame. — This is a subjective interpretation of the article's rhetorical balance. The source text presents the quote as a factual statement of political effect ('opposite effect'). Whether it 'balances' the threat frame is an editorial judgment, not a factual error in the source text.

### guerra-ibrida-russa-l-ue-valuta-nuove-sanzioni / rts-info

Language: it. Outcome: withheld.

Original:

> L'articolo, presentato come intervista alla ricercatrice Ulrike Franke, attribuisce ampio spazio e autorità alla sua analisi, che definisce la situazione come 'guerra ibrida' con la Russia aggressore e l'Europa in difficoltà. La selezione editoriale privilegia questa prospettiva, mentre le voci di ministri tedeschi e funzionari russi sono solo accennate. Il linguaggio adottato, come 'risposta' e 'minaccia', rafforza l'idea di un'Europa difensiva. Pur non contestando le affermazioni di Franke, il testo riporta anche un parere dissenziente sulla credibilità dell'impegno NATO nei Baltici, offrendo un parziale contrappunto.

After one repair (unchanged):

> L'articolo, presentato come intervista alla ricercatrice Ulrike Franke, attribuisce ampio spazio e autorità alla sua analisi, che definisce la situazione come 'guerra ibrida' con la Russia aggressore e l'Europa in difficoltà. La selezione editoriale privilegia questa prospettiva, mentre le voci di ministri tedeschi e funzionari russi sono solo accennate. Il linguaggio adottato, come 'risposta' e 'minaccia', rafforza l'idea di un'Europa difensiva. Pur non contestando le affermazioni di Franke, il testo riporta anche un parere dissenziente sulla credibilità dell'impegno NATO nei Baltici, offrendo un parziale contrappunto.

Final typed issues:

- factual_error: The article attributes significant space and authority to Ulrike Franke's analysis, defining the situation as 'hybrid war' with Russia as the aggressor and Europe in difficulty. — The source is an interview with Franke, a security expert. She explicitly uses the term 'guerre hybride' (para 2) and describes Russia's attacks as causing 'dégâts' (para 2). The narrator adopts this framing in subheadings and text (paras 4, 7, 10), giving her perspective dominant space and authority.
- factual_error: Editorial selection privileges this perspective, while German ministers and Russian officials are only mentioned. — Paragraph 1 reports accusations by two German ministers and Russia's response. These are factual events reported by the narrator, not just 'mentioned' in passing. They provide the context for the interview. The claim that they are 'only mentioned' understates their role as the article's inciting incident.
- style_preference: The adopted language, such as 'response' and 'threat', reinforces the idea of a defensive Europe. — The narrator uses 'riposte' (response) in para 4 and 'brandissent la menace' (brandish the threat) in para 6. These terms align with the framing of a defensive Europe responding to aggression. This is a valid observation of word choice supporting the framing.
- attribution_error: The text also reports a dissenting opinion on the credibility of NATO's commitment in the Baltics, offering a partial counterpoint. — Paragraph 11 states 'Some experts estimate' that NATO might not go to war. Paragraph 12 states Franke 'also judges this scenario probable'. The article does not present this as a 'dissenting' view against Franke, but rather as a scenario she agrees with. The 'dissent' is against the assumption of NATO's automatic defense, not against Franke's analysis.

### autopsie-der-ertrunkenen-im-fall-zali-zeigt-alkohol / le-courrier

Language: fr. Outcome: withheld_source_quality.

### autopsie-der-ertrunkenen-im-fall-zali-zeigt-alkohol / rsi-news

Language: fr. Outcome: withheld.

Original:

> L'article se concentre exclusivement sur l'enquête médico-légale, s'appuyant uniquement sur le communiqué du ministère public tessinois. Le titre présente la cause du décès comme un fait établi, tandis que le corps du texte utilise un langage prudent («verosimilmente») pour rapporter les conclusions du procureur. Cette approche laisse de côté le contexte plus large de l'affaire, privilégiant les résultats d'autopsie et de toxicologie.

After one repair (changed):

> L'article se concentre principalement sur l'enquête médico-légale, s'appuyant sur le communiqué du ministère public tessinois et mentionnant également l'implication de l'Institut de médecine légale de Zurich. Le titre reprend la cause du décès entre guillemets, la présentant comme une conclusion rapportée, tandis que le corps du texte utilise un langage prudent («verosimilmente») pour rapporter les conclusions du procureur. Cette approche privilégie les résultats d'autopsie et de toxicologie, tout en évoquant brièvement le contexte plus large de l'affaire Zali et des audio qui l'ont déclenchée.

Final typed issues:

- factual_error: The headline presents the cause of death in quotes as a reported conclusion. — The headline 'effetti acuti di un’asfissia da annegamento' is not enclosed in quotation marks in the source. It is presented as a factual statement, whereas the body text attributes the probabilistic conclusion to the prosecutor.
- factual_error: The article mentions the involvement of the Zurich Institute of Legal Medicine. — The source states that specialists from the Zurich institute will conduct a radiological evaluation as part of the ongoing investigation, not that they are currently involved in the analysis already reported. The phrasing implies current involvement rather than future procedural steps.

### le-canton-de-geneve-juge-licite-le-debut / rts-info

Language: de. Outcome: withheld.

Original:

> Die Meldung stützt sich vor allem auf das offizielle Communiqué des DIN, dessen Einschätzung direkt zitiert wird, während die Kritik des No-G7-Bündnisses nur indirekt wiedergegeben wird. Die Überschrift präsentiert die juristische Bewertung als Fakt, obwohl der Text sie dem DIN zuschreibt. Zwar wird die Gegenposition mit dem Vorwurf «inqualifiable» und Rücktrittsforderungen erwähnt, aber nicht vertieft; die mögliche Frage einer Freiheitsberaubung durch die «Nasse» bleibt ausgeklammert.

After one repair (changed):

> Die Meldung stützt sich vor allem auf das offizielle Communiqué des DIN, dessen Einschätzung zur Rechtmäßigkeit indirekt wiedergegeben wird, während die Kritik des No-G7-Bündnisses mit dem direkten Zitat «une opération policière inqualifiable» und Rücktrittsforderungen erwähnt wird. Die Überschrift präsentiert die juristische Bewertung als Fakt, obwohl der Text sie dem DIN zuschreibt. Die mögliche Frage einer Freiheitsberaubung durch die «Nasse» wird im Text behandelt, da das DIN diese ausdrücklich verneint, aber nicht vertieft.

Final typed issues:

- attribution_error: The headline presents the legal assessment as a fact, although the text attributes it to the DIN. — The headline states the canton judges the measure 'licite' (lawful) without attribution, while the body text consistently uses 'Selon le DIN' (According to the DIN). This creates a discrepancy between the assertive headline and the attributed body text.
- factual_error: The DIN explicitly denies that the 'nasse' constitutes a deprivation of liberty. — The DIN states the measure 'ne constituait pas une privation de liberté' (did not constitute a deprivation of liberty). The card claims the DIN denies the *question* of deprivation of liberty, but the text presents a definitive statement of what the measure was not, rather than just denying the question.
- unsupported_claim: The possible question of deprivation of liberty is treated in the text. — The text mentions the DIN's denial that it was a deprivation of liberty, but it does not treat the *question* or legal debate surrounding it. It only presents the DIN's position. The card implies a broader treatment than exists.
- style_preference: The criticism of the No-G7 alliance is mentioned with the direct quote 'une opération policière inqualifiable'. — The text attributes this quote to the No G7 coalition ('La coalition No G7 avait dénoncé...'). The card correctly identifies the quote and source, but the phrasing 'mit dem direkten Zitat... erwähnt wird' is accurate. However, the card's claim about the headline is the primary error. This issue is minor as the quote attribution is correct.

## Recommended handoff

Keep this as a human-review workflow and use the paired cards/issues to adjudicate real defects separately from editorial preferences. Do not promote the model gate to automatic publication. Further prompt length alone has not solved the checker reliability problem; assess corrections against source-grounded editorial decisions before expanding automated repair.

