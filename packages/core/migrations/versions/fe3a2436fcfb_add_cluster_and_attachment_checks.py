"""add cluster and attachment checks

Revision ID: fe3a2436fcfb
Revises: e5f6a7b8c9d0
Create Date: 2026-09-30 13:55:46.464456
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "fe3a2436fcfb"
down_revision: str | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The language model's verdicts on discovery clusters and tracking
    # candidates (docs/decisions/0022). Keyed so that one question is asked
    # once, and kept with the model's reasons as the audit record.
    op.create_table(
        "cluster_check",
        sa.Column("member_key", sa.String(length=64), nullable=False),
        sa.Column("member_ids", postgresql.ARRAY(sa.UUID()), nullable=False),
        sa.Column("events", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unrelated", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("member_key", name=op.f("pk_cluster_check")),
    )
    # Discovery asks which stored verdicts touch the articles in its pool,
    # an array-overlap query.
    op.create_index(
        "ix_cluster_check_member_ids",
        "cluster_check",
        ["member_ids"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "attachment_check",
        sa.Column("story_id", sa.UUID(), nullable=False),
        sa.Column("article_id", sa.UUID(), nullable=False),
        sa.Column("relation", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["article.id"],
            name=op.f("fk_attachment_check_article_id_article"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["story_id"],
            ["story.id"],
            name=op.f("fk_attachment_check_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("story_id", "article_id", name=op.f("pk_attachment_check")),
    )


def downgrade() -> None:
    op.drop_table("attachment_check")
    op.drop_index(
        "ix_cluster_check_member_ids", table_name="cluster_check", postgresql_using="gin"
    )
    op.drop_table("cluster_check")
