"""Export the article corpus for the embedding benchmark's retrieval haystack.

Only display-safe fields, and the output is git-ignored: the benchmark needs a
realistic haystack, not a second copy of the corpus living in version control.
"""

import json

from sqlalchemy import select

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.models import Article
from unbubble_core.paths import find_repo_data_root

OUTPUT = "tools/embedding-benchmark/pool.json"


def main() -> int:
    cap = get_settings().teaser_max_chars
    with session_scope() as session:
        pool = [
            {
                "lang": article.language.value,
                "title": article.title,
                "teaser": (article.teaser or "")[:cap],
            }
            for article in session.scalars(select(Article).where(Article.title != ""))
        ]
    path = find_repo_data_root() / OUTPUT
    path.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {path} ({len(pool)} articles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
