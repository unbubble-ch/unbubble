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
  ['classify_opinion', 'classify_kind'], // Die Markierung «Meinung», and the article kind that decides where an article goes (docs/decisions/0023)
  // Welche Artikel zu einer Story gehören: an embedding model and a reranker
  // propose, the two checks of docs/decisions/0022 confirm, and the question
  // check of docs/decisions/0023 decides which perspectives form a debate.
  ['confirm_event', 'confirm_attachment', 'confirm_debate', 'jev_questions'],
  ['slug'], // Die Internetadresse einer Story
  ['confirm_subject', 'thread_label'], // Laufende Themen: welche Storys zusammengehören, und ihr Name (docs/decisions/0032)
  ['extract', 'framing_evidence'], // Die Notizen zu einem Artikel
  ['extract'], // Der Vorschautext unter einer Schlagzeile
  ['translate_headline'], // Die Schlagzeile eines Artikels in Ihrer Sprache
  ['synthesis_alpha', 'debate', 'correct_synthesis', 'illustrate'], // Die Schlagzeile einer Story und ihre Illustration
  ['synthesis_alpha', 'debate', 'correct_synthesis'], // «Worum es geht», «Was auffällt», «Was fehlt»
  ['framing_perspective', 'correct_perspective'], // «Unsere Einordnung»
  ['extract'], // Das Zitat
  ['review', 'revise', 'revise_perspective'], // Die Prüfung der fertigen Fassungen
  [], // Zeitraum, Anzahl Artikel und Redaktionen
  [], // Die politische Einstufung
  [], // Die Qualitätsbewertung
  [] // Rubriken, Erklärungen, diese Seite
]
