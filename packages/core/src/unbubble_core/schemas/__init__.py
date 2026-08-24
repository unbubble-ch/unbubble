"""Display-safe Pydantic schemas: the *only* shapes the API may serve.

There is deliberately no schema for ``ArticleContent``. Full article text has
no representation here and therefore no way out through the API.
"""

from unbubble_core.schemas.balance import (
    BalanceReport,
    BalanceScope,
    LeanBreakdown,
    OutletTally,
    RegionBreakdown,
)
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
    StoryCommentaryRead,
    StoryDetail,
    StorySource,
    StorySummary,
    SynthesisClaim,
    SynthesisRead,
)

__all__ = [
    "ArticleTeaser",
    "BalanceReport",
    "BalanceScope",
    "Citation",
    "Coverage",
    "DisplaySchema",
    "I18nString",
    "LeanBreakdown",
    "LeanBucket",
    "NewsroomRead",
    "OutletDetail",
    "OutletRead",
    "OutletTally",
    "OwnerRead",
    "Page",
    "Perspective",
    "PublisherDetail",
    "PublisherNewsroom",
    "RatingRead",
    "RegionBreakdown",
    "StoryCommentaryRead",
    "StoryDetail",
    "StorySource",
    "StorySummary",
    "SynthesisClaim",
    "SynthesisRead",
]
