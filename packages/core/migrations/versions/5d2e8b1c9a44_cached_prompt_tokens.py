"""cached prompt tokens on llm_call

Revision ID: 5d2e8b1c9a44
Revises: 4c1f0a2e7d55
Create Date: 2026-08-28 08:40:00

Prompts are now ordered stable-prefix-first so providers can serve the shared
part from cache (owner's request, 2026-08-28). Whether they do is a number the
provider reports per response (`prompt_tokens_details.cached_tokens`); recording
it is the only way to know the restructuring paid off.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "5d2e8b1c9a44"
down_revision: str | None = "4c1f0a2e7d55"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("llm_call", sa.Column("cached_prompt_tokens", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_call", "cached_prompt_tokens")
