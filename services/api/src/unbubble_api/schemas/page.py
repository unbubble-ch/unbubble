"""Response shapes for the pages this API backs.

These lived inside their routers, which made "where do schemas live" a question
with two answers and no rule -- everything else was in a schemas package, these
two were not, and a contributor could only find out by grepping. A response
shape is part of the contract whether or not it is shared.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from unbubble_core.schemas import CardOutlet, DisplaySchema, StoryCard

__all__ = ["Health", "HomePage", "Section", "Subject", "SubjectEntry"]


class Section(DisplaySchema):
    """A titled list of stories, plus why these stories are in it."""

    key: str
    stories: list[StoryCard] = []
    #: Populated only for sections that depend on fög ratings, so the UI can say
    #: what the claim rests on instead of implying completeness.
    rated_newsrooms: int | None = None
    #: How many stories were placed here before the display cap. The UI shows
    #: it beside "alle anzeigen", so a capped row says so rather than looking
    #: like the whole answer.
    total: int = 0
    #: How the row is rendered. Horizontal rows scroll with arrows; the vertical
    #: one paginates. A layout hint rather than a component name, because the
    #: decision is editorial -- a blind-spot row is meant to be scanned, the
    #: newest list to be read down.
    layout: Literal["carousel", "list"] = "carousel"


class SubjectEntry(DisplaySchema):
    """One story of a subject block, with the date that places it in the chronology."""

    story: StoryCard
    #: When its occurrence was reported: the middle of the publication times of
    #: the reports in its first release (docs/decisions/0028). Not
    #: `first_published_at`, which a back-issue joining the story moves earlier.
    reported_at: datetime | None = None


class Subject(DisplaySchema):
    """A subject that keeps producing stories, rendered as one block (docs/decisions/0032)."""

    id: uuid.UUID
    #: The subject's name in the reader's language, written from that
    #: language's headlines and never rewritten.
    label: str
    #: Newest first. The page's stories of this subject, at most six.
    entries: list[SubjectEntry] = []
    #: How many of the page's stories belong to the subject, before the cap.
    total: int = 0


class HomePage(DisplaySchema):
    """The front page as a uniform list, not a fixed set of named slots.

    It used to be one field per section, each a different shape -- `Section` here,
    a bare list there, a dict of lists for the regions. That forced the frontend
    to know every section by name and hard-code its own copy of the ordering, and
    it made "add a section" a change in three files. A list the page loops over
    also means every row gets the same carousel, cap and "show all" behaviour for
    free.
    """

    #: The single most relevant story, rendered as the hero and excluded from
    #: every section below so it is never shown twice.
    lead: StoryCard | None = None
    #: Subjects that keep producing stories, rendered directly after the lead.
    #: Their stories appear here and in no section below.
    subjects: list[Subject] = []
    sections: list[Section] = []
    #: Every outlet a card on this page names (`StoryCard.outlet_slugs`), once.
    #: Served beside the cards rather than inside each: the same outlets recur
    #: on almost every card, and repeating them per card was 650 of the page's
    #: 670 KB on 2026-10-02.
    outlets: list[CardOutlet] = []
    #: How many of each balance class the page is showing. Surfaced rather than
    #: kept internal: the whole reason `select` round-robins is that publication
    #: volume must not become editorial weighting, and a number the reader can
    #: see is a stronger claim than a promise in a methodology page.
    balance: dict[str, int] = {}


class Health(BaseModel):
    status: str
    database: str
