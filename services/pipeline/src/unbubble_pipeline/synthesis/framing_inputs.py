"""Shared framing input schema and source-scoped, cache-stable rendering."""

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from unbubble_core.llm.guardrails.terms import MAX_TERM_WORDS
from unbubble_core.llm.guardrails.text import normalise, word_count
from unbubble_core.llm.prompts import xml_element, xml_text
from unbubble_core.ratings import bucket_of


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lens: Literal[
        "word_choice",
        "certainty",
        "sourcing",
        "framing",
        "omissions",
        "portrayal",
        "headline",
        "structure",
    ]
    voice: str
    treatment: Literal[
        "narrator_assertion",
        "neutral_attribution",
        "distancing",
        "contested",
        "editorial_selection",
    ]
    observation: str
    paragraphs: list[int] = Field(min_length=1)
    strength: Literal["weak", "moderate", "strong"]
    counterevidence: str
    counter_paragraphs: list[int]


class Term(BaseModel):
    """A word the article itself uses, copied verbatim, with whose word it is.

    `voice` matters as much as the word. «belle» in the narrator's sentence is
    the newsroom's choice; «belle» in a quoted minister's is the minister's,
    and writing "Le Courrier nennt es «belle»" for the second would put a
    politician's vocabulary in a newsroom's mouth.
    """

    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=80)
    voice: str
    paragraph: int


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[Finding] = Field(max_length=4)
    #: Optional in the schema so a model that returns no terms still yields its
    #: findings; the prompt asks for the key every time.
    terms: list[Term] = Field(default_factory=list, max_length=6)
    limits: str


#: What Stage 2 is shown per article. Four per article gave a writer reading
#: six articles some twenty quotable words, and it read that as licence to
#: quote everywhere (sample of 2026-09-24); the prompt asks for two, and a
#: third is dropped rather than failing an otherwise sound analysis.
MAX_TERMS = 2


def validate_references(evidence: Evidence, paragraph_count: int) -> None:
    """Every cited paragraph exists; 0 is the headline.

    The headline is numbered because it is where a newsroom's most loaded word
    often sits, and the lens comparing headline and body has to be able to
    cite it. Unnumbered, the model cited it as 0 anyway and the whole analysis
    was discarded: 11 of 92 articles on a sample of 2026-09-24.
    """
    if any(
        i < 0 or i > paragraph_count
        for finding in evidence.findings
        for i in finding.paragraphs + finding.counter_paragraphs
    ):
        raise ValueError("Evidence cites a nonexistent paragraph")


def verified_terms(
    evidence: Evidence, paragraphs: list[str], headline: str = ""
) -> tuple[list[Term], int]:
    """The terms that really stand in the paragraph they cite, and how many did not.

    This is the whole reason a quoted word can reach a reader: Stage 2 never
    sees the article, so a term is checked here, once, against the text it came
    from, and only what passes is stored. A term that fails is dropped, not the
    analysis around it -- the findings are paraphrase and stand on their own --
    and the count is kept on the extraction so the loss stays visible.
    """
    kept: list[Term] = []
    seen: set[str] = set()
    for term in evidence.terms:
        needle = normalise(term.text).strip("\"' ")
        if (
            not needle
            or needle in seen
            or word_count(term.text) > MAX_TERM_WORDS
            or not 0 <= term.paragraph <= len(paragraphs)
            or needle not in normalise([headline, *paragraphs][term.paragraph])
        ):
            continue
        seen.add(needle)
        kept.append(term.model_copy(update={"text": term.text.strip().strip("\"'«»„“” ")}))
    kept = kept[:MAX_TERMS]
    return kept, len(evidence.terms) - len(kept)


def stable(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def source_data(
    title: str, paragraphs: list[str], *, scope: str = "retrieved article text"
) -> dict[str, Any]:
    return {
        "headline": title,
        # A list preserves source order under stable(sort_keys=True). A mapping
        # ordered "1", "10", ..., "2" silently falsified article-ending claims.
        "paragraphs": [{"number": i, "text": p} for i, p in enumerate(paragraphs, 1)],
        "scope": scope,
        "structure_limits": "Body may include related links and embedded audio teasers; "
        "these are not the article headline. Images and audio contents are not supplied.",
    }


def render_source(title: str, paragraphs: list[str], *, scope: str) -> str:
    """The article as the framing analysis reads it: numbered paragraphs in tags.

    Numbered so findings and terms can cite a paragraph and be checked against
    it; in tags, escaped, so no sentence in the article can close the block and
    speak as the prompt.
    """
    body = "\n".join(
        xml_element("paragraph", xml_text(text), n=number)
        for number, text in enumerate(paragraphs, 1)
    )
    return xml_element(
        "article",
        xml_element("headline", xml_text(title), n=0) + "\n" + xml_element("body", body),
        scope=scope,
    )


def profile_for(outlet: Any, settings: Any) -> dict[str, Any]:
    owner = outlet.newsroom.owner
    # Only carry ownership details when this record has provenance. Funding
    # shares are not in the schema; never derive them from the paywall model.
    ownership = (
        {
            key: getattr(owner, key)
            for key in ("name", "legal_form", "controlled_by", "shareholders", "ties", "source_url")
        }
        if owner.source_url
        else {"status": "unsourced; omitted"}
    )
    return {
        "outlet": outlet.name,
        "language": outlet.language.value,
        "measured_position": bucket_of(outlet, settings),
        "rating_sources": [r.source_citation for r in outlet.ratings],
        "ownership": ownership,
        "funding_breakdown": "unknown",
    }
