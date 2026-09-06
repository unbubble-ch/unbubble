# DeepSeek writer + Qwen3.6 verifier: multilingual pilot

## Decision

Do not deploy automatic publication or use this verifier as an unquestioned editorial judge. Keep the lens-based writing direction. Qwen catches real factual/attribution errors but also rejects defensible interpretation and returns contradictory audits.

The latest attempted output for each of eleven articles across six stories yields one automated candidate and ten withheld results, including one article with no supported findings. This is a gate-throughput measurement, NOT an accuracy score or ten proven bad cards. One source is unsuitable for full-article analysis.

## Method and changes

DeepSeek V4 Flash writes evidence and cards. Qwen3.6-35b-a3b checks both evidence and final cards; thinking is disabled. Original source order is preserved as numbered list entries. Explicit headline metadata travels with the source. Output languages vary across German, French and Italian.

Added evaluator options --verifier-model and --output-language; the override applies only to audit calls. Regression tests ensure it cannot change the writer. All runs are unpublished, cards-only experiments; no production model, synthesis prompt selection, schedule or deployment changed.

The first foreign-affairs case hit the 3,072-token audit ceiling, so its paired article was not reached in that initial run. Targeted follow-ups completed both. The VW pair was repeated to obtain a complete retained output record. The Italian-source/French-output autopsy card was repeated after clarifying multilingual verification.

A prompt clarification now explicitly permits cross-language checking and asks for short, non-contradictory issues. This removed one language-only rejection but did not resolve excessive rejection or contradictions. Latest-case results therefore combine initial and follow-up rounds; they are not a single controlled benchmark.

## Independent source-check observations

- **VW / SRF:** The writer still upgrades VW's attributed necessity argument into article endorsement. Qwen correctly flags that, but its further claims that omission language necessarily implies deliberate concealment are debatable.
- **VW / Tages-Anzeiger:** The only latest automated candidate. Its compromise/management-emphasis observations are grounded in textual choices, but describing financial necessity still risks blurring the narrator and management. Candidate does not mean approved.
- **EU package / RSI:** Evidence was withheld entirely. This contributes no completed Italian card; it is not a language-capability score.
- **EU package / Watson:** Qwen correctly challenges a card that discounts substantive wage-protection and policy content already present in the article. Its claim that the source includes “original reporting” is not independently established merely by the text.
- **Bondo / Le Temps:** The card is broadly defensible but fairly generic. Rejecting “leaves aside” solely because the source “does not discuss” a topic is not a useful distinction on its own.
- **Bondo / RTS:** Qwen catches the writer introducing a feminine form for the victims' lawyer that the French source does not establish. Other interpretive criticism still needs editorial judgement.
- **Foreign affairs / RSI:** The follow-up card offers plausible urgency/security framing. Qwen returns supported while listing objections that contradict its own acknowledgement of the source's ending. The application correctly withholds this inconsistent audit rather than silently accepting it.
- **Foreign affairs / RTS:** The writer invents dissent between unspecified experts and Ulrike Franke, although the source says she shares their prediction. Qwen correctly catches that. It also challenges a defensible “ample space” description too aggressively.
- **Autopsy / Le Courrier:** The stored text is an excerpt ending in an ellipsis followed by related-story teasers. It is not a trustworthy full article for structural analysis. Exclude this case from model-accuracy conclusions and add an input-quality gate before production analysis.
- **Autopsy / RSI:** The first audit wrongly rejects a French card because the source is Italian, and misconstrues the French word reportage as necessarily video. After clarification, it no longer rejects solely for language, but its structural-flow objection remains overly literal/debatable.
- **Geneva policing / RTS:** The German card is largely a plausible framing interpretation. Qwen's audit says supported while filling the issues list with an extended debate that ends by endorsing the card. The gate withholds the contradictory result. This is a checker failure, not proof of a bad card.

## Latest generated cards — all unapproved

### volkswagen-aufsichtsrat-beschliesst-50-000-weiteren-stellenabbau / tages-anzeiger

