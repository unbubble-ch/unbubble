"""add story kind

Revision ID: c9d1e2f3a4b5
Revises: b7e2c4d9a1f3
Create Date: 2026-09-15 08:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c9d1e2f3a4b5"
down_revision: str | None = "b7e2c4d9a1f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Every existing story was formed by the same-event gate, so 'event' is
    # the truthful default for all of them; a debate is only ever created as one.
    story_kind = postgresql.ENUM("event", "debate", name="story_kind")
    story_kind.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "story",
        sa.Column(
            "kind",
            postgresql.ENUM("event", "debate", name="story_kind", create_type=False),
            nullable=False,
            server_default="event",
        ),
    )


def downgrade() -> None:
    op.drop_column("story", "kind")
    postgresql.ENUM(name="story_kind").drop(op.get_bind(), checkfirst=True)
