"""Explicit, bounded local rehearsal on an existing story; never run on the VPS.

Mount this script in the local Compose pipeline container and pass one slug.
Uses real retrieval, extraction, synthesis and publishing functions. Outputs
only progress/counts, not source bodies or credentials. The daemon stays off.
"""

import sys

from sqlalchemy import select

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import FulltextStatus
from unbubble_core.llm.client import LlmClient
from unbubble_core.models import Story
from unbubble_pipeline.assets.ingestion import _fetch_one
from unbubble_pipeline.crawl.fetcher import polite_client
from unbubble_pipeline.review import newest_drafts
from unbubble_pipeline.synthesis import stage1, stage2, triage

settings = get_settings()
if settings.release_policy != "private_alpha" or settings.git_sha != "private-alpha-local":
    raise SystemExit("Only the explicitly stamped local-alpha configuration is allowed")
slug = sys.argv[1]
client = LlmClient()
with session_scope() as session:
    story = session.scalar(select(Story).where(Story.slug == slug))
    if story is None:
        raise SystemExit("Unknown story")
    articles = {m.article.id: m.article for m in story.story_articles}
    articles.update({m.article.id: m.article for m in story.commentary})
    if len(articles) > 15:
        raise SystemExit("Rehearsal limited to fifteen articles")
    # Refresh one previously accessible source through the real polite crawler.
    article = next(
        (a for a in articles.values() if a.fulltext_status == FulltextStatus.FETCHED), None
    )
    if article:
        with polite_client() as fetcher:
            result = _fetch_one(session, fetcher, article, settings.fulltext_retention_days)
        print(f"REHEARSAL refresh={result}", flush=True)
    for article in articles.values():
        if stage1.needs_extraction(article, settings):
            stage1.extract_one(session, article, client, settings)
            session.commit()
        print(
            f"REHEARSAL extraction={article.outlet.slug} framing="
            f"{(article.extraction or {}).get('framing_status', 'absent')}",
            flush=True,
        )
    print(
        f"REHEARSAL synthesis={stage2.synthesise_story(session, story, client, settings)}",
        flush=True,
    )
    session.commit()
    drafts = newest_drafts(story)
    result = triage.triage_story(session, story, drafts, client, settings)
    print(f"REHEARSAL release={result}", flush=True)
    if result is None or not result.published or len(drafts) != 3:
        raise SystemExit("Rehearsal did not publish all three language versions")