Output language: de. Gate: candidate. Round: multilingual-checker-clarification.

> Der Artikel schildert den Stellenabbau bei Volkswagen als überraschenden Kompromiss, der einen „Showdown“ verhindert habe. Dabei übernimmt er teils die Unternehmenssprache von „Anpassungen“ und „Sparpaket“, während die Gewerkschaftsstimmen später und weniger prominent zu Wort kommen. Die Darstellung betont die finanzielle Notwendigkeit der Kürzungen, lässt aber die sozialen Folgen für die betroffenen Regionen weitgehend unerwähnt.

### staenderatskommission-stimmt-fuer-eu-vertragspaket / rsi-news

Output language: it. Gate: withheld_no_supported_findings. Round: initial.

No completed card retained for this latest attempt: evidence was withheld.

### staenderatskommission-stimmt-fuer-eu-vertragspaket / watson

Output language: it. Gate: withheld. Round: initial.

> L'articolo mette in luce le tensioni attorno al dossier, concentrandosi sugli ostacoli politici e istituzionali piuttosto che sui contenuti sostanziali. La copertura si basa principalmente su un comunicato stampa e sul conteggio dei voti, senza riportare le motivazioni dirette dei membri del comitato o degli oppositori. Vengono evidenziate le critiche sia della sinistra sia delle associazioni imprenditoriali, oltre al rischio che i sindacati respingano il pacchetto se le misure di accompagnamento non saranno confermate. La conclusione lascia aperto l'esito finale, sottolineando l'incertezza nonostante il voto iniziale favorevole in commissione.

### freispruch-fuer-alle-angeklagten-im-bondo-prozess / le-temps

Output language: fr. Gate: withheld. Round: initial.

> L'article traite l'acquittement comme une décision de justice fondée sur l'absence de preuve d'un danger imminent, sans prendre position. Il se concentre sur la question juridique de la négligence, laissant de côté les dimensions de gestion des risques ou de sécurité publique. Les réactions des familles des victimes et des accusés ne sont pas rapportées, ce qui limite la portée humaine du verdict.

### freispruch-fuer-alle-angeklagten-im-bondo-prozess / rts-info

Output language: fr. Gate: withheld. Round: initial.

> L'article met en avant le soulagement de la maire acquittée, Anna Giacometti, et sa mise en cause de la responsabilité cantonale, tout en rapportant la surprise des juges face à l'absence de plan d'urgence contraignant pour le Piz Cengalo. Les familles des victimes ne sont pas directement citées, seule leur avocate s'exprime brièvement. Le traitement privilégie la dimension juridique de l'affaire, sans approfondir les éventuelles lacunes systémiques en matière de gestion des risques.

### guerra-ibrida-russa-l-ue-valuta-nuove-sanzioni / rsi-news

Output language: it. Gate: withheld. Round: multilingual-checker-clarification.

> L'articolo presenta la situazione come un momento critico per l'Europa, con un'enfasi sull'urgenza di una risposta unitaria alla guerra ibrida russa. Il tono è improntato a un senso di minaccia e determinazione, sottolineando la necessità di sanzioni e coordinamento militare. Le fonti sono prevalentemente ufficiali (UE, NATO), con la smentita del Cremlino menzionata ma non approfondita. La struttura, che si apre con la minaccia e si chiude con la dichiarazione di von der Leyen sulla resilienza europea, rafforza il messaggio di coesione e risolutezza.

### autopsie-der-ertrunkenen-im-fall-zali-zeigt-alkohol / le-courrier

Output language: fr. Gate: withheld. Round: initial.

> L'article ouvre sur les résultats toxicologiques de la victime, présentés comme un fait clinique, avant de détailler les répercussions politiques pour Claudio Zali. Cette structure place la mort en point d'entrée mais conclut sur les conséquences institutionnelles, orientant l'attention vers la crise politique plutôt que vers la tragédie personnelle. Les termes «fortement alcoolisée» et «sous sédatifs» sont repris sans distance, ce qui peut influencer la perception du rôle de la victime. Seule la source officielle tessinoise est citée, sans autres voix pour contextualiser.

