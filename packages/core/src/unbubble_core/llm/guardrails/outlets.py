"""Which newsroom a string names, and repairing the ids a model mistypes.

Two questions that look alike and are not. Detection in prose is deliberately
*lenient* -- it only ever grants credit for naming somebody, so a false match
costs an insight that named fewer newsrooms than we wanted. Slug repair is
deliberately *strict* -- it rewrites an attribution, so an ambiguous candidate
is left alone rather than guessed at.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from unbubble_core.llm.guardrails.text import normalise
from unbubble_core.llm.schemas import StorySynthesis

#: Outlet names that are also ordinary words, so finding them in prose proves
#: nothing. "Blick" is German for glance and "Watson" is a surname; German
#: capitalises every noun, so capitalisation does not disambiguate either.
#: Excluded from the prose check rather than pretended about.
AMBIGUOUS_OUTLET_NAMES = frozenset({"blick", "watson", "le temps", "republik"})
#: `republik` joined the list on measurement rather than on principle: checking
#: 2389 headlines for outlet names, the single commonest "hit" was "Ebola-Ausbruch
#: in der Demokratischen Republik Kongo". A country is not a masthead.

#: Words that carry no identity on their own, so a bare match on one proves
#: nothing about which outlet was meant. "News" would otherwise let any
#: sentence containing the word count as naming SRF News, RTS Info and RSI News
#: all at once.
_GENERIC_NAME_WORDS = frozenset(
    {"news", "info", "zeitung", "neue", "der", "die", "das", "le", "la", "il", "lo", "the"}
)


def _whole_word(needle: str, haystack: str) -> bool:
    """Whether `needle` occurs in `haystack` bounded by non-word characters."""
    return bool(re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack))


def mentions_outlet(normalised_text: str, slug: str, name: str) -> bool:
    """Whether the text names this outlet, allowing the natural short forms.

    Requiring the exact display name looked right and was wrong: a model
    writing good German says "Weltwoche", not "Die Weltwoche", and good Italian
    says "RSI", not "RSI News". Both are unambiguous to a reader, so rejecting
    them would have bought nothing except stilted prose. Accepting the slug too
    covers the case where the model reaches for the form readers actually use,
    like NZZ.

    Deliberately lenient: every alias only ever *grants* credit, so a false
    match costs one insight that named fewer newsrooms than we wanted, while a
    false miss costs a correct synthesis.
    """
    aliases = {normalise(name), normalise(slug), normalise(slug.replace("-", " "))}
    # Slug segments carry the short forms readers and models actually write:
    # "srf-news" gives SRF, "rts-info" gives RTS, "rsi-news" gives RSI. Without
    # these, an insight reading "SRF und RTS berichten ..." was scored as
    # naming nobody and thrown away -- the check demanding names while refusing
    # to recognise the ones a fluent writer uses.
    aliases.update(
        part
        for part in normalise(slug).split("-")
        if len(part) >= 3 and part not in _GENERIC_NAME_WORDS
    )
    aliases.update(
        word
        for word in normalise(name).split()
        if len(word) >= 4 and word not in _GENERIC_NAME_WORDS
    )
    return any(alias and _whole_word(alias, normalised_text) for alias in aliases)


def names_outlet(normalised_text: str, name: str) -> bool:
    """Whether already-normalised prose names this outlet by its display name.

    Stricter than `mentions_outlet`, and the asymmetry is the point: this one
    answers "did the model name a newsroom it must not have named", where a
    false match rejects a correct synthesis, so it accepts only the full name
    and skips the names that are also ordinary words.
    """
    needle = normalise(name)
    if not needle or needle in AMBIGUOUS_OUTLET_NAMES:
        return False
    return _whole_word(needle, normalised_text)


# -- outlet slug repair -------------------------------------------------------

_SLUG_JUNK = re.compile(r"[^a-z0-9]+")


def _normalise_slug(candidate: str) -> str:
    """`' Blick Romandie'` -> `blick-romandie`: case, whitespace, punctuation, accents."""
    folded = unicodedata.normalize("NFKD", candidate).encode("ascii", "ignore").decode()
    return _SLUG_JUNK.sub("-", folded.lower()).strip("-")


def _edits(a: str, b: str) -> int:
    """Levenshtein distance; the strings here are a dozen characters long."""
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def repair_outlet_slug(
    candidate: str, known: Iterable[str], *, max_edits: int | None = None
) -> str | None:
    """The known slug this id was meant to be, or None.

    Cheap models misspell identifiers: GLM 5.3 flash produced `blic`,
    `blic-romandie`, `tagggnes-anzeiger` and `' Blick Romandie'` in one run
    (2026-08-28), each a typo in an id, not a claim about a newsroom. A repair
    is safe only when it is unambiguous: after normalisation the id must match
    exactly, or be within `max_edits` of exactly *one* known slug and closer to
    it than to any other. `watson-blick` matches nothing that way and stays an
    unknown outlet, which is what it is -- two newsrooms in one field.
    """
    known_list = sorted(set(known))
    normalised = _normalise_slug(candidate)
    if normalised in known_list:
        return normalised
    if len(normalised) < 4:
        return None
    # Two edits for a short id, three once it is long enough that three typos
    # still leave it unmistakable (`tagggnes-anzeiger`, 17 characters).
    default_budget = 2 if len(normalised) < 10 else 3
    budget = max_edits if max_edits is not None else default_budget
    ranked = sorted((_edits(normalised, slug), slug) for slug in known_list)
    if not ranked or ranked[0][0] > budget:
        return None
    if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
        return None
    return ranked[0][1]


def repair_outlet_slugs(
    synthesis: StorySynthesis, known: Iterable[str]
) -> tuple[StorySynthesis, list[str]]:
    """Return the synthesis with repairable slugs fixed, and a log of the repairs.

    Applied before validation, so the unknown-outlet check sees only what could
    not be repaired. The repairs are logged by the caller: a model that needs
    this often is a model to watch.
    """
    known_set = set(known)
    repairs: list[str] = []

    def fix(slug: str | None) -> str | None:
        if slug is None or slug in known_set:
            return slug
        repaired = repair_outlet_slug(slug, known_set)
        if repaired is not None and repaired != slug:
            repairs.append(f"{slug!r} -> {repaired!r}")
            return repaired
        return slug

    perspectives = [
        p.model_copy(update={"outlet_slug": fix(p.outlet_slug) or p.outlet_slug})
        for p in synthesis.perspectives
    ]
    claims = [
        c.model_copy(
            update={
                "outlet_slugs": [fix(slug) or slug for slug in c.outlet_slugs],
                "quote_outlet_slug": fix(c.quote_outlet_slug),
            }
        )
        for c in synthesis.claims
    ]
    if not repairs:
        return synthesis, []
    return synthesis.model_copy(update={"perspectives": perspectives, "claims": claims}), repairs
