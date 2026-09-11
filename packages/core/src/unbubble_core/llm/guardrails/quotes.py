"""Quotes: short, verbatim, and attributed to the newsroom that wrote them.

Attributing words to a newsroom that never wrote them is the worst failure this
product can commit (docs/ARCHITECTURE.md 7.3). Every finding here routes to the same
bucket -- the quote is deleted, the document survives -- so the checks return
plain messages and leave the routing to the caller.
"""

from __future__ import annotations

from collections.abc import Mapping

from unbubble_core.llm.guardrails.text import normalise, word_count
from unbubble_core.llm.schemas import StorySynthesis


def attributed_quotes(synthesis: StorySynthesis) -> list[tuple[str, str]]:
    """Every quote in the output paired with the slug it is attributed to.

    A claim may carry a quote without naming its source; `'?'` stands in so the
    quote is still length-checked and still counted against the one-per-newsroom
    rule rather than escaping both by having nobody to blame.
    """
    quotes = [(p.outlet_slug, p.quote) for p in synthesis.perspectives if p.quote]
    quotes += [(c.quote_outlet_slug or "?", c.quote) for c in synthesis.claims if c.quote]
    return [(slug, quote) for slug, quote in quotes if quote is not None]


def quote_problems(
    synthesis: StorySynthesis,
    *,
    sources: Mapping[str, str],
    quote_max_words: int = 25,
) -> list[str]:
    """Quotes that are too long, missing from their source, or moved between them.

    ``sources`` maps outlet slug to that outlet's *normalised* Stage 1 extract.
    Keyed by outlet on purpose: a quote has to be found in the extract of the
    outlet it is attributed to. Checking against the pooled text of every source
    lets the model move a real sentence from one newsroom to another, which
    reads as authoritative and is false. Apertus did exactly that on the first
    live run: it attributed an RTS quote, in French, to SRF.

    A quote whose slug is unknown is skipped rather than reported twice -- the
    unknown-outlet check has already failed the document for it.
    """
    problems: list[str] = []
    quotes = attributed_quotes(synthesis)
    for slug, quote in quotes:
        if word_count(quote) > quote_max_words:
            problems.append(f"quote from {slug!r} exceeds {quote_max_words} words")
        needle = normalise(quote).strip("\"' ")
        haystack = sources.get(slug)
        if haystack is None:
            continue
        if needle not in haystack:
            found_in = [other for other, text in sources.items() if needle in text]
            if found_in:
                problems.append(f"quote attributed to {slug!r} actually belongs to {found_in[0]!r}")
            else:
                problems.append(f"quote from {slug!r} not found in its own extract")

    # docs/ARCHITECTURE.md 7.2 allows at most one attributed quote per newsroom, so a
    # second one is a newsroom quoted twice rather than a comparison.
    seen: set[str] = set()
    for slug, _ in quotes:
        if slug in seen:
            problems.append(f"more than one quote attributed to {slug!r}")
        seen.add(slug)
    return problems
