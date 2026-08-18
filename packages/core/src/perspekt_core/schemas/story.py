"""Story, article-teaser and synthesis schemas.

Note what is *absent*: there is no field anywhere in this module that can hold
article full text. That is the point (CLAUDE.md 2.2).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from perspekt_core.enums import Language, StoryStatus
from perspekt_core.schemas.common import DisplaySchema
from perspekt_core.schemas.media import OutletRead


class ArticleTeaser(DisplaySchema):
    """A member article as it appears on the story page.

    ``title`` stays in the original language on purpose: seeing the actual
    French headline is part of the bubble-breaking experience. ``gist`` is the
    one-liner underneath it, in the reader's language.
    """

    id: uuid.UUID
    url: str
    title: str
    teaser: str | None = Field(default=None, max_length=400)
    language: Language
    published_at: datetime | None = None
    is_opinion: bool | None = None
    paywalled: bool = False
    outlet: OutletRead
    gist: str | None = None


class SynthesisClaim(DisplaySchema):
    """One claim from the synthesis, with the articles backing it."""

    claim: str
    outlet_ids: list[uuid.UUID] = []
    quote: str | None = None
    quote_outlet_id: uuid.UUID | None = None


class SynthesisRead(DisplaySchema):
    language: Language
    version: int
    output_md: str
    claims: list[SynthesisClaim] = []
    model: str
    created_at: datetime


class StorySummary(DisplaySchema):
    """Feed item. The default feed shows the whole country, not one language."""

    id: uuid.UUID
    slug: str
    status: StoryStatus
    #: Headline shown in the feed, in the reader's language, taken from the
    #: synthesis. Falls back to the most-covered member headline.
    title: str
    #: "7 Artikel, 3 Redaktionen" -- the syndication transparency feature.
    article_count: int
    newsroom_count: int
    language_coverage: list[str] = []
    topic_tags: list[str] = []
    first_published_at: datetime | None = None
    outlets: list[OutletRead] = []


class StoryDetail(StorySummary):
    #: Absent when the synthesis failed validation twice: the page still
    #: renders from extracts and shows "Zusammenfassung folgt" (CLAUDE.md 7.3).
    synthesis: SynthesisRead | None = None
    articles: list[ArticleTeaser] = []
