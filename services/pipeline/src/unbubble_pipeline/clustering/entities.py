"""Named entities as a cross-language signal.

Embeddings carry meaning across languages; names, places and numbers carry
identity. "Valérie Dittli", "Crans-Montana" and "36" look nearly the same in
German, French and Italian, so entity overlap is the cheap lexical check that
stops clustering from resting on embeddings alone (docs/ARCHITECTURE.md 4.4).
"""

import re
import unicodedata
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import structlog

from unbubble_core.enums import Language

log = structlog.get_logger(__name__)

MODELS: dict[Language, str] = {
    Language.DE: "de_core_news_sm",
    Language.FR: "fr_core_news_sm",
    Language.IT: "it_core_news_sm",
}

#: Entity types that identify an event. Dates and money are deliberately out:
#: they are too common to discriminate and too often wrong in extraction.
KEEP_LABELS = frozenset({"PER", "PERSON", "LOC", "GPE", "ORG", "MISC", "EVENT", "FAC", "NORP"})

#: Long numbers are strong identity signals across languages: casualty counts,
#: sums, ages, case numbers.
# Swiss thousands separators include the apostrophe in both its typographic
# and ASCII forms: 10'000 as well as the typographic variant.
NUMBER_RE = re.compile("\\b\\d[\\d'\u2019.,]{2,}\\b")

_MIN_ENTITY_CHARS = 3


if TYPE_CHECKING:
    from spacy.language import Language as SpacyPipeline


@lru_cache(maxsize=3)
def _pipeline(language: Language) -> "SpacyPipeline":
    import spacy

    name = MODELS[language]
    # Only NER is needed; disabling the rest roughly triples throughput.
    return spacy.load(name, disable=["lemmatizer", "textcat"])


def normalise(value: str) -> str:
    """Fold case and accents so 'Valérie' matches 'Valerie' across languages."""
    folded = unicodedata.normalize("NFKD", value.strip().casefold())
    stripped = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"[^\w\s-]", "", stripped).strip()


def extract(text: str, language: Language) -> set[str]:
    """Entity and number strings from one article, normalised for comparison."""
    if not text.strip():
        return set()
    try:
        doc: Any = _pipeline(language)(text[:20000])
    except OSError:
        # The model is missing. Degrade to numbers only rather than failing the
        # run: a weaker lexical boost still beats no clustering at all.
        log.warning("entities.model_missing", model=MODELS[language])
        return {normalise(m) for m in NUMBER_RE.findall(text)}

    found: set[str] = set()
    for ent in doc.ents:
        if ent.label_ not in KEEP_LABELS:
            continue
        value = normalise(ent.text)
        if len(value) >= _MIN_ENTITY_CHARS:
            found.add(value)
    found.update(normalise(m) for m in NUMBER_RE.findall(text))
    return {value for value in found if value}


def overlap(a: set[str], b: set[str]) -> float:
    """Jaccard overlap. 0.0 when either side has no entities."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
