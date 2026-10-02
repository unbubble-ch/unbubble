"""add methodology snapshot

Revision ID: d6db24be15e5
Revises: b8d4f2a61c35
Create Date: 2026-10-02 15:42:37.127299
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d6db24be15e5"
down_revision: str | None = "b8d4f2a61c35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The methodology page's counts, taken hourly by the pipeline and served as
    # stored: counting them per request read every validation report of the
    # last 30 days, about 2 s a call. One row per window, replaced each run.
    op.create_table(
        "methodology_snapshot",
        sa.Column("window_days", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("figures", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("window_days", name=op.f("pk_methodology_snapshot")),
    )


def downgrade() -> None:
    op.drop_table("methodology_snapshot")
