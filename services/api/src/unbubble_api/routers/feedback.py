"""The one write path, kept apart from the read API.

Everything else this service exposes is a read, and the API's own description
says it cannot serve article text because there is no code path to it. A POST
that inserts a row sitting in the middle of the story feed undercuts that
claim by making the reader check: the read routes are read routes because of
where they live, not because each one happens not to write.

So the write lives here, under its own tag, and stays small enough to audit in
one screen. It can record a tester's note against a published synthesis. It
cannot publish, unpublish, retract or edit anything.
"""

import json
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from unbubble_api.deps import AppSettings, DbSession
from unbubble_api.errors import NOT_FOUND, not_found
from unbubble_core.enums import Language, StoryStatus, SynthesisStatus
from unbubble_core.models import Story, Synthesis, SynthesisReview

router = APIRouter(prefix="/feedback", tags=["feedback"])


class StoryFeedback(BaseModel):
    """A tester's note, pinned to the version they actually read.

    The version matters: syntheses are append-only and a story can be
    re-synthesised between someone reading it and writing about it, so a note
    that did not name a version would be filed against text nobody complained
    about.
    """

    language: Language
    version: int = Field(ge=1, description="The synthesis version the reader saw.")
    note: str = Field(min_length=3, max_length=2000)


@router.post(
    "/stories/{slug}",
    status_code=status.HTTP_201_CREATED,
    summary="Report a problem with a published synthesis",
    responses=NOT_FOUND,
)
def submit_story_feedback(
    slug: str,
    body: StoryFeedback,
    db: DbSession,
    settings: AppSettings,
    x_alpha_feedback: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Record a private tester's note against one published synthesis.

    Three things stand between this and the open internet, and none of them is
    CORS alone. Caddy authenticates the whole origin during the private alpha.
    The custom header defeats a cross-site form submission riding on a
    browser's ambient Basic credentials, which a plain `<form>` post cannot
    set. And the route is only mounted at all while the release policy says
    private alpha.

    CORS stays GET-only on purpose rather than being widened to admit this
    route: the page that posts here is served from the same origin, so it needs
    no cross-origin permission, and granting one would only help a caller that
    is not the page.
    """
    if settings.release_policy != "private_alpha":
        raise not_found("endpoint")
    if x_alpha_feedback != "1":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Feedback header required."
        )
    if not body.note.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please describe the issue.",
        )

    synthesis = db.scalar(
        select(Synthesis)
        .join(Story)
        .where(
            Story.slug == slug,
            Story.status == StoryStatus.PUBLISHED,
            Synthesis.language == body.language,
            Synthesis.version == body.version,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.release_id == Story.published_release_id,
        )
    )
    if synthesis is None:
        raise not_found("published version")

    db.add(
        SynthesisReview(
            synthesis_id=synthesis.id,
            reviewer="alpha:feedback",
            verdict="raise",
            notes=json.dumps(
                {
                    "note": body.note.strip(),
                    "language": body.language.value,
                    "version": body.version,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()
    return {"status": "recorded"}
