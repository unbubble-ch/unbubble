"""add story merge status and target

Revision ID: b7e2c4d9a1f3
Revises: 47742db84567
Create Date: 2026-09-14 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e2c4d9a1f3"
down_revision: str | None = "47742db84567"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A merged story keeps its row, its slug and its releases; the status takes
    # it out of every public listing and the column says where its URL leads.
    # ADD VALUE cannot run inside the transaction that first uses the value, so
    # it is committed on its own before the column is added.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE story_status ADD VALUE IF NOT EXISTS 'merged'")
    op.add_column("story", sa.Column("merged_into_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_story_merged_into_id_story"),
        "story",
        "story",
        ["merged_into_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    # Postgres cannot drop a value from an enum; the column goes, the value
    # stays unused.
    op.drop_constraint(op.f("fk_story_merged_into_id_story"), "story", type_="foreignkey")
    op.drop_column("story", "merged_into_id")
