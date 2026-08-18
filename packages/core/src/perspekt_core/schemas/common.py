"""Building blocks shared by the display-safe schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from perspekt_core.enums import Language


class DisplaySchema(BaseModel):
    """Base for everything the API is allowed to serve.

    ``from_attributes`` lets these be built straight from ORM objects; the
    fields listed are the only ones that ever leave the process.
    """

    model_config = ConfigDict(from_attributes=True, frozen=True)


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
