"""Prompt files are versioned artefacts and are loaded by hash."""

from unbubble_core.llm.prompts import load_prompt, render


def test_prompts_load_with_a_stable_hash() -> None:
    template, digest = load_prompt("synthesis_v1")
    assert template.strip()
    assert len(digest) == 16
    assert load_prompt("synthesis_v1")[1] == digest


def test_both_stage_prompts_exist() -> None:
    for name in ("extract_v1", "synthesis_v1"):
        assert load_prompt(name)[0].strip()


def test_synthesis_prompt_forbids_a_verdict() -> None:
    """The no-verdict rule is a product constraint, so it is tested."""
    template, _ = load_prompt("synthesis_v1")
    lowered = template.lower()
    assert "never render a verdict" in lowered
    assert "blind spots" in lowered


def test_synthesis_prompt_forbids_naming_absent_outlets() -> None:
    template, _ = load_prompt("synthesis_v1")
    assert "never name an outlet that is not in the extracts" in template.lower()


def test_render_substitutes_placeholders() -> None:
    assert render("Hello {name}", name="Zürich") == "Hello Zürich"
