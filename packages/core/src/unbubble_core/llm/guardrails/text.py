"""Lexical helpers shared by every guardrail: folding, counting, splitting.

Nothing here knows what a synthesis is. These are the primitives the checks are
written in, kept in one place so that two checks asking the same question of a
string cannot answer it differently -- which is how the sentence-end rule came
to exist twice with two meanings.
"""

from __future__ import annotations

import re
import unicodedata


def normalise(text: str) -> str:
    """Fold case, whitespace and typographic quotes for substring matching."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    # Typographic quote characters are the subject matter here: a quote copied
    # from an extract may arrive with any of them, and a needle spelled with one
    # must still find a haystack spelled with another, which is why they are
    # written out rather than approximated by a category.
    # The apostrophe variants are what `RUF001` calls ambiguous, which is the
    # rule's whole point elsewhere and exactly backwards here: this line exists
    # to name every character a newsroom might have set an apostrophe in.
    folded = re.sub(r"[‘’‚‛′']", "'", folded)  # noqa: RUF001
    folded = re.sub(r"[“”„‟″«»\"]", '"', folded)
    return re.sub(r"\s+", " ", folded).strip()


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


#: Where one sentence ends and the next begins.
#:
#: A full stop only closes a sentence when a capital, a quotation mark or the
#: end of the text follows it; an abbreviation ("z.B.") is followed by a
#: lowercase letter and does not. Both callers need exactly that rule -- the
#: lean-claim window stops a claim from reaching into the following sentence,
#: and the abstract-overlap check reads only the insight's opening sentence --
#: so there is one regex, and the lean detector's own inline window search
#: spells the same test.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«\"])")

#: Below this length a word carries no subject matter, so counting it as shared
#: between two passages says nothing about whether one retells the other.
_STOP_MIN_LEN = 4


def content_words(text: str) -> set[str]:
    """Lower-cased words of four letters or more; digits count too (dates, tolls)."""
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) >= _STOP_MIN_LEN or w.isdigit()}


#: A bracketed field name the model failed to fill -- `[Datum]`, `[Date]`,
#: `[NAME]`, `[xx.xx.xxxx]`. Bounded to one short token so ordinary editorial
#: brackets ("[sic]" is excluded by name, an inserted clarification is usually
#: several words) are not swept up with it.
PLACEHOLDER = re.compile(r"\[(?!sic\b)[A-Za-z][A-Za-zÀ-ÿ.]{1,18}\]")


def unfilled_placeholders(prose: str) -> list[str]:
    """Template slots the model left in the text.

    A synthesis that ships "Die Entscheidung wurde am [Datum] bekanntgegeben."
    is not a subtly wrong claim, it is visibly unfinished text, and it reached
    nine *published* stories: the guardrails read the prose only to hunt for
    outlet names and quotes, so a bracketed blank sailed through every one of
    them. Nothing in `prompts/` contains the word -- the model invents a slot it
    cannot fill rather than omitting the sentence, which is a failure mode no
    amount of prompt wording reliably prevents and exactly what mechanical
    validation is for (docs/ARCHITECTURE.md 7.3).
    """
    return list(PLACEHOLDER.findall(prose))
