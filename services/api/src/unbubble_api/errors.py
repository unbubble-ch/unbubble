"""The error half of the contract.

A typed client is only as good as the failures it knows about. Every `/{slug}`
route could always answer 404, but none of them declared it, so the generated
TypeScript had no not-found member in its error union and the frontend had to
recognise a missing story by inspecting a status code the schema never
mentioned. Declaring it makes "this slug does not exist" part of the contract
rather than a convention.

The detail strings were also four different shapes -- "Story not found",
"Outlet not found", "no publisher 'x'", "Not found" -- which is the kind of
thing nobody notices until a client tries to match on one.
"""

from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

__all__ = ["NOT_FOUND", "ErrorDetail", "not_found"]


class ErrorDetail(BaseModel):
    """FastAPI's own error shape, declared so the client can see it.

    Deliberately not a `DisplaySchema`: that base exists to mark what may be
    served *from the stores*, and inheriting it here would put an error message
    under a guarantee that has nothing to say about it.
    """

    detail: str = Field(description="What was not found, in one sentence.")


#: Attach to any route addressed by slug: `responses=NOT_FOUND`.
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorDetail,
        "description": "No such resource, or it is not published.",
    }
}


def not_found(what: str) -> HTTPException:
    """A 404 that names the thing, in one voice across every router.

    `what` is the resource in the reader's terms ("story", "outlet"), not the
    table it lives in: a 404 is addressed to whoever typed the URL.
    """
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No such {what}.")
