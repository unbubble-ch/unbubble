"""TypeSafe's Jev decision models, reached through OpenRouter.

Jev answers typed questions about a state -- yes/no as a probability, one of
named options, a level on a scale -- and writes no text. That is the shape of
most of what the clustering decides: is this pair one occurrence, how does
this candidate relate to that story, is this article a report. Every question
in a request is judged on its own against the same state, so one request can
carry a story's anchors once and ask about each candidate separately.

The answers are probabilities, not verdicts; the thresholds that turn them into
decisions live in `config` beside the reranker's, and were tuned on Jev's own
scale. A probability of 0.5 is not a neutral cut: on Swiss same-occurrence
pairs the best F1 sat between 0.08 and 0.22 when measured on 2026-10-15.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from functools import cache
from typing import Any

import httpx
import structlog
import yaml

from unbubble_core.config import Settings, get_settings
from unbubble_core.llm import pricing
from unbubble_core.llm.client import CallResult, is_openrouter
from unbubble_core.llm.prompts import load_prompt

log = structlog.get_logger(__name__)

#: Statuses a later attempt can fix: the account's rate limit, an upstream
#: gateway, an overloaded provider.
_TRANSIENT = {408, 429, 500, 502, 503, 504, 524, 529}


class JevError(RuntimeError):
    """Jev did not answer. Callers treat this as a failed check, never as a yes."""


@dataclass(frozen=True, slots=True)
class JevAnswer:
    answers: dict[str, dict[str, Any]]
    result: CallResult

    def noul(self, name: str) -> float:
        return float(self.answers[name]["noul"])

    def probability(self, name: str, option: str) -> float:
        """The probability a choice question gave one of its options."""
        return float(self.answers[name]["probabilities"][option])

    def choice(self, name: str) -> tuple[str, float]:
        """The chosen option and the model's confidence in it."""
        answer = self.answers[name]
        return str(answer["choice"]), float(answer.get("confidence") or 0.0)


def noul(instructions: str, *, true: str, false: str) -> dict[str, Any]:
    return {
        "type": "noul",
        "instructions": instructions,
        "criteria": {"true": true, "false": false},
    }


def choice(instructions: str, criteria: dict[str, str]) -> dict[str, Any]:
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


#: Every question Jev is asked lives in `prompts/jev_questions.md`, so the
#: `/ai` page publishes it with the language model prompts and one edit changes
#: both what is asked and what is shown.
PROMPT = "jev_questions"
_YAML = re.compile(r"```yaml\n(.*?)```", re.S)

#: The one same-occurrence question, asked by the pair scorer and by check A.
#: A three-way choice rather than a yes/no, because a yes/no about "the same
#: occurrence" called a later step of the same matter the same occurrence: of 40
#: pairs it accepted, a blind judge rated 21 follow-ups. With `later_step` as an
#: option of its own, follow-ups above 0.5 fell from 22 of 34 to 13 and AUC on
#: the judged pairs rose from 0.81 to 0.91, with the labelled cluster pairs
#: unchanged at 0.98 (measured 2026-10-15). The score is the probability of
#: `SAME`.
SAME = "same_occurrence"


@cache
def questions() -> dict[str, dict[str, Any]]:
    """The questions as the prompt file states them, checked once per process.

    A question the code asks that the file lacks, or a same-occurrence question
    without the option the score is read from, fails here at the first call
    rather than as a KeyError in the middle of a run.
    """
    text, _digest = load_prompt(PROMPT)
    found = _YAML.search(text)
    if found is None:
        raise ValueError(f"prompts/{PROMPT}.md holds no yaml block")
    loaded: dict[str, dict[str, Any]] = yaml.safe_load(found.group(1))
    missing = sorted(set(QUESTIONS) - set(loaded))
    if missing:
        raise ValueError(f"prompts/{PROMPT}.md lacks the questions {missing}")
    if SAME not in loaded["same_occurrence"]["criteria"]:
        raise ValueError(f"the same_occurrence question has no {SAME!r} option")
    return loaded


#: The questions the code asks, by name.
QUESTIONS = (
    "same_occurrence",
    "about",
    "kind",
    "opinion",
    "relation",
    "same_question",
    "same_subject",
)


def question(name: str, **refs: str) -> dict[str, Any]:
    """One question, with the names it points at (`{a}`, `{candidate}`) filled in."""
    q = questions()[name]
    return {**q, "instructions": q["instructions"].format(**refs)}


def same_occurrence_version() -> str:
    """Part of every cached same-occurrence score's key, taken from the
    question's own text: a score from another wording is another measurement,
    and a hand-kept version number is one an edit can forget to bump."""
    text = json.dumps(questions()["same_occurrence"], sort_keys=True)
    return "q" + hashlib.sha256(text.encode()).hexdigest()[:8]


