"""cost ledger in USD

Revision ID: 2a7c1e9d4b10
Revises: 013bceb98f18
Create Date: 2026-08-28 07:10:00

The models are now reached through OpenRouter, which bills in dollars and
reports the exact figure on every response. The ledger keeps the provider's
currency instead of converting it (owner's decision, 2026-08-28). Rows written
before this migration were computed from a per-million rate table and are
carried unchanged: the same numbers, read as dollars, are within a few percent
of what was actually paid, and marked as such in docs/runbook.md.
"""

from __future__ import annotations

from alembic import op

revision: str = "2a7c1e9d4b10"
down_revision: str | None = "013bceb98f18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("llm_call", "cost_chf", new_column_name="cost_usd")


def downgrade() -> None:
    op.alter_column("llm_call", "cost_usd", new_column_name="cost_chf")
