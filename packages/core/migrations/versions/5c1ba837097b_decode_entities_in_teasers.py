"""decode html entities in teasers

Revision ID: 5c1ba837097b
Revises: 3c7a9e1f5b20
Create Date: 2026-10-03 18:00:00.000000
"""

import html
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5c1ba837097b"
down_revision: str | None = "3c7a9e1f5b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: A named or numeric character reference, which is all `html.unescape` acts on.
_ENTITY = r"&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);"


def upgrade() -> None:
    # Ingestion decodes entities since this revision (`ingest.clean_text`);
    # the teasers stored before it still read «&nbsp;» and «&#8230;». Decoded
    # the way ingestion now does it, whitespace collapsed as before. A
    # teaser-only article's extraction is keyed on its text, so the ones in a
    # story are extracted once more from the decoded teaser: about 140 on a
    # copy of production on 2026-10-03.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, teaser FROM article WHERE teaser ~ :entity"), {"entity": _ENTITY}
    ).all()
    for article_id, teaser in rows:
        decoded = " ".join(html.unescape(teaser).split()) or None
        bind.execute(
            sa.text("UPDATE article SET teaser = :teaser WHERE id = :id"),
            {"teaser": decoded, "id": article_id},
        )


def downgrade() -> None:
    # Nothing to undo: the encoded form carried no information the decoded
    # one lacks.
    pass
