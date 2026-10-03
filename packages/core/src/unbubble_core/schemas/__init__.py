"""Display-safe Pydantic shapes shared by more than one consumer.

What lives here is the vocabulary of the domain -- a story, an outlet, a
rating and its citation -- which the pipeline and the API both have to agree
on. Shapes that exist only to render one page moved into the API package:
a methodology report is a view of this data, not part of it, and core was
importing a response model to type a ranking rule because of that mixture.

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
    CardCoverage,
    CardOutlet,
    Coverage,
    LeanBucket,
    NewsroomRef,
    Perspective,
    PreviewImage,
    RelatedStory,
    StoryCard,
    StoryCommentaryRead,
    StoryDetail,
    StorySource,
    StorySummary,
    SynthesisClaim,
    SynthesisRead,
)

__all__ = [
    "ArticleTeaser",
    "CardCoverage",
    "CardOutlet",
    "Citation",
    "Coverage",
    "DisplaySchema",
    "I18nString",
    "LeanBucket",
    "NewsroomRead",
    "NewsroomRef",
    "OutletDetail",
    "OutletRead",
    "OwnerRead",
    "Page",
    "Perspective",
    "PreviewImage",
    "PublisherDetail",
    "PublisherNewsroom",
    "RatingRead",
    "RelatedStory",
    "StoryCard",
    "StoryCommentaryRead",
    "StoryDetail",
    "StorySource",
    "StorySummary",
    "SynthesisClaim",
    "SynthesisRead",
]
