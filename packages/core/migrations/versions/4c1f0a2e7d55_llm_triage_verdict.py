"""llm triage verdict on synthesis_review

Revision ID: 4c1f0a2e7d55
Revises: 2a7c1e9d4b10
Create Date: 2026-08-28 07:40:00

An LLM reads every fresh synthesis against its sources before a human does and
records 'approve' or 'raise' here; only raised stories reach the Telegram queue
(owner's decision, 2026-08-28). Human rows keep NULL.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "4c1f0a2e7d55"
down_revision: str | None = "2a7c1e9d4b10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("synthesis_review", sa.Column("verdict", sa.String(length=16), nullable=True))
    op.create_index("ix_synthesis_review_verdict", "synthesis_review", ["verdict"])


def downgrade() -> None:
    op.drop_index("ix_synthesis_review_verdict", table_name="synthesis_review")
    op.drop_column("synthesis_review", "verdict")
