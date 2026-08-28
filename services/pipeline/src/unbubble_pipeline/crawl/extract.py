"""Full-text extraction with trafilatura.

What comes out of here goes into the analysis store only. It has no schema, no
API path, and a purge date (CLAUDE.md 2.2).
"""

from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
import trafilatura
from trafilatura.settings import use_config

log = structlog.get_logger(__name__)

# trafilatura's default signal handling does not survive Dagster's threads.
_CONFIG = use_config()
_CONFIG.set("DEFAULT", "EXTRACTION_TIMEOUT", "0")


@dataclass(slots=True)
class Extraction:
    text: str | None
    title: str | None
    published_at: datetime | None
    author: str | None

    @property
    def ok(self) -> bool:
        return bool(self.text and self.text.strip())


def _as_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def extract(html_text: str, url: str) -> Extraction:
    """Extract the article body and whatever metadata the page carries."""
    text = trafilatura.extract(
        html_text,
        url=url,
        favor_precision=True,
        include_comments=False,
        include_tables=False,
        deduplicate=True,
        config=_CONFIG,
    )

    title = author = published = None
    try:
        metadata = trafilatura.extract_metadata(html_text, default_url=url)
        if metadata is not None:
            title = metadata.title
            author = metadata.author
            published = _as_datetime(metadata.date)
    except Exception as exc:  # noqa: BLE001  # metadata is optional; the text was extracted and is kept
        log.debug("extract.metadata_failed", url=url, error=str(exc))

    return Extraction(text=text, title=title, published_at=published, author=author)
