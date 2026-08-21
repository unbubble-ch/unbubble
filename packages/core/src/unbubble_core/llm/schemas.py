"""Pydantic contracts for the two LLM stages.

Every model output is validated against these. On failure the caller retries
once with the validation error injected into the prompt, then dead-letters.
Unvalidated output is never published (CLAUDE.md 5, 7.1).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from unbubble_core.enums import Language


class Gists(BaseModel):
    """One-line summary in each of the three languages.

    Spelled out as three fields rather than ``dict[Language, str]``: the
    dict form makes Pydantic emit ``propertyNames``, which the Apertus
    serving stack's grammar engine rejects outright. Being explicit also
    states the trilingual requirement instead of hoping for it.
    """

    model_config = ConfigDict(extra="forbid")

    de: str
    fr: str
    it: str

    def as_dict(self) -> dict[str, str]:
        return {"de": self.de, "fr": self.fr, "it": self.it}


class ArticleExtraction(BaseModel):
    """Stage 1 output, produced per article in the article's own language."""

    model_config = ConfigDict(extra="forbid")

    key_claims: list[str] = Field(min_length=1, max_length=6)
    #: The angle the piece takes, e.g. "costs", "EU relations", "security".
    frame: str = Field(max_length=120)
    tone: str = Field(max_length=60)
    #: Optional, and short: quotes are capped at 25 words downstream.
    notable_quote: str | None = None
    is_opinion: bool
    topic_tags: list[str] = Field(default_factory=list, max_length=6)
    #: One-line gist per language, including the article's own.
    gists: Gists


class PerspectiveParagraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outlet_slug: str
    text: str
    #: In its original language; the paragraph carries the translation.
    quote: str | None = None


class SynthesisClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str
    #: Outlet slugs, resolved to ids after validation. Every slug here must
    #: appear in the input extracts -- a hallucinated outlet is the worst
    #: possible failure mode for this product.
    outlet_slugs: list[str] = Field(default_factory=list)
    quote: str | None = None
    quote_outlet_slug: str | None = None


class StorySynthesis(BaseModel):
    """Stage 2 output, produced once per target language.

    The section fields mirror the fixed structure in CLAUDE.md 7.2. There is no
    conclusion field, on purpose: the prompt forbids rendering a verdict.
    """

    model_config = ConfigDict(extra="forbid")

    language: Language
    #: A neutral headline for the whole story, in the target language. The feed
    #: and story page show this instead of one outlet's headline: naming a
    #: story in a single newsroom's voice is the thing this product exists to
    #: avoid. Kept short enough to work as a page title.
    headline: str = Field(max_length=120)
    #: "Worum es geht" -- 2-3 sentences of facts all outlets agree on.
    shared_facts: str
    #: One short paragraph per *newsroom*, keyed by outlet slug.
    perspectives: list[PerspectiveParagraph] = Field(min_length=1)
    #: "Was fehlt" -- which region or side has not covered this, or thinly.
    blind_spots: str
    claims: list[SynthesisClaim] = Field(default_factory=list)
