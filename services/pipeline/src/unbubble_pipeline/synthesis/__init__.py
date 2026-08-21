"""The two-stage synthesis pipeline: extract once, synthesise per language."""

from unbubble_pipeline.synthesis.ledger import dead_letter, record
from unbubble_pipeline.synthesis.stage1 import extract_one, pending_articles
from unbubble_pipeline.synthesis.stage2 import (
    build_input,
    stories_needing_synthesis,
    synthesise_story,
)

__all__ = [
    "build_input",
    "dead_letter",
    "extract_one",
    "pending_articles",
    "record",
    "stories_needing_synthesis",
    "synthesise_story",
]
