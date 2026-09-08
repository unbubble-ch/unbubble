"""add atomic story releases

Revision ID: 7a1c2d3e4f50
Revises: 6e4a1b9d2c70
Create Date: 2026-09-08 17:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7a1c2d3e4f50"
down_revision: str | None = "6e4a1b9d2c70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "story_release",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("story_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_revision", sa.Integer(), nullable=False),
        sa.Column("language_coverage", postgresql.ARRAY(sa.String(length=2)), nullable=False),
        sa.Column("topic_tags", postgresql.ARRAY(sa.String(length=60)), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["story_id"],
            ["story.id"],
            name=op.f("fk_story_release_story_id_story"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_story_release")),
        sa.UniqueConstraint("story_id", "version", name="story_release_version_unique"),
    )
    op.create_index(
        "ix_story_release_story_created",
        "story_release",
        ["story_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "story_release_source",
        sa.Column("release_id", sa.UUID(), nullable=False),
        sa.Column("article_id", sa.UUID(), nullable=False),
        sa.Column("is_commentary", sa.Boolean(), nullable=False),
        sa.Column("topic_similarity", sa.Float(), nullable=True),
        sa.Column("event_score", sa.Float(), nullable=True),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "(is_commentary AND topic_similarity IS NOT NULL AND event_score IS NOT NULL) "
            "OR (NOT is_commentary AND topic_similarity IS NULL AND event_score IS NULL)",
            name=op.f("ck_story_release_source_release_source_kind_fields"),
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["article.id"],
            name=op.f("fk_story_release_source_article_id_article"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["release_id"],
            ["story_release.id"],
            name=op.f("fk_story_release_source_release_id_story_release"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("release_id", "article_id", name=op.f("pk_story_release_source")),
    )
    op.add_column("synthesis", sa.Column("release_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_synthesis_release_id_story_release"),
        "synthesis",
        "story_release",
        ["release_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "synthesis_release_language_unique", "synthesis", ["release_id", "language"]
    )
    op.add_column("story", sa.Column("published_release_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_story_published_release_id_story_release",
        "story",
        "story_release",
        ["published_release_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Preserve every story the old public predicate currently serves. Stories
    # already held back by the source-revision gate stay unreleased until their
    # next complete synthesis; this migration never blesses stale content.
    op.execute(
        sa.text(
            """
            INSERT INTO story_release (
                id, story_id, version, source_revision,
                language_coverage, topic_tags, created_at
            )
            SELECT
                gen_random_uuid(), st.id, 1, st.source_revision,
                st.language_coverage, st.topic_tags, now()
            FROM story AS st
            WHERE st.status = 'published'
              AND (
                  SELECT count(DISTINCT sy.language)
                  FROM synthesis AS sy
                  WHERE sy.story_id = st.id
                    AND sy.status = 'published'
                    AND sy.source_revision = st.source_revision
                    AND coalesce(sy.sections ->> 'insight', '') <> ''
              ) >= 3
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO story_release_source (
                release_id, article_id, is_commentary,
                topic_similarity, event_score, added_at
            )
            SELECT sr.id, membership.article_id, false, NULL, NULL, membership.added_at
            FROM story_release AS sr
            JOIN story_article AS membership ON membership.story_id = sr.story_id
            UNION ALL
            SELECT
                sr.id, commentary.article_id, true,
                commentary.topic_similarity, commentary.event_score, commentary.added_at
            FROM story_release AS sr
            JOIN story_commentary AS commentary ON commentary.story_id = sr.story_id
            JOIN article AS article ON article.id = commentary.article_id
            WHERE article.is_opinion IS TRUE
              AND NOT EXISTS (
                  SELECT 1
                  FROM story_article AS membership
                  WHERE membership.story_id = sr.story_id
                    AND membership.article_id = commentary.article_id
              )
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE synthesis AS sy
            SET release_id = sr.id
            FROM story_release AS sr
            WHERE sy.story_id = sr.story_id
              AND sy.status = 'published'
              AND sy.source_revision = sr.source_revision
              AND coalesce(sy.sections ->> 'insight', '') <> ''
              AND sy.version = (
                  SELECT max(newest.version)
                  FROM synthesis AS newest
                  WHERE newest.story_id = sy.story_id
                    AND newest.language = sy.language
                    AND newest.status = 'published'
                    AND newest.source_revision = sr.source_revision
                    AND coalesce(newest.sections ->> 'insight', '') <> ''
              )
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE story AS st
            SET published_release_id = sr.id
            FROM story_release AS sr
            WHERE sr.story_id = st.id
            """
        )
    )


def downgrade() -> None:
    op.drop_constraint("fk_story_published_release_id_story_release", "story", type_="foreignkey")
    op.drop_column("story", "published_release_id")
    op.drop_constraint("synthesis_release_language_unique", "synthesis", type_="unique")
    op.drop_constraint(
        op.f("fk_synthesis_release_id_story_release"), "synthesis", type_="foreignkey"
    )
    op.drop_column("synthesis", "release_id")
    op.drop_table("story_release_source")
    op.drop_index("ix_story_release_story_created", table_name="story_release")
    op.drop_table("story_release")
