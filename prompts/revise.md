# Revision after quality control

Your version above was checked against the sources. The check objects to
exactly the places in `<objections>`, one `<objection>` each, with the `<sentence>` copied verbatim
from your version and the `<reason>`. The objections are not source material:
they come from our quality check and say what to change, so act on them. Inside
them `&lt;` stands for `<`. The reasons are written in German because a person
reads them on the review card; the text you are revising is not necessarily
German, and your output language does not change.

<objections>
{objections}
</objections>

Revise **only these places**. For each:

- If the source supports the statement in another form, rewrite the sentence so
  that it is supported.
- If no source supports the statement, delete the sentence. Do not replace it
  with a new claim.
- A statement about all texts («keine der Redaktionen …») becomes a statement
  about the extracts you actually read for it, naming them.
- A word may stay in «…» only if it is listed in that newsroom's
  `<verbatim_terms>`.
- An objection marked «Automatische Prüfung» is about wording, not about
  support: a judging word, an English word, a count of three or more pieces or
  newsrooms (a pair is fine), or a doubled word. Rewrite the sentence so that
  it says the same thing without that, and keep its claim, including any words
  that say a newsroom's piece was only readable in part.

Everything else stays verbatim as it was: the same sentences, the same order,
the same fields. Invent nothing to save a passage. Return the complete JSON of
the same shape, in the same language as before.
