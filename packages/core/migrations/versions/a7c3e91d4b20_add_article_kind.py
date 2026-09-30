"""add article kind

Revision ID: a7c3e91d4b20
Revises: fe3a2436fcfb
Create Date: 2026-09-30 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c3e91d4b20"
down_revision: str | None = "fe3a2436fcfb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = ("report", "perspective", "discard")


def upgrade() -> None:
    # Nullable with no default: an article nobody has read yet has no kind,
    # and a default would be indistinguishable from a classification
    # (docs/decisions/0023).
    article_kind = postgresql.ENUM(*KINDS, name="article_kind")
    article_kind.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "article",
        sa.Column(
            "kind",
            postgresql.ENUM(*KINDS, name="article_kind", create_type=False),
            nullable=True,
        ),
    )
    op.add_column("article", sa.Column("kind_reason", sa.String(length=400), nullable=True))


def downgrade() -> None:
    op.drop_column("article", "kind_reason")
    op.drop_column("article", "kind")
    postgresql.ENUM(name="article_kind").drop(op.get_bind(), checkfirst=True)
