"""One focused call to translate a single headline.

Stage 1 asks for the headline in all three languages as one field among ten,
and the model reliably fails part of it: in live runs it translated the Italian
slot correctly and returned the untouched French original in the German slot,
in the same response, and kept doing so after the instruction was sharpened
twice and a self-check added. Ten instructions in one call is simply more than
it holds.

So the slots Stage 1 could not fill are filled here instead, one call per
missing language, with nothing else in the prompt to compete for attention.
Only called for the gaps, so an article whose headlines came back correct
costs nothing extra.
"""

from pydantic import BaseModel, ConfigDict

from unbubble_core.enums import Language
from unbubble_core.llm.client import LlmClient
from unbubble_core.llm.langid import detect
from unbubble_core.llm.prompts import load_prompt, render

PROMPT = "translate_headline_v1"
SYSTEM = (
    "Du uebersetzt Schlagzeilen zwischen Deutsch, Franzoesisch und Italienisch. "
    "Du antwortest ausschliesslich mit JSON nach dem vorgegebenen Schema."
)
LANGUAGE_NAMES = {Language.DE: "Deutsch", Language.FR: "français", Language.IT: "italiano"}


class TranslatedHeadline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str


def translate_headline(
    client: LlmClient,
    *,
    model: str,
    title: str,
    source: Language,
    target: Language,
) -> str | None:
    """The headline in ``target``, or None if the attempt is not usable.

    Returns None rather than raising: a missing translation degrades to showing
    the original, which is what the page did before this existed. A failed
    translation must never be able to take a story page down with it.
    """
    template, _version = load_prompt(PROMPT)
    user = render(
        template,
        target_language_name=LANGUAGE_NAMES[target],
        source_language=source.value,
        title=title,
    )
    try:
        result, _usage = client.structured(
            model=model,
            system=SYSTEM,
            user=user,
            schema=TranslatedHeadline,
            temperature=0.1,
        )
    except Exception:
        return None

    candidate = result.headline.strip()
    if not candidate or candidate == title.strip():
        return None
    detected = detect(candidate)
    return None if detected is not None and detected != target else candidate
