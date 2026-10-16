"""Small live contract check for every inference provider production is configured for.

Run by the release before the stack is quiesced, so a dead key, a renamed model
or an unreadable question file fails the deploy rather than the first pipeline
run after it.
"""

from typing import Literal

from pydantic import BaseModel

from unbubble_core import jev
from unbubble_core.config import get_settings
from unbubble_core.llm.client import LlmClient
from unbubble_core.rerank import Reranker


class Canary(BaseModel):
    ok: Literal[True]


def main() -> int:
    settings = get_settings()
    client = LlmClient(settings)

    vectors = client.embed(["Schweizer Nachrichten", "Actualités suisses"])
    print(f"embedding: {len(vectors)} vectors x {len(vectors[0])} dimensions")

    reranker = Reranker(settings)
    scores = {
        r.index: r.score
        for r in reranker.score(
            "Der Bundesrat beschliesst eine neue Regel zum Mieterschutz.",
            [
                "Le Conseil fédéral adopte une nouvelle règle sur la protection des locataires.",
                "Resultate der Fussballliga vom Wochenende.",
            ],
        )
    }
    print(f"pair scoring ({reranker.model}): same {scores[0]:.3f}, unrelated {scores[1]:.3f}")
    # Not a threshold check: only that the scorer still ranks the obvious pair
    # above the obviously unrelated one. A model swapped behind an alias, or a
    # question file whose options no longer match the code, fails this first.
    if not scores[0] > scores[1]:
        raise SystemExit("pair scoring ranks an unrelated pair above a same-occurrence pair")

    if settings.decisions_backend == "jev":
        answer = jev.JevClient(settings).ask(
            {"headline": "Kommentar: Der Bundesrat macht es sich zu einfach"},
            {"opinion": jev.question("opinion")},
        )
        print(f"decisions ({answer.result.model}): opinion {answer.noul('opinion'):.2f}")

    _answer, result = client.structured(
        model=f"openai/{settings.model_extraction}",
        system="Return JSON matching the supplied schema.",
        user='Return {"ok": true}.',
        schema=Canary,
        temperature=0.0,
        max_retries=0,
        max_tokens=64,
    )
    print(
        f"llm: {result.model}, {result.prompt_tokens} input tokens, "
        f"{result.completion_tokens} output tokens"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
