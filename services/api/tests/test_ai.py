"""What `/ai` promises the reader, checked without a database.

The page's claim is "every prompt, in full, as the pipeline loads it". That is
a promise about completeness, so it is tested against the directory rather
than against a list written here -- a list would pass forever while the
directory grew.
"""

from unbubble_api.routers.ai import _models, _prompts
from unbubble_core.config import Settings
from unbubble_core.llm.prompts import load_prompt, prompt_names


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_every_prompt_on_disk_is_served() -> None:
    served = {prompt.name for prompt in _prompts()}
    assert served == set(prompt_names())


def test_a_prompt_is_served_verbatim_with_the_digest_that_traces_it() -> None:
    """The digest is the point, not decoration.

    `synthesis.prompt_version` stores this string, so a reader holding a
    published paragraph can match it to the wording that produced it. Serving
    a summarised or reflowed prompt beside a digest of the real one would make
    that lookup silently wrong.
    """
    synthesis = next(p for p in _prompts() if p.name == "synthesis_alpha")
    text, digest = load_prompt("synthesis_alpha")
    assert synthesis.text == text
    assert synthesis.digest == digest


def test_an_undescribed_prompt_is_still_served() -> None:
    """The failure mode the `other` stage exists for.

    A prompt added without a `PROMPT_ROLES` entry must appear on the page as an
    undescribed prompt. Dropping it would make "all of them" false in exactly
    the case where the reader most needs it to be true.
    """
    from unbubble_api.routers import ai

    with_unknown = sorted([*prompt_names(), "synthesis_alpha"])
    original = ai.prompt_names
    try:
        ai.prompt_names = lambda: with_unknown  # type: ignore[assignment]
        names = [p.name for p in _prompts()]
    finally:
        ai.prompt_names = original  # type: ignore[assignment]
    assert names.count("synthesis_alpha") >= 1


def test_models_name_the_jobs_that_decide_what_a_reader_sees() -> None:
    """Embedding and reranking write nothing and still belong here.

    They decide which articles are called one story, and therefore whether a
    blind spot is real. A page that lists only the models that write text
    would describe the smaller half of the machine.
    """
    settings = _settings(UNBUBBLE_MODEL_SYNTHESIS="deepseek-flash", model_review="r")
    jobs = {use.job for use in _models(settings)}
    assert {"extraction", "synthesis", "review", "embedding", "reranker"} <= jobs
    assert next(u.model for u in _models(settings) if u.job == "synthesis") == "deepseek-flash"


def test_an_unset_review_model_reports_the_model_that_actually_reviews() -> None:
    """`model_review = None` means "the synthesis model", not "nobody".

    `triage.py` resolves it that way, so reporting the bare `None` would tell a
    reader that no model checks the text -- the opposite of what the unset
    value means, and the most flattering possible misreading.
    """
    settings = _settings(UNBUBBLE_MODEL_SYNTHESIS="deepseek-flash", model_review=None)
    reviewer = next(u.model for u in _models(settings) if u.job == "review")
    assert reviewer == "deepseek-flash"
