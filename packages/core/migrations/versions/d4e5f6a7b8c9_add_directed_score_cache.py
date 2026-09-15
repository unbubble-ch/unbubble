"""add directed score cache

Revision ID: d4e5f6a7b8c9
Revises: c9d1e2f3a4b5
Create Date: 2026-09-15 16:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "c9d1e2f3a4b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The commentary linker's cache. `pair_score` cannot hold these rows: its
    # key is the unordered pair and its value the lower of both directions,
    # while the linker deliberately reads one direction (see DirectedScore).
    op.create_table(
        "directed_score",
        sa.Column("query_article_id", sa.UUID(), nullable=False),
        sa.Column("doc_article_id", sa.UUID(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["query_article_id"],
            ["article.id"],
            name=op.f("fk_directed_score_query_article_id_article"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["doc_article_id"],
            ["article.id"],
            name=op.f("fk_directed_score_doc_article_id_article"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "query_article_id", "doc_article_id", "model", name=op.f("pk_directed_score")
        ),
    )


def downgrade() -> None:
    op.drop_table("directed_score")
