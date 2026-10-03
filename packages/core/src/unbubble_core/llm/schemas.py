"""Pydantic contracts for the two LLM stages.

Every model output is validated against these. On failure the caller retries
once with the validation error injected into the prompt, then dead-letters.
Unvalidated output is never published (docs/ARCHITECTURE.md 5, 7.1).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from unbubble_core.enums import AnalysisScope, Language

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def repeated_sentences(text: str) -> list[str]:
    """Sentences (normalised) that occur more than once -- the signature of a loop."""
    seen: set[str] = set()
    repeats: list[str] = []
    for sentence in _SENTENCE_SPLIT.split(text):
        key = re.sub(r"\W+", " ", sentence.lower()).strip()
        if len(key) < 25:
            continue
        if key in seen and sentence not in repeats:
            repeats.append(sentence)
        seen.add(key)
    return repeats


class Trilingual(BaseModel):
    """One string per language, for text the reader must get in their own.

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


class OpinionLabel(BaseModel):
    """Report or opinion, for one article, from its headline, teaser and opening.

    The one label the commentary linker and the debate gate need on *every*
    fetched article, not only on story members (docs/decisions/0012). Kept to
    two fields on purpose: this call runs five hundred times a day, and the
    full Stage 1 extract it would otherwise take costs ten times as much for
    material no reader will see. ``genre`` is an audit trail for the label,
    never displayed.
    """

    model_config = ConfigDict(extra="forbid")

    is_opinion: bool
    genre: str = Field(max_length=30)


class ArticleKindLabel(BaseModel):
    """Report, perspective or discard, for one article (docs/decisions/0023).

    ``reason`` is the audit trail an operator reads when a placement looks
    wrong; it is stored beside the kind and never displayed.
    """

    model_config = ConfigDict(extra="forbid")

    kind: Literal["report", "perspective", "discard"]
    reason: str = Field(max_length=400)


class EventGroup(BaseModel):
    """One occurrence the model found in a discovery cluster."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(max_length=300)
    article_ids: list[str]


class EventPartition(BaseModel):
    """A discovery cluster split into occurrences (docs/decisions/0022).

    The ids are the short handles the prompt assigned, not article ids: a
    model copying a UUID is a model that can invent one, and the caller
    checks mechanically that every handle it gave appears exactly once.
    """

    model_config = ConfigDict(extra="forbid")

    events: list[EventGroup]
    unrelated: list[str]


class DebateQuestion(BaseModel):
    """One concrete question that several pieces of a debate group argue."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=300)
    article_ids: list[str]


class DebatePartition(BaseModel):
    """A group of perspectives split by the question they argue (docs/decisions/0023).

    Handles, not article ids, for the reason `EventPartition` gives.
    """

    model_config = ConfigDict(extra="forbid")

    questions: list[DebateQuestion]
    unrelated: list[str]


#: How a proposed article relates to a running story. Only ``same_event``
#: makes a member; a ``new_event`` founds its own story, ``commentary`` is
#: for the commentary linker, ``different_event`` is refused.
Relation = Literal["same_event", "new_event", "commentary", "different_event"]


class AttachmentVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    article_id: str
    relation: Relation
    reason: str = Field(max_length=500)


class AttachmentVerdicts(BaseModel):
    """One relation per candidate a tracking run proposes for one story."""

    model_config = ConfigDict(extra="forbid")

    verdicts: list[AttachmentVerdict]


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
    gists: Trilingual
    #: The newsroom's own headline in each language. A reader who cannot read
    #: French learns nothing from an untranslated French headline -- they stay
    #: in exactly the bubble this product exists to open. Translated, not
    #: neutralised: the point is to see what *that* newsroom chose to
    #: emphasise, so the angle survives the translation.
    headlines: Trilingual
    #: How the piece *argues*, as against ``tone``, which is how it sounds.
    #: Word choice, sensational versus measured phrasing, named versus unnamed
    #: sources. The evidence for the "by language" half of a story's insight.
    #:
    #: Named ``diction`` rather than the more obvious ``register`` because that
    #: shadows an attribute on Pydantic's BaseModel, which Pydantic warns about
    #: and which would be a silent trap later.
    #:
    #: 400 rather than 200. The cap was always binding and nobody noticed:
    #: across 1946 extractions before the provider switch the mean length was
    #: 184-198 characters against a 200 limit, so the model was writing to the
    #: edge every time and the previous one simply stopped there. The official
    #: DeepSeek Flash API does not, and a schema violation costs the whole
    #: extraction -- 1661 failures in 31 hours, 58% of Stage 1. A limit that a
    #: well-behaved answer sits 1% below is a tripwire, not a bound.
    diction: str = Field(default="", max_length=400)
    #: What a reader would expect this piece to address and it does not.
    #: The evidence for the "what is not said" half of a story's insight, so
    #: it has to be checkable against the text rather than speculative.
    omissions: list[str] = Field(default_factory=list, max_length=4)


class PerspectiveParagraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outlet_slug: str
    text: str

    #: In its original language; the paragraph carries the translation.
    quote: str | None = None
    #: The language of the piece the quote was verified in. A card reads all of
    #: a newsroom's pieces, which can be in two languages, so the article the
    #: page leads with does not tell which one a quote came from.
    quote_language: Language | None = None
    #: Set by the caller from the evidence actually used: the most complete
    #: text basis among the pieces read. Older published rows predate
    #: limited-preview analysis and therefore legitimately default to full text.
    evidence_scope: AnalysisScope = AnalysisScope.FULL_TEXT
    #: Whether every piece this card reads is a commentary. Cards written
    #: before one card covered all of a newsroom's pieces (docs/decisions/0030)
    #: came one per outlet and kind, and this told the two apart.
    is_commentary: bool = False
    #: How many of the newsroom's pieces the card was written from. What the
    #: page's «aus N Beiträgen» line states, so that line can only say what the
    #: call read. Cards stored before the field were written from one article.
    pieces_read: int = Field(default=1, ge=1)
    #: Digest of the exact prompt this card was written from -- the framing
    #: evidence, the outlet profile, the language. A re-write of the story
    #: whose input for this outlet is unchanged copies the card instead of
    #: paying for the same answer again; the digest is what "unchanged" means.
    #: None on cards written before this existed, which are never reused.
    input_digest: str | None = None


#: The application-side cap on a card, above the 600 characters the prompt asks
#: for. A card is a paragraph beside the article, not a second article.
PERSPECTIVE_MAX_CHARS = 900


class ArticlePerspective(BaseModel):
    """One newsroom's angle, from a call that saw only that newsroom's article.

    No `outlet_slug`: the caller asked about one specific article, so which
    newsroom this describes is known rather than claimed. That removes
    misattribution by construction -- the model cannot put NZZ's framing under
    Blick's name when it was never told Blick exists.
    """

    model_config = ConfigDict(extra="forbid")

    #: Substance, not a placeholder. Measured 2026-08-28: one OpenRouter host
    #: answered the perspective call with the literal `{"text": "..."}` twice in
    #: three tries -- valid JSON, empty card. The schema retry then feeds this
    #: error back and, failing twice, the perspective is dropped rather than shown.
    # Do not put ``max_length`` on the Field.  OpenAI-compatible constrained
    # decoding exposes it as JSON Schema ``maxLength`` and DeepSeek v4 flash
    # responded by filling that boundary exactly: 21 of 25 apparently valid
    # production canary paragraphs were 2,400 characters long and ended in the
    # middle of a word.  The limit is the validator below instead, which the
    # decoder never sees: exceeding it causes a corrective retry that names
    # the length rather than server-side truncation that still parses as JSON.
    # The prompt asks for 600 characters, so a well-behaved answer sits well
    # under the cap instead of writing to its edge.
    text: str = Field(min_length=60)

    @field_validator("text")
    @classmethod
    def _not_a_placeholder(cls, value: str) -> str:
        letters = sum(ch.isalpha() for ch in value)
        if letters < 40 or value.strip().strip(".…") == "":
            raise ValueError("perspective text is a placeholder, not a paragraph")
        if len(value) > PERSPECTIVE_MAX_CHARS:
            raise ValueError(
                f"perspective is {len(value)} characters; write 2 to 3 sentences "
                "and no more than 600 characters"
            )
        if value.rstrip()[-1:] not in ".!?…\"'»”":
            raise ValueError("perspective ends mid-sentence; finish with terminal punctuation")
        repeated = repeated_sentences(value)
        if repeated:
            # A repetition loop. Measured 2026-08-28 on DeepSeek v4 flash via
            # one fp4 host: the paragraph was written twice over, ran past the
            # old 1200-character cap, and the schema retry -- told only that it
            # was too long -- returned the same loop cut off mid-sentence, which
            # then passed. The error now names the real fault, so the retry
            # rewrites rather than truncates; a second loop drops the paragraph.
            raise ValueError(f"perspective repeats itself: {repeated[0][:80]!r} appears twice")
        return value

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

    The section fields mirror the fixed structure in docs/ARCHITECTURE.md 7.2. There is no
    conclusion field, on purpose: the prompt forbids rendering a verdict.
    """

    model_config = ConfigDict(extra="forbid")

    language: Language
    #: A neutral headline for the whole story, in the target language. The feed
    #: and story page show this instead of one outlet's headline: naming a
    #: story in a single newsroom's voice is the thing this product exists to
    #: avoid. Kept short enough to work as a page title.
    headline: str = Field(max_length=120)
    #: The lead text at the top of the story page: what happened, then where
    #: the coverage divides -- by content, by language, and by what is left
    #: unsaid -- naming newsrooms as it goes. Longer and more concrete than
    #: ``shared_facts``, which is only the agreed skeleton. Capped because a
    #: retelling long enough to replace the article is a product failure, not
    #: a thorough summary (docs/product.md 1.3).
    insight: str = Field(default="", max_length=1800)
    #: "Worum es geht" -- 2-3 sentences of facts all outlets agree on.
    shared_facts: str
    #: One short paragraph per *article*, keyed by outlet slug. Not produced by
    #: this call any more: each is generated separately from a single article,
    #: because paragraphs written side by side refer to each other ("nennt die
    #: gleichen Zahlen") and the page renders them as independent cards. The
    #: pipeline fills this in before validation and storage, so everything
    #: downstream still sees one complete synthesis.
    perspectives: list[PerspectiveParagraph] = Field(default_factory=list)
    #: "Was fehlt" -- which region or side has not covered this, or thinly.
    blind_spots: str
    claims: list[SynthesisClaim] = Field(default_factory=list)
