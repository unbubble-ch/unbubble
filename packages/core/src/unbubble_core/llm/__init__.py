"""LLM gateway, structured-output contracts and mechanical guardrails."""

from unbubble_core.llm.client import CallResult, LlmClient, LlmError
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.llm.schemas import (
    ArticleExtraction,
    PerspectiveParagraph,
    StorySynthesis,
    SynthesisClaim,
)
from unbubble_core.llm.validation import ValidationReport, validate_synthesis

__all__ = [
    "ArticleExtraction",
    "CallResult",
    "LlmClient",
    "LlmError",
    "PerspectiveParagraph",
    "StorySynthesis",
    "SynthesisClaim",
    "ValidationReport",
    "load_prompt",
    "render",
    "validate_synthesis",
]
