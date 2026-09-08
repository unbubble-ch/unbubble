"""gate syntheses on story source revision

Revision ID: 6e4a1b9d2c70
Revises: 4f950d2155a2
Create Date: 2026-09-08 15:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6e4a1b9d2c70"
down_revision: str | None = "4f950d2155a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "story",
        sa.Column("source_revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "synthesis",
        sa.Column("source_revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.create_index(
        "ix_synthesis_current_source",
        "synthesis",
        ["story_id", "source_revision", "language", "status"],
        unique=False,
    )

    # Existing syntheses all describe revision 1. Move a story to revision 2
    # when its newest German synthesis names a different outlet set from the
    # sources readers currently see. The same three-language generation writes
    # one shared snapshot, so checking one language is sufficient. This catches
    # both late-arriving coverage and the ordinary reports that the old
    # commentary linker attached before `is_opinion` was enforced.
    op.execute(
        sa.text(
            """
            UPDATE story AS st
            SET source_revision = 2
            WHERE EXISTS (
                SELECT 1
                FROM synthesis AS sy
                WHERE sy.story_id = st.id
                  AND sy.language = 'de'
                  AND sy.status = 'published'
                  AND sy.version = (
                      SELECT max(newest.version)
                      FROM synthesis AS newest
                      WHERE newest.story_id = st.id
                        AND newest.language = 'de'
                        AND newest.status = 'published'
                  )
                  AND (
                      EXISTS (
                          SELECT 1
                          FROM jsonb_object_keys(
                              coalesce(sy.input_snapshot -> 'outlets', '{}'::jsonb)
                          ) AS snapshot(slug)
                          WHERE NOT EXISTS (
                              SELECT 1
                              FROM story_article AS membership
                              JOIN article AS member_article
                                ON member_article.id = membership.article_id
                              JOIN outlet AS member_outlet
                                ON member_outlet.id = member_article.outlet_id
                              WHERE membership.story_id = st.id
                                AND member_outlet.slug = snapshot.slug
                              UNION ALL
                              SELECT 1
                              FROM story_commentary AS commentary
                              JOIN article AS comment_article
                                ON comment_article.id = commentary.article_id
                              JOIN outlet AS comment_outlet
                                ON comment_outlet.id = comment_article.outlet_id
                              WHERE commentary.story_id = st.id
                                AND comment_article.is_opinion IS TRUE
                                AND comment_outlet.slug = snapshot.slug
                          )
                      )
                      OR EXISTS (
                          SELECT 1
                          FROM (
                              SELECT member_outlet.slug
                              FROM story_article AS membership
                              JOIN article AS member_article
                                ON member_article.id = membership.article_id
                              JOIN outlet AS member_outlet
                                ON member_outlet.id = member_article.outlet_id
                              WHERE membership.story_id = st.id
                              UNION
                              SELECT comment_outlet.slug
                              FROM story_commentary AS commentary
                              JOIN article AS comment_article
                                ON comment_article.id = commentary.article_id
                              JOIN outlet AS comment_outlet
                                ON comment_outlet.id = comment_article.outlet_id
                              WHERE commentary.story_id = st.id
                                AND comment_article.is_opinion IS TRUE
                          ) AS current_source
                          WHERE NOT (
                              coalesce(sy.input_snapshot -> 'outlets', '{}'::jsonb)
                              ? current_source.slug
                          )
                      )
                  )
            )
            """
        )
    )

    # A matching historical version is still a valid frozen artefact. Promote
    # it to the new revision so readers immediately get internally consistent
    # text while the current prompt is backfilled. The target incident has this
    # exact shape: v1 used the three current reports, while v2 and v3 added two
    # links that were later confirmed to be ordinary reporting rather than
    # commentary.
    op.execute(
        sa.text(
            """
            UPDATE synthesis AS sy
            SET source_revision = st.source_revision
            FROM story AS st
            WHERE sy.story_id = st.id
              AND st.source_revision = 2
              AND NOT EXISTS (
                  SELECT 1
                  FROM jsonb_object_keys(
                      coalesce(sy.input_snapshot -> 'outlets', '{}'::jsonb)
                  ) AS snapshot(slug)
                  WHERE NOT EXISTS (
                      SELECT 1
                      FROM story_article AS membership
                      JOIN article AS member_article
                        ON member_article.id = membership.article_id
                      JOIN outlet AS member_outlet
                        ON member_outlet.id = member_article.outlet_id
                      WHERE membership.story_id = st.id
                        AND member_outlet.slug = snapshot.slug
                      UNION ALL
                      SELECT 1
                      FROM story_commentary AS commentary
                      JOIN article AS comment_article
                        ON comment_article.id = commentary.article_id
                      JOIN outlet AS comment_outlet
                        ON comment_outlet.id = comment_article.outlet_id
                      WHERE commentary.story_id = st.id
                        AND comment_article.is_opinion IS TRUE
                        AND comment_outlet.slug = snapshot.slug
                  )
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM (
                      SELECT member_outlet.slug
                      FROM story_article AS membership
                      JOIN article AS member_article
                        ON member_article.id = membership.article_id
                      JOIN outlet AS member_outlet
                        ON member_outlet.id = member_article.outlet_id
                      WHERE membership.story_id = st.id
                      UNION
                      SELECT comment_outlet.slug
                      FROM story_commentary AS commentary
                      JOIN article AS comment_article
                        ON comment_article.id = commentary.article_id
                      JOIN outlet AS comment_outlet
                        ON comment_outlet.id = comment_article.outlet_id
                      WHERE commentary.story_id = st.id
                        AND comment_article.is_opinion IS TRUE
                  ) AS current_source
                  WHERE NOT (
                      coalesce(sy.input_snapshot -> 'outlets', '{}'::jsonb)
                      ? current_source.slug
                  )
              )
            """
        )
    )


def downgrade() -> None:
    op.drop_index("ix_synthesis_current_source", table_name="synthesis")
    op.drop_column("synthesis", "source_revision")
    op.drop_column("story", "source_revision")
