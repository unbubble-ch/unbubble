"""The legal architecture, enforced by a test rather than by good intentions.

docs/legal.md 2.2 makes "we process but do not republish" a structural property.
A structural property that only lives in a document decays the first time
someone adds a convenient field. These tests fail loudly instead.
"""

import ast
from pathlib import Path

import pytest

from unbubble_core.schemas import ArticleTeaser
from unbubble_core.schemas.common import DisplaySchema

API_SRC = Path(__file__).resolve().parents[1] / "src"

#: Names that must not appear in the API package or in anything it serves.
#:
#: ``content`` and ``extraction`` are here for the reason the first three were
#: not enough: ``Article.content`` is the relationship *to* the analysis store
#: and ``Article.extraction`` is the Stage 1 output holding verbatim quotes, so
#: either one reaches material this API may not publish while never spelling
#: "fulltext" anywhere. A guard that lists only the obvious names is a guard
#: against typos, not against the mistake it exists to prevent.
FORBIDDEN_NAMES = {
    "ArticleContent",
    "fulltext",
    "extracted_entities",
    "content",
    "extraction",
}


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


def _display_schemas() -> list[type[DisplaySchema]]:
    """Every served shape, found rather than listed.

    The previous version named seven schemas by hand, which is a list that
    stops being complete the moment somebody adds the eighth -- and the eighth
    is exactly the one nobody reviewed.
    """
    # Both packages, explicitly: a subclass is only registered once its module
    # is imported, and relying on some other test having imported it first
    # makes the guard depend on collection order.
    import unbubble_api.schemas  # noqa: F401
    import unbubble_core.schemas  # noqa: F401

    seen: dict[str, type[DisplaySchema]] = {}
    queue = list(DisplaySchema.__subclasses__())
    while queue:
        schema = queue.pop()
        # `Page[StorySummary]` and friends are classes Pydantic builds the first
        # time a generic is parametrised, so which ones exist depends on what
        # has been imported. Their fields come from the origin, which is walked
        # anyway, and counting them made this suite's size depend on collection
        # order.
        if schema.__pydantic_generic_metadata__["origin"] is not None:
            continue
        if schema.__name__ in seen:
            continue
        seen[schema.__name__] = schema
        queue.extend(schema.__subclasses__())
    return sorted(seen.values(), key=lambda s: s.__name__)


def test_every_display_schema_is_discovered() -> None:
    """The walk above is load-bearing, so a broken walk must not pass quietly."""
    names = {schema.__name__ for schema in _display_schemas()}
    assert {"ArticleTeaser", "StoryDetail", "OutletRead", "MethodologyReport"} <= names
    assert len(names) > 30, f"only {len(names)} display schemas found; the walk is broken"


@pytest.mark.parametrize("schema", _display_schemas(), ids=lambda s: s.__name__)
def test_display_schemas_have_no_analysis_store_field(schema: type[DisplaySchema]) -> None:
    assert not (set(schema.model_fields) & FORBIDDEN_NAMES)


@pytest.mark.parametrize("schema", _display_schemas(), ids=lambda s: s.__name__)
def test_display_schemas_reject_undeclared_fields(schema: type[DisplaySchema]) -> None:
    """A served shape must refuse what it does not declare, not discard it.

    Without this, handing a schema an analysis-store value is a silent no-op
    rather than an error, and the only signal that a mapper is wrong is that a
    field quietly never arrives (which is how the lean thresholds were dead in
    `StorySource` for months).
    """
    assert schema.model_config.get("extra") == "forbid"


def test_teaser_is_length_capped() -> None:
    """A teaser is a pointer to an article, never a substitute for one."""
    metadata = ArticleTeaser.model_fields["teaser"].metadata
    limits = [getattr(m, "max_length", None) for m in metadata]
    assert any(limit is not None and limit <= 400 for limit in limits), (
        "ArticleTeaser.teaser must carry an explicit max_length"
    )


def test_openapi_spec_exposes_no_analysis_store_field() -> None:
    """Checked against field and schema *names*, not as a substring of the spec.

    The substring version flagged `model_extraction` -- the methodology page
    naming which model runs Stage 1, which is a published fact about the
    pipeline and not a leak. A guard that cries wolf on the honest thing gets
    weakened by whoever hits it next, so it reads the structure instead.
    """
    from unbubble_api.main import create_app

    spec = create_app().openapi()
    offenders: list[str] = []
    for schema_name, schema in spec.get("components", {}).get("schemas", {}).items():
        if schema_name in FORBIDDEN_NAMES:
            offenders.append(f"schema {schema_name}")
        for field in schema.get("properties", {}):
            if field in FORBIDDEN_NAMES:
                offenders.append(f"{schema_name}.{field}")
    assert not offenders, "the analysis store reached the public spec: " + ", ".join(offenders)
