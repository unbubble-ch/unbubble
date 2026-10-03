"""add story follow-up

Revision ID: 3c7a9e1f5b20
Revises: d6db24be15e5
Create Date: 2026-10-03 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3c7a9e1f5b20"
down_revision: str | None = "d6db24be15e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A story founded on what check B called the next step of an earlier
    # story (docs/decisions/0028). Rows are written by the gate as a story is
    # founded, and for stories founded earlier by `ops link-follow-ups`, which
    # reads the same stored verdicts; this migration only makes the table.
    op.create_table(
        "story_follow_up",
        sa.Column("later_story_id", sa.UUID(), nullable=False),
        sa.Column("earlier_story_id", sa.UUID(), nullable=False),
        sa.Column("founders_on_earlier", sa.Integer(), nullable=False),
        sa.Column("founders", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "earlier_story_id <> later_story_id",
            name=op.f("ck_story_follow_up_follow_up_not_itself"),
        ),
        sa.ForeignKeyConstraint(
            ["earlier_story_id"],
            ["story.id"],
            name=op.f("fk_story_follow_up_earlier_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["later_story_id"],
            ["story.id"],
            name=op.f("fk_story_follow_up_later_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("later_story_id", name=op.f("pk_story_follow_up")),
    )
    # The story page asks for the stories that follow a story.
    op.create_index(
        "ix_story_follow_up_earlier", "story_follow_up", ["earlier_story_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_story_follow_up_earlier", table_name="story_follow_up")
    op.drop_table("story_follow_up")
