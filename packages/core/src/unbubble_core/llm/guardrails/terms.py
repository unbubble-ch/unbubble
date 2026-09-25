"""Quoted words: a newsroom's own vocabulary, verified before it is shown.

How a newsroom *words* a story is one of the three things a comparison is for,
and paraphrase loses exactly that: "Le Courrier nennt den Entscheid schön" does
not tell a German reader that the paper wrote «belle», and without quotation
marks the French word inside a German sentence reads as a typo. So the prose
may quote a word, and it may only quote one it can prove.

The proof comes from Stage 1. The framing analysis reads the full article and
lists up to two verbatim terms, each checked there against the paragraph it
cites (`unbubble_pipeline.synthesis.framing_inputs.verified_terms`). Stage 2
never sees the article, so what it may put between quotation marks is that
list and nothing else, and this module holds it to that.

A term is not a quotation in the sense of docs/legal.md 2.2. It is at most four
words, it carries vocabulary rather than expression, and it is capped at two
per newsroom per text; the one full-sentence quote per newsroom stays in the
structured fields, where `quotes` checks it (docs/decisions/0018).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping

from unbubble_core.llm.guardrails.outlets import mentions_outlet
from unbubble_core.llm.guardrails.text import SENTENCE_END, normalise, word_count

#: What every insight failure from this module starts with, so the salvage
#: after the retry can tell "only the quotations are wrong" from anything else.
INSIGHT_FAILURE = "insight quotation: "

#: Longer than this is a phrase someone wrote, not a word they chose.
MAX_TERM_WORDS = 4

#: Two words from one newsroom already show its register. A third turns the
#: sentence into a collage of the article, which is the retelling the product
#: must not do (CLAUDE.md rule 1).
MAX_TERMS_PER_OUTLET = 2

#: A quoted span in any of the conventions the three languages use. Swiss
#: German and French both set «…» and single guillemets, German also „…“, and a model
#: sometimes falls back to straight double quotes; all of them make the same
#: claim. Straight single quotes are not read as quotation marks, because
#: French and Italian elide with the same character ("l'article") and no
#: pattern can tell the two apart; the prompts prescribe «…» instead.
#: The single guillemets are what `RUF001` calls ambiguous, and naming them is
#: this pattern's whole job -- the same exemption `text.normalise` carries.
_QUOTED = re.compile(
    r"«\s*([^«»]+?)\s*»|‹\s*([^‹›]+?)\s*›|„([^„“”\"]+?)[“”]|“([^“”]+?)”|\"([^\"]+?)\""  # noqa: RUF001
)
_QUOTE_MARK = re.compile(r"[\"“”„«»‹›]")  # noqa: RUF001


def term_key(text: str) -> str:
    """How a quoted span is matched to a verified term: folded, and blind to accents.

    Stage 1 already proved the term letter for letter against the article, so
    this match only has to recognise it again. A model that writes «gestion
    differenciee des risques» for the verified «gestion différenciée des
    risques» quotes the right words and dropped the accents on the way; it
    failed the check on a sample of 2026-09-24, and it should not.
    """
    decomposed = unicodedata.normalize("NFKD", normalise(text))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _spans(sentence: str) -> tuple[list[str], bool]:
    """The quoted spans in one sentence, and whether a mark was left unpaired."""
    spans = [
        next(group for group in match.groups() if group) for match in _QUOTED.finditer(sentence)
    ]
    stray = bool(_QUOTE_MARK.search(_QUOTED.sub("", sentence)))
    return [span.strip() for span in spans], stray


def _sentence(
    sentence: str,
    known: Mapping[str, set[str]],
    covering: Mapping[str, str] | None,
) -> tuple[list[str], dict[str, set[str]]]:
    """One sentence's problems, and which newsroom each proven term it quotes belongs to."""
    problems: list[str] = []
    used: dict[str, set[str]] = {}
    spans, stray = _spans(sentence)
    if stray:
        problems.append(
            "a quotation mark is left unpaired; quote a verified term as «term» or not at all"
        )
    for span in spans:
        if word_count(span) > MAX_TERM_WORDS:
            problems.append(
                f"«{span}» is {word_count(span)} words; only a verified term of at most "
                f"{MAX_TERM_WORDS} words may stand in quotation marks here"
            )
            continue
        needle = term_key(span)
        owners = sorted(slug for slug, listed in known.items() if needle in listed)
        if not owners:
            problems.append(
                f"«{span}» is not among the verified terms of any newsroom; "
                "describe the wording without quotation marks instead"
            )
            continue
        if covering is not None:
            folded = normalise(sentence)
            named = [
                slug for slug in owners if mentions_outlet(folded, slug, covering.get(slug, slug))
            ]
            if not named:
                problems.append(
                    f"«{span}» belongs to {', '.join(repr(o) for o in owners)}, "
                    "but its sentence does not name that newsroom"
                )
                continue
            owners = named
        for slug in owners:
            used.setdefault(slug, set()).add(needle)
    return problems, used


