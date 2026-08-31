"""The legal architecture, enforced by a test rather than by good intentions.

CLAUDE.md 2.2 makes "we process but do not republish" a structural property.
A structural property that only lives in a document decays the first time
someone adds a convenient field. These tests fail loudly instead.
"""

import ast
from pathlib import Path

import pytest

from unbubble_core.schemas import (
    ArticleTeaser,
    MethodologyReport,
    OutletDetail,
    OutletRead,
    StoryDetail,
    StorySummary,
    SynthesisRead,
)

API_SRC = Path(__file__).resolve().parents[1] / "src"

FORBIDDEN_NAMES = {"ArticleContent", "fulltext", "extracted_entities"}


def _python_files() -> list[Path]:
    return sorted(API_SRC.rglob("*.py"))


def test_api_package_never_names_the_analysis_store() -> None:
    """No module under the API may even mention the analysis store."""
    offenders: list[str] = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
                offenders.append(f"{path}:{node.lineno} references {node.id}")
            elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_NAMES:
                offenders.append(f"{path}:{node.lineno} references .{node.attr}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    if alias.name in FORBIDDEN_NAMES:
                        offenders.append(f"{path}:{node.lineno} imports {alias.name}")
    assert not offenders, "API reaches into the analysis store:\n" + "\n".join(offenders)


@pytest.mark.parametrize(
    "schema",
    [
        ArticleTeaser,
        OutletRead,
        OutletDetail,
        StorySummary,
        StoryDetail,
        SynthesisRead,
        MethodologyReport,
    ],
)
def test_display_schemas_have_no_fulltext_field(schema: type) -> None:
    fields = set(schema.model_fields)
    assert not (fields & FORBIDDEN_NAMES)


def test_teaser_is_length_capped() -> None:
    """A teaser is a pointer to an article, never a substitute for one."""
    metadata = ArticleTeaser.model_fields["teaser"].metadata
    limits = [getattr(m, "max_length", None) for m in metadata]
    assert any(limit is not None and limit <= 400 for limit in limits), (
        "ArticleTeaser.teaser must carry an explicit max_length"
    )


def test_openapi_spec_exposes_no_fulltext() -> None:
    from unbubble_api.main import create_app

    spec = create_app().openapi()
    rendered = str(spec)
    for name in FORBIDDEN_NAMES:
        assert name not in rendered, f"{name!r} leaked into the public OpenAPI spec"
