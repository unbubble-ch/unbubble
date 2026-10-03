"""How long a reaction still belongs to the occurrence it reacts to.

The membership rule of decision 0022, in the form the owner settled on
2026-10-03 (decision 0027, question 2): what someone *says* about an
occurrence within about this many hours belongs to its story; what someone
*does* with consequences of its own (a decision, a vote, an arrest, a filing),
or anything later that is news in itself, is a new story.

A language model applies the rule, reading it in prose in
`prompts/confirm_event.md` and `prompts/confirm_attachment.md`, and the
commentary linker applies it as a time bound when it asks whether two stories
are one occurrence (`unbubble_pipeline.clustering.commentary`). The number
lives in the package both services share so the methodology API can serve the
value the pipeline uses, and `tests/test_prompts.py` holds the prompts to it.
"""

from __future__ import annotations

__all__ = ["NEWS_CYCLE_HOURS"]

NEWS_CYCLE_HOURS = 48