def same_occurrence(a: str, b: str) -> dict[str, Any]:
    return question("same_occurrence", a=a, b=b)


def _retry_delay(response: httpx.Response, attempt: int) -> float:
    """Seconds to wait before retrying a transient error.

    OVHcloud's Kong gateway enforces a per-minute cap (400 req/min on
    ``clef-flash``) and advertises the reset window via ``ratelimit-reset``
    (or ``Retry-After``). Sleeping only 1/2/4 s fails inside the same minute
    window on a cold pair-score cache; honouring the header lets the run
    cross the window boundary cleanly.
    """
    if response.status_code == 429:
        for header in ("retry-after", "ratelimit-reset"):
            raw = response.headers.get(header)
            if raw is not None:
                try:
                    wait = float(raw)
                except ValueError:
                    continue
                if wait > 0:
                    return min(wait, 65.0) + 0.5
        return float(min(60, 5 * (2**attempt)))
    return float(2**attempt)


def _decision_url(api_base: str) -> str:
    """Resolve the POST endpoint for a System One / Jev decision API.

    OpenRouter serves decisions at ``<base>/decisions`` (e.g.
    ``https://openrouter.ai/api/alpha/decisions``); OVHcloud AI Endpoints serves
    the same System One wire format directly at ``.../api/v1/systemone``.
    """
    base = api_base.rstrip("/")
    if base.endswith(("/decisions", "/systemone")):
        return base
    return f"{base}/decisions"


class JevClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        # Checked here, where Jev is called, not in `Settings`: the API reads
        # the same switches to describe the pipeline and deliberately holds no
        # inference key. A pipeline without one fails as its scorer is built,
        # and the release's provider check builds one before anything is live.
        if self.settings.jev_api_key is None:
            raise JevError("a Jev backend is selected but UNBUBBLE_JEV_API_KEY is not set")
        self._http = httpx.Client(timeout=self.settings.request_timeout_seconds * 3)

    @property
    def model(self) -> str:
        return self.settings.jev_model

    def ask(self, state: Any, questions: dict[str, dict[str, Any]]) -> JevAnswer:
        """One request; transient failures are retried, anything else raises JevError.

        A response that leaves a question unanswered is refused: an unanswered
        pair would silently read as "no edge".
        """
        key = self.settings.jev_api_key
        if key is None:
            raise JevError("no Jev API key configured")
        url = _decision_url(self.settings.jev_api_base)
        body: dict[str, Any] = {
            "model": self.model,
            "state": state,
            "questions": questions,
        }
        if is_openrouter(self.settings.jev_api_base):
            # Article text is a publisher's; it is processed, never offered
            # for training.
            body["provider"] = {"data_collection": "deny"}
        headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
        attempts = self.settings.reranker_rate_limit_retries + 1
        for attempt in range(attempts):
            started = time.monotonic()
            try:
                response = self._http.post(url, json=body, headers=headers)
            except httpx.TransportError as exc:
                if attempt == attempts - 1:
                    raise JevError(f"{url}: {exc}") from exc
                time.sleep(2**attempt)
                continue
            if response.status_code in _TRANSIENT and attempt < attempts - 1:
                delay = _retry_delay(response, attempt)
                log.warning(
                    "jev.transient_error",
                    status=response.status_code,
                    attempt=attempt + 1,
                    wait_seconds=round(delay, 1),
                )
                time.sleep(delay)
                continue
            if response.status_code != 200:
                raise JevError(f"{url}: {response.status_code} {response.text[:300]}")
            try:
                data = response.json()
                answers = data["answers"]
                usage = data.get("usage") or {}
            except (ValueError, KeyError) as exc:
                raise JevError(f"{url}: malformed response") from exc
            missing = sorted(set(questions) - set(answers))
            if missing:
                raise JevError(f"{url}: {len(missing)} questions unanswered, e.g. {missing[:3]}")
            model_name = str(data.get("model") or self.model)
            input_tokens = usage.get("input_tokens")
            output_tokens = usage.get("output_tokens")
            cost_usd = usage.get("cost")
            if cost_usd is None and input_tokens is not None:
                cost_usd = pricing.decision_cost_usd(model_name, int(input_tokens))
            return JevAnswer(
                answers=answers,
                result=CallResult(
                    model=model_name,
                    prompt_tokens=input_tokens,
                    completion_tokens=output_tokens,
                    cost_usd=cost_usd,
                    provider=data.get("provider"),
                    latency_ms=int((time.monotonic() - started) * 1000),
                    attempts=attempt + 1,
                ),
            )
        raise JevError("Jev request loop made no attempt")  # pragma: no cover


__all__ = [
    "PROMPT",
    "QUESTIONS",
    "SAME",
    "JevAnswer",
    "JevClient",
    "JevError",
    "choice",
    "noul",
    "question",
    "questions",
    "same_occurrence",
    "same_occurrence_version",
]
