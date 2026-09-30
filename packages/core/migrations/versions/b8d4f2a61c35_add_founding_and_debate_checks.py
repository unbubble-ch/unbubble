"""add founding and debate checks

Revision ID: b8d4f2a61c35
Revises: a7c3e91d4b20
Create Date: 2026-09-30 21:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d4f2a61c35"
down_revision: str | None = "a7c3e91d4b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The model's verdicts behind placing articles by kind (docs/decisions/0023):
    # whether a perspective found beside a would-be story's reports is about
    # their occurrence, and which pieces of a debate group argue one question.
    # Keyed so that one question is asked once however often the hourly run
    # re-forms the same group.
    op.create_table(
        "founding_check",
        sa.Column("founders_key", sa.String(length=64), nullable=False),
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
            name=op.f("fk_founding_check_article_id_article"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("founders_key", "article_id", name=op.f("pk_founding_check")),
    )
    op.create_table(
        "debate_check",
        sa.Column("member_key", sa.String(length=64), nullable=False),
        sa.Column("member_ids", postgresql.ARRAY(sa.UUID()), nullable=False),
        sa.Column("questions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unrelated", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("member_key", name=op.f("pk_debate_check")),
    )


def downgrade() -> None:
    op.drop_table("debate_check")
    op.drop_table("founding_check")
