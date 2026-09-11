"""Which stored headline translations may actually be shown.

Seeing a French headline rendered as the German one puts the reader back in the
bubble this product exists to open, only now misinformed about whose words they
are reading -- so a slot that was not really translated must be treated as
absent, and the page falls back to the original with a language tag.

The rule lived in three places at once: Stage 1 filtered slots on write, the API
filtered them again on read, and the repair pass needed the same test to find
its work. Three copies of one predicate is how a slot ends up accepted by one
and rejected by another. It lives here, and all three call it.

The read-side check is not redundant with the write-side one. Rows written
before a rule existed keep whatever the model said, and this is what stops them
from being served: two articles in the corpus still carry their own French and
Italian titles in the German slot, written by an intermediate prompt version.
"""

from __future__ import annotations

import structlog

from unbubble_core.enums import ALL_LANGUAGES, Language
from unbubble_core.text import detect

__all__ = [
    "is_usable",
    "missing",
    "usable",
]

log = structlog.get_logger(__name__)


def is_usable(candidate: str | None, *, original: str, target: Language) -> bool:
    """Whether ``candidate`` is a translation of ``original`` fit to display.

    Two ways a slot fails. It is the original headline handed back unchanged --
    reliably so for live-ticker titles like "En direct, guerre en Ukraine - ...",
    which the model seems to read as a name rather than a sentence. Or `langid`
    positively identifies it as some language other than the slot's.

    Detection returning None is not a failure. Headlines are short and often
    carry no function words at all, so silence there means "cannot tell", and a
    plausible translation is kept rather than discarded on no evidence.
    """
    if candidate is None:
        return False
    text = candidate.strip()
    if not text or text == original.strip():
        return False
    detected = detect(text)
    return detected is None or detected == target


def usable(stored: dict[str, str] | None, *, original: str, language: Language) -> dict[str, str]:
    """The subset of ``stored`` that may be kept, keyed by language code.

    The article's own language keeps its slot unconditionally: it holds the
    original, which is not a translation and so cannot fail a translation test.
    Callers that render a headline drop it separately -- sending the same string
    twice would have the page write the headline over itself -- but that is a
    display concern, not a reason to store the column half-empty.
    """
    out: dict[str, str] = {}
    for code, text in (stored or {}).items():
        try:
            target = Language(code)
        except ValueError:
            log.warning("headlines.unknown_language_slot", code=code)
            continue
        if target == language:
            if text and text.strip():
                out[code] = text.strip()
        elif is_usable(text, original=original, target=target):
            out[code] = text.strip()
    return out


def missing(stored: dict[str, str] | None, *, original: str, language: Language) -> list[Language]:
    """The languages this article still needs a headline in."""
    have = usable(stored, original=original, language=language)
    return [lang for lang in ALL_LANGUAGES if lang != language and lang.value not in have]