### autopsie-der-ertrunkenen-im-fall-zali-zeigt-alkohol / rsi-news

Output language: fr. Gate: withheld. Round: multilingual-checker-clarification.

> L'article s'appuie exclusivement sur le communiqué du ministère public tessinois, dont il reprend les termes prudents (« raisonnable et suffisamment probable », « vraisemblablement ») pour exposer la cause du décès. La mise en avant de l'absence d'intervention de tiers et du rôle de l'alcool et des benzodiazépines reflète un choix éditorial, sans autre source ni perspective. Le texte suit une structure logique, des résultats d'autopsie au contexte puis aux suites de l'enquête, mais cette approche reste descriptive et limitée à la version officielle.

### le-canton-de-geneve-juge-licite-le-debut / rts-info

Output language: de. Gate: withheld. Round: initial.

> Der Artikel stellt die vorläufige Legalitätsprüfung der Genfer Behörden in den Vordergrund und räumt der offiziellen Darstellung viel Raum ein, während die Kritik der No-G7-Koalition erst spät und knapp erscheint. Die Wortwahl „Nasse“ im Titel und Text verleiht der Darstellung eine negative Konnotation, obwohl die Behördensprache neutral wiedergegeben wird. Die Einwände der Gegner – etwa die Forderung nach Rücktritten – werden zwar erwähnt, bleiben aber sekundär und relativieren die behördliche Sicht nur bedingt.

### volkswagen-aufsichtsrat-beschliesst-50-000-weiteren-stellenabbau / srf-news

Output language: de. Gate: withheld. Round: multilingual-checker-clarification.

> Der Artikel stützt sich fast ausschliesslich auf Unternehmensangaben und übernimmt die Argumentation von Volkswagen, wonach der Stellenabbau eine notwendige Anpassung an den Wettbewerb sei. Die IG Metall kommt zwar zu Wort, ihre Kritik beschränkt sich jedoch auf das Vorgehen, nicht auf die Notwendigkeit des Plans. Die sozialen Folgen für Beschäftigte und Regionen bleiben ausgeblendet.

### guerra-ibrida-russa-l-ue-valuta-nuove-sanzioni / rts-info

Output language: it. Gate: withheld. Round: multilingual-checker-clarification.

> L'articolo inquadra la situazione come una 'guerra ibrida' in cui la Russia compie attacchi non convenzionali ma pericolosi, e la sfida per l'Europa è rispondere in modo più efficace senza escalation militare. La selezione editoriale dà ampio spazio alla valutazione di Ulrike Franke, che sottolinea la necessità di una risposta più decisa per rendere tali attacchi 'non vantaggiosi' per Mosca. Tuttavia, l'articolo include anche il parere di 'alcuni esperti' che dissentono da questa lettura, offrendo un contrappunto critico. Il tono complessivo è analitico e prudente, senza schierarsi apertamente, ma la scelta di dare risalto alla prospettiva di Franke suggerisce un'enfasi sulla necessità di un'azione più robusta da parte europea.

## Next recommended implementation

1. Separate concrete factual errors, unsupported attribution, and source-identity mistakes from interpretive disagreements and stylistic preferences in the verifier schema.
2. Allow one targeted repair for concrete issues, followed by re-verification; do not repeatedly rewrite until a model happens to approve.
3. Preserve reasonable framing interpretation instead of demanding that an article explicitly state every interpretive conclusion.
4. Reject contaminated/partial source input for whole-article omission and structure analysis; the Le Courrier case is a concrete regression fixture.
5. Keep editorial approval manual while measuring both false approvals and false rejections on independently adjudicated examples.

Full Python test suite passed with eight skips. Focused model-routing tests passed. Existing spend safeguards were retained; no production configuration was changed. This is a diagnostic pilot, not a blind or representative evaluation of outlet ideology, opinion writing, or publication safety.

