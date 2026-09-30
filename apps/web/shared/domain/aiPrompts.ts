/**
 * Which instructions sit behind each row of the `/ai` inventory.
 *
 * The page used to carry two lists: what a machine writes, and every prompt we
 * send. They described the same pipeline twice, so they were merged into one
 * table grouped by pipeline stage, and this is what ties the two halves
 * together.
 *
 * Positional rather than keyed off the locale data, because a prompt file name
 * is not translatable and has no business in a translator's file. The order is
 * the order `ai.wo.rows` fixes in every locale file, which is the path an
 * article takes. `test/i18n/prompts.spec.ts` asserts that the row count
 * matches and, more importantly, that every prompt on disk appears here --
 * otherwise a prompt could be added and quietly reach no reader.
 */
export const ROW_PROMPTS: readonly (readonly string[])[] = [
  ['classify_opinion', 'classify_kind'], // Die Markierung «Meinung», and the article kind collected beside it (docs/decisions/0023)
  // Welche Artikel zu einer Story gehören: an embedding model and a reranker
  // propose, and the two checks of docs/decisions/0022 confirm.
  ['confirm_event', 'confirm_attachment'],
  ['slug'], // Die Internetadresse einer Story
  ['extract', 'framing_evidence'], // Die Notizen zu einem Artikel
  ['extract'], // Der Vorschautext unter einer Schlagzeile
  ['translate_headline'], // Die Schlagzeile eines Artikels in Ihrer Sprache
  ['synthesis', 'debate', 'synthesis_alpha'], // Die Schlagzeile einer Story
  ['synthesis', 'debate', 'synthesis_alpha'], // «Worum es geht», «Was auffällt», «Was fehlt»
  ['framing_perspective', 'perspective'], // «Unsere Einordnung»
  ['extract'], // Das Zitat
  ['review', 'revise', 'revise_perspective'], // Die Prüfung der fertigen Fassungen
  [], // Zeitraum, Anzahl Artikel und Redaktionen
  [], // Die politische Einstufung
  [], // Die Qualitätsbewertung
  [], // Rubriken, Erklärungen, diese Seite
  // Auswertungen und Versuche: the four that never run for a published story.
  ['framing_verify_card', 'framing_verify_evidence', 'framing_repair_card', 'framing_gaps']
]
