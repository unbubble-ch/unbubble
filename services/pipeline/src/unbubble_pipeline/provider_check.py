"""Small live contract check for all three production inference providers."""

from typing import Literal

from pydantic import BaseModel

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

    scores = Reranker(settings).score(
        "Der Bundesrat beschliesst eine neue Regel.",
        ["Die Landesregierung führt eine neue Vorschrift ein.", "Resultate der Fussballliga."],
    )
    print(f"reranker: {len(scores)} scores")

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
