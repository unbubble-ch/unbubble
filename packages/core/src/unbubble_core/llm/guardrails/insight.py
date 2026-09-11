"""The lead paragraph's own quality bar.

The insight is the one section whose job is to say *who* framed the story which
way, and the only one whose failures clear a field instead of vetoing the
document: an insight that names nobody is weak, not false, and deleting it left
the page with no analysis at all (docs/project-status.md 9, Phase 3).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from unbubble_core.llm.guardrails.outlets import mentions_outlet
from unbubble_core.llm.guardrails.text import SENTENCE_END, content_words, normalise

#: Above this share of its opening sentence already appearing in the abstract,
#: the insight is retelling rather than analysing.
ABSTRACT_OVERLAP_MAX = 0.6

#: A first sentence shorter than this carries too few content words for the
#: overlap ratio to mean anything.
_MIN_MEASURABLE_WORDS = 6

#: The insight must name at least this many covering newsrooms, and the check
#: only applies once at least this many exist to name.
_MIN_NAMED_NEWSROOMS = 2


def contains_quotation_mark(insight: str) -> bool:
    """Whether the insight quotes, which nothing downstream can verify.

    The quote checks verify every quotation against the extract of the newsroom
    it is attributed to, but they can only do that for quotes carried in a
    structured field with a slug beside them. A quoted sentence inside the
    insight prose has no slug attached, so nothing can confirm who said it or
    whether they said it at all. The prompt forbids quoting there; this makes it
    mechanical, because an unverifiable quotation in the most prominent text on
    the page is exactly the failure the quote checks exist to prevent.
    """
    return bool(re.search(r'["“”„«»]', insight))


def restates_abstract(insight: str, shared_facts: str, *, threshold: float = 0.6) -> float:
    """How much of the insight's first sentence is already in the abstract.

    Returns the share of the opening sentence's content words that occur in
    `shared_facts`, so the caller can report the number. On the page the
    abstract stands directly above the insight; an opening sentence that
    repeats it ("Neun Jahre nach dem Bergsturz, der acht Wanderer das Leben
    kostete, beginnt der Prozess") is the owner's observation of 2026-08-28,
    and it was nearly universal because the prompt asked for it. The prompt
    no longer does; this catches the habit where it survives.
    """
    first = SENTENCE_END.split(insight.strip(), maxsplit=1)[0] if insight.strip() else ""
    words = content_words(first)
    if len(words) < _MIN_MEASURABLE_WORDS:
        return 0.0
    abstract = content_words(shared_facts)
    return len(words & abstract) / len(words)


def undernamed_newsrooms(insight: str, covering: Mapping[str, str]) -> str | None:
    """The complaint that the insight names too few newsrooms, or None.

    Its whole job is to show a reader *who* framed the story which way. Left to
    itself the model wrote round it -- "die deutschsprachigen Redaktionen
    betonen die politische Dimension" -- which is unfalsifiable by the reader
    and unverifiable by us. Naming is also always safe: saying which newsrooms
    agree is as nameable as saying which disagree, so this cannot push the model
    into inventing a divide. Enforced mechanically because the client retries
    once with the failure in the prompt, which is a far stronger lever than
    asking politely.
    """
    if not insight.strip() or len(covering) < _MIN_NAMED_NEWSROOMS:
        return None
    normalised_insight = normalise(insight)
    named = {
        slug for slug, name in covering.items() if mentions_outlet(normalised_insight, slug, name)
    }
    if len(named) >= _MIN_NAMED_NEWSROOMS:
        return None
    return (
        f"insight names {len(named)} of {len(covering)} covering newsrooms; "
        f"it must name at least two so a reader can see who framed what"
    )
