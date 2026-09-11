"""Building blocks shared by the display-safe schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from unbubble_core.enums import Language


class DisplaySchema(BaseModel):
    """Base for everything the API is allowed to serve.

    ``from_attributes`` lets these be built straight from ORM objects; the
    fields listed are the only ones that ever leave the process.

    ``extra="forbid"`` because the failure it prevents had already happened
    twice. Pydantic's default is to discard a keyword the model does not
    declare, so `_source` passed the lean thresholds into `StorySource` for
    months and they were dropped on the floor -- the frontend read them off
    `OutletRead` instead and nobody noticed the other half was dead. A schema
    that silently ignores what it is handed cannot be the place the two-store
    boundary is enforced, because "the field is not declared" has to be an
    error rather than a quiet no-op.
    """

    model_config = ConfigDict(from_attributes=True, frozen=True, extra="forbid")


class I18nString(DisplaySchema):
    """A trilingual label from reference data."""

    de: str
    fr: str
    it: str

    def get(self, language: Language) -> str:
        return getattr(self, language.value)  # type: ignore[no-any-return]


class Citation(DisplaySchema):
    """Provenance for a rating. Rendered in the tooltip next to every badge."""

    study: str = Field(description="e.g. 'fög, Politische Positionierung von Medien'")
    measured_title: str = Field(description="The exact title measured, e.g. 'nzz.ch'")
    year: int
    url: str | None = None
    note: str | None = None


class Page[T](DisplaySchema):
    items: list[T]
    total: int
    limit: int
    offset: int