def _known(terms: Mapping[str, Iterable[str]]) -> dict[str, set[str]]:
    return {slug: {term_key(term) for term in listed} for slug, listed in terms.items()}


def _over(used: Mapping[str, set[str]]) -> list[str]:
    return [
        f"{len(quoted)} terms quoted from {slug!r}; at most {MAX_TERMS_PER_OUTLET} per newsroom"
        for slug, quoted in sorted(used.items())
        if len(quoted) > MAX_TERMS_PER_OUTLET
    ]


def unverified_terms(
    prose: str,
    terms: Mapping[str, Iterable[str]],
    covering: Mapping[str, str] | None = None,
) -> list[str]:
    """Every quoted span in ``prose`` that is not a proven term of its newsroom.

    ``terms`` maps outlet slug to that newsroom's verified terms. With
    ``covering`` (slug -> display name) the sentence quoting a term must also
    name the newsroom it belongs to, because a real word moved to the wrong
    newsroom is as false as an invented one -- the same rule `quotes` applies
    to whole sentences. Without it, the caller has already fixed who is
    speaking: a perspective card is about one newsroom by construction.
    """
    known = _known(terms)
    problems: list[str] = []
    used: dict[str, set[str]] = {}
    for sentence in SENTENCE_END.split(prose.strip()):
        found, quoted = _sentence(sentence, known, covering)
        problems += found
        for slug, needles in quoted.items():
            used.setdefault(slug, set()).update(needles)
    return problems + _over(used)


def strip_unverified_terms(
    prose: str,
    terms: Mapping[str, Iterable[str]],
    covering: Mapping[str, str] | None = None,
) -> str:
    """``prose`` without every sentence whose quotation marks cannot be proved.

    The salvage after the retry, on the pattern of `leans.strip_lean_claims`:
    what an unproved quotation puts at risk is attribution, and the risk sits
    in its sentence, so the sentence goes and the checked text around it stays.
    Unquoting instead would leave a newsroom's sentence copied without marks,
    which is worse. Sentences are read in order, so a newsroom's third term
    costs the sentence that brings it, not the two before.
    """
    known = _known(terms)
    kept: list[str] = []
    used: dict[str, set[str]] = {}
    for sentence in SENTENCE_END.split(prose.strip()):
        found, quoted = _sentence(sentence, known, covering)
        merged = {slug: set(needles) for slug, needles in used.items()}
        for slug, needles in quoted.items():
            merged.setdefault(slug, set()).update(needles)
        if found or _over(merged):
            continue
        kept.append(sentence)
        used = merged
    return " ".join(kept)


#: A gloss is a parenthesis right after the closing mark: «belle» (schön).
_GLOSSED = re.compile(r"\s*\(")


def unglossed_terms(prose: str, languages: Mapping[str, str], language: str) -> list[str]:
    """Quoted terms in another language than ``prose`` that carry no translation.

    ``languages`` maps a term's `term_key` to the language of the article it came
    from. A German reader handed «ressortissant français» without its meaning
    is exactly the reader this feature exists for, so the omission is worth a
    retry; it is a warning and not a failure, because the sentence is true and
    only harder to read.
    """
    problems: list[str] = []
    for match in _QUOTED.finditer(prose):
        span = next(group for group in match.groups() if group).strip()
        source = languages.get(term_key(span))
        if source is None or source == language or _GLOSSED.match(prose, match.end()):
            continue
        problems.append(
            f"«{span}» is {source}, not {language}; give its meaning in parentheses "
            f"right after it, «{span}» (…)"
        )
    return problems
