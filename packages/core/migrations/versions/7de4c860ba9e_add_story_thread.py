"""add story thread

Revision ID: 7de4c860ba9e
Revises: 453a7b7e0a80
Create Date: 2026-10-05 14:46:03.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7de4c860ba9e"
down_revision: str | None = "453a7b7e0a80"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The subject several stories share, shown as one front-page block
    # (docs/decisions/0032). Rows are written by the `thread_stories` asset
    # from stored follow-up links and check B verdicts; this migration only
    # makes the tables.
    op.create_table(
        "story_thread",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("label", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("labelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("merged_into_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["merged_into_id"],
            ["story_thread.id"],
            name=op.f("fk_story_thread_merged_into_id_story_thread"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_story_thread")),
    )
    op.create_table(
        "story_thread_member",
        sa.Column("story_id", sa.UUID(), nullable=False),
        sa.Column("thread_id", sa.UUID(), nullable=False),
        sa.Column("via", sa.String(length=20), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["story_id"],
            ["story.id"],
            name=op.f("fk_story_thread_member_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["story_thread.id"],
            name=op.f("fk_story_thread_member_thread_id_story_thread"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("story_id", name=op.f("pk_story_thread_member")),
    )
    # The front page and the topic page ask for a thread's stories.
    op.create_index(
        "ix_story_thread_member_thread", "story_thread_member", ["thread_id"], unique=False
    )
    # Whether a proposed link makes two stories one subject, asked once per pair.
    op.create_table(
        "subject_check",
        sa.Column("earlier_story_id", sa.UUID(), nullable=False),
        sa.Column("later_story_id", sa.UUID(), nullable=False),
        sa.Column("same_subject", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["earlier_story_id"],
            ["story.id"],
            name=op.f("fk_subject_check_earlier_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["later_story_id"],
            ["story.id"],
            name=op.f("fk_subject_check_later_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "earlier_story_id", "later_story_id", name=op.f("pk_subject_check")
        ),
    )


def downgrade() -> None:
    op.drop_table("subject_check")
    op.drop_index("ix_story_thread_member_thread", table_name="story_thread_member")
    op.drop_table("story_thread_member")
    op.drop_table("story_thread")
