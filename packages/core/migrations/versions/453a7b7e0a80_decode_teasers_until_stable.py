"""decode teasers until stable

Revision ID: 453a7b7e0a80
Revises: 5c1ba837097b
Create Date: 2026-10-04 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from unbubble_core.markup import decode_entities

revision: str = "453a7b7e0a80"
down_revision: str | None = "5c1ba837097b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: A named or numeric character reference, which is all `html.unescape` acts on.
_ENTITY = r"&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);"


def upgrade() -> None:
    # Revision 5c1ba837097b decoded stored teasers once, and a teaser its
    # feed had escaped twice still read «&nbsp;» afterwards: one Le Temps
    # teaser among 27,134 articles on production on 2026-10-04. Decoded here
    # by the rule ingestion applies (`unbubble_core.markup`), whitespace
    # collapsed as before. Titles were checked on the same day and carry no
    # entity, only literal ampersands («Brighton & Hove Albion»), which the
    # rule leaves alone; the teaser is the only field revision 5c1ba837097b
    # touched and the only one this one touches.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, teaser FROM article WHERE teaser ~ :entity"), {"entity": _ENTITY}
    ).all()
    for article_id, teaser in rows:
        decoded = " ".join(decode_entities(teaser).split()) or None
        if decoded == teaser:
            continue
        bind.execute(
            sa.text("UPDATE article SET teaser = :teaser WHERE id = :id"),
            {"teaser": decoded, "id": article_id},
        )


def downgrade() -> None:
    # Nothing to undo: the encoded form carried no information the decoded
    # one lacks.
    pass
