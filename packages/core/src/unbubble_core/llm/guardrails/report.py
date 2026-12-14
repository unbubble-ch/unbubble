"""The verdict object, and what each kind of failure costs.

Separated from the checks because two consumers outside the pipeline read the
bucket names -- the quality report and the methodology page's live guardrail
table -- and neither of them should have to import a regex to learn what a
"failure" is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: The buckets a validation report can fail into, in the order they matter: a
#: hard error vetoes the document, the others clear one field. Shared between
#: the pipeline's quality report and the methodology page's live guardrail
#: table, so the two can never quietly disagree about what a "failure" is.
BUCKETS = (
    "errors",
    "insight_errors",
    "insight_warnings",
    "headline_warnings",
    "blind_spot_errors",
)

#: Quoted literals (outlet slugs, language codes) are what make otherwise-
#: identical guardrail messages look like hundreds of one-offs.
_LITERAL = re.compile(r"'[^']*'")


def shape_of(message: str) -> str:
    """ "quote from 'srf-news' not found..." -> "quote from X not found..."."""
    return _LITERAL.sub("X", message)


@dataclass(slots=True)
class ValidationReport:
    """The verdict, split by what a failure actually costs.

    ``errors`` are claims that would be false if published -- a hallucinated
    outlet, a moved quote, a language region wrongly called silent. Those veto
    the whole synthesis, because a document containing a lie cannot be part-way
    published.

    ``insight_errors`` disqualify the insight itself without touching the rest.
    Only one thing lands here: a quotation the insight cannot prove. A quote in
    that field carries no slug, so the only words it may put in quotation marks
    are a newsroom's verified terms, in a sentence naming it. Clearing the field
    removes the risk, and vetoing the whole synthesis for it would throw away
    perfectly good perspectives, shared facts and blind spots -- the page falls
    back to the shared-facts section, exactly as it did before the field
    existed.

    ``blind_spot_errors`` work the same way for the "Was fehlt" section. A claim
    that a region went silent when it did not is false, but the falsehood is
    confined to that one sentence, and this is by far the most common failure
    the model produces. Rejecting the document for it meant the reader lost the
    insight, the shared facts and every perspective as well, and was served a
    stale synthesis from before the insight existed. Clearing the section
    removes the false claim completely and keeps everything that was right.

    ``insight_warnings`` are weaknesses, not faults. An insight that names no
    newsrooms is unverifiable by a reader and worth one more attempt, so a
    warning triggers the retry -- but it is not false, and deleting it left the
    page with no analysis at all, which is a worse answer to "what does the
    coverage look like" than a general one. On a wire-service poll story where
    every newsroom reports the same figures, "all of them report the numbers
    and each leaves something out" is the honest finding, and the model refuses
    to name names for it however hard it is pushed. So: try again, then publish
    what came back and leave the shortfall on the record for the reviewer.
    """

    ok: bool = True
    errors: list[str] = field(default_factory=list)
    insight_errors: list[str] = field(default_factory=list)
    insight_warnings: list[str] = field(default_factory=list)
    #: A follow-up's headline that repeats an earlier step or names no step
    #: (`guardrails.steps`). Like an insight warning: one more attempt, then
    #: publish what came back and leave the shortfall on the record.
    headline_warnings: list[str] = field(default_factory=list)
    blind_spot_errors: list[str] = field(default_factory=list)
    quote_errors: list[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.ok = False
        self.errors.append(message)

    def fail_insight(self, message: str) -> None:
        self.insight_errors.append(message)

    def warn_insight(self, message: str) -> None:
        self.insight_warnings.append(message)

    def warn_headline(self, message: str) -> None:
        self.headline_warnings.append(message)

    def fail_blind_spots(self, message: str) -> None:
        self.blind_spot_errors.append(message)

    def fail_quote(self, message: str) -> None:
        """A quote that cannot be verified is removed, not a reason to bin the
        document.

        Attributing words to a newsroom that never wrote them is the worst
        failure this product can commit (docs/ARCHITECTURE.md 7.3), so an unverifiable
        quote must never be published -- but *deleting* it makes the document
        true again, and the framing paragraph around it is untouched. Vetoing
        instead threw away a whole trilingual synthesis over one misattributed
        sentence, and by the quality report that was 265 of 688 guardrail
        failures: the single largest cause, in four shapes that read as
        unrelated.

        A quote is a garnish here, not the argument. docs/ARCHITECTURE.md 7.2 allows "max
        one attributed quote" per newsroom -- allows, not requires.
        """
        self.quote_errors.append(message)

    @property
    def drop_insight(self) -> bool:
        return bool(self.insight_errors)

    @property
    def drop_blind_spots(self) -> bool:
        return bool(self.blind_spot_errors)

    @property
    def drop_quotes(self) -> bool:
        return bool(self.quote_errors)

    @property
    def wants_retry(self) -> bool:
        """Whether a second attempt is worth its price.

        Deliberately excludes `quote_errors` and stylistic `insight_warnings`
        (unglossed foreign terms, abstract overlap). Routing quote failures out
        of the hard-veto bucket also put them here, and the retry rate jumped
        from 30% to 100% of quote-affected syntheses overnight. Similarly,
        stylistic insight warnings are recorded for telemetry without dropping
        the insight, so paying a full second Stage 2 call for them is the wrong
        trade -- except when the insight is empty or names too few newsrooms,
        which leaves the reader without a comparative analysis.
        """
        actionable_insight_warning = any(
            "empty" in w or "names " in w for w in self.insight_warnings
        )
        return (
            not self.ok
            or bool(self.insight_errors)
            or actionable_insight_warning
            or bool(self.headline_warnings)
            or bool(self.blind_spot_errors)
        )

    def total_failures(self) -> int:
        return (
            len(self.errors)
            + len(self.insight_errors)
            + len(self.insight_warnings)
            + len(self.headline_warnings)
            + len(self.blind_spot_errors)
            + len(self.quote_errors)
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "insight_errors": list(self.insight_errors),
            "insight_warnings": list(self.insight_warnings),
            "headline_warnings": list(self.headline_warnings),
            "blind_spot_errors": list(self.blind_spot_errors),
            "quote_errors": list(self.quote_errors),
        }


#: The prefix every misstated-lean message carries. Recognising the cause from
#: the message is deliberate: the report records what was wrong in the words a
#: reviewer reads, and the caller needs to know whether the *only* thing wrong
#: was a lean claim -- which is repairable by deleting a sentence -- without a
#: parallel taxonomy that could drift out of step with the messages.
_LEAN_FAILURE_PREFIX = "calls "


def only_lean_failures(report: ValidationReport) -> bool:
    """True when every hard failure is a misstated-lean claim."""
    return bool(report.errors) and all(e.startswith(_LEAN_FAILURE_PREFIX) for e in report.errors)
