"""add outlet cadence

Revision ID: 25872b39052f
Revises: ad2041a68a20
Create Date: 2026-08-18 20:40:48.146958
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "25872b39052f"
down_revision: str | None = "ad2041a68a20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Autogenerate does not emit CREATE TYPE for a new native enum, and a NOT NULL
# column needs a default for the rows that already exist. Both added by hand.
cadence = sa.Enum("daily", "weekly", name="cadence")


def upgrade() -> None:
    cadence.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "outlet",
        sa.Column("cadence", cadence, nullable=False, server_default="daily"),
    )
    # The default existed only to backfill; the application always supplies it.
    op.alter_column("outlet", "cadence", server_default=None)


def downgrade() -> None:
    op.drop_column("outlet", "cadence")
    cadence.drop(op.get_bind(), checkfirst=True)
