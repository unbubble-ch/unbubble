"""add reader stats

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-09-29 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5f6a7b8c9d0"
down_revision: str | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Aggregate counts copied daily from Umami for the public statistics page
    # (decision 0020). The site's own row has no outlet, and NULLS NOT DISTINCT
    # is what keeps it to one row per period rather than one per run.
    op.create_table(
        "reader_stats",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("period_kind", sa.String(length=16), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("outlet_id", sa.UUID(), nullable=True),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["outlet_id"],
            ["outlet.id"],
            name=op.f("fk_reader_stats_outlet_id_outlet"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reader_stats")),
        sa.UniqueConstraint(
            "period_kind",
            "period_start",
            "outlet_id",
            name="uq_reader_stats_period_outlet",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(op.f("ix_reader_stats_outlet_id"), "reader_stats", ["outlet_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_reader_stats_outlet_id"), table_name="reader_stats")
    op.drop_table("reader_stats")
