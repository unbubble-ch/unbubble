"""Shapes this API serves and nothing else does.

Split from ``unbubble_core.schemas`` because the two answer different
questions. Core holds the vocabulary the pipeline and the API must agree on: a
story, an outlet, a rating and its citation. What lives here is a *view* --
the methodology report, the balance audit, the front page -- assembled for one
page and meaningful to no other consumer.

Keeping them together had a concrete cost: `unbubble_core.frontpage` imported
`StorySummary`, a response model, to type its ranking rule, so a domain
algorithm was expressed in terms of HTTP output and its tests had to fabricate
response-shaped objects to call it.
"""

from unbubble_api.schemas.ai import (
    AiReport,
    CorpusScale,
    CostComparison,
    FootprintEstimate,
    ModelUse,
    PromptFile,
    TokenUsage,
)
from unbubble_api.schemas.balance import (
    AnalysisBreakdown,
    BalanceReport,
    BalanceScope,
    LeanBreakdown,
    OutletTally,
    RegionBreakdown,
)
from unbubble_api.schemas.methodology import (
    ClusteringParameters,
    CommentaryParameters,
    CorpusStats,
    CostByPurpose,
    CostStats,
    DebateParameters,
    EmbeddingMap,
    EmbeddingParameters,
    EmbeddingPoint,
    FrontpageParameters,
    GuardrailFailure,
    GuardrailStats,
    IngestionParameters,
    MethodologyParameters,
    MethodologyReport,
    PairRelationship,
    RelationshipSample,
    SingletonParameters,
    SourceStats,
    StoryGateParameters,
    StoryStats,
    StoryTrackingParameters,
    SynthesisParameters,
    SynthesisStats,
    TriageStats,
)
from unbubble_api.schemas.page import Health, HomePage, Section

__all__ = [
    "AiReport",
    "AnalysisBreakdown",
    "BalanceReport",
    "BalanceScope",
    "ClusteringParameters",
    "CommentaryParameters",
    "CorpusScale",
    "CorpusStats",
    "CostByPurpose",
    "CostComparison",
    "CostStats",
    "DebateParameters",
    "EmbeddingMap",
    "EmbeddingParameters",
    "EmbeddingPoint",
    "FootprintEstimate",
    "FrontpageParameters",
    "GuardrailFailure",
    "GuardrailStats",
    "Health",
    "HomePage",
    "IngestionParameters",
    "LeanBreakdown",
    "MethodologyParameters",
    "MethodologyReport",
    "ModelUse",
    "OutletTally",
    "PairRelationship",
    "PromptFile",
    "RegionBreakdown",
    "RelationshipSample",
    "Section",
    "SingletonParameters",
    "SourceStats",
    "StoryGateParameters",
    "StoryStats",
    "StoryTrackingParameters",
    "SynthesisParameters",
    "SynthesisStats",
    "TokenUsage",
    "TriageStats",
]
