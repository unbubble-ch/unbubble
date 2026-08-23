"""Display-safe Pydantic schemas: the *only* shapes the API may serve.

There is deliberately no schema for ``ArticleContent``. Full article text has
no representation here and therefore no way out through the API.
"""

from unbubble_core.schemas.common import Citation, DisplaySchema, I18nString, Page
from unbubble_core.schemas.media import (
    NewsroomRead,
    OutletDetail,
    OutletRead,
    OwnerRead,
    PublisherDetail,
    PublisherNewsroom,
    RatingRead,
)
from unbubble_core.schemas.story import (
    ArticleTeaser,
    Coverage,
    LeanBucket,
    Perspective,
    StoryDetail,
    StorySource,
    StorySummary,
    SynthesisClaim,
    SynthesisRead,
)

__all__ = [
    "ArticleTeaser",
    "Citation",
    "Coverage",
    "DisplaySchema",
    "I18nString",
    "LeanBucket",
    "NewsroomRead",
    "OutletDetail",
    "OutletRead",
    "OwnerRead",
    "Page",
    "Perspective",
    "PublisherDetail",
    "PublisherNewsroom",
    "RatingRead",
    "StoryDetail",
    "StorySource",
    "StorySummary",
    "SynthesisClaim",
    "SynthesisRead",
]
