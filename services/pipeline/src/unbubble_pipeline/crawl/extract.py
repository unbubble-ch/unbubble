"""Full-text extraction with trafilatura.

What comes out of here goes into the analysis store only. It has no schema, no
API path, and a purge date (docs/legal.md 2.2).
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
    description: str | None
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

    title = description = author = published = None
    try:
        metadata = trafilatura.extract_metadata(html_text, default_url=url)
        if metadata is not None:
            title = metadata.title
            description = metadata.description
            author = metadata.author
            published = _as_datetime(metadata.date)
    except Exception as exc:  # noqa: BLE001  # metadata is optional; the text was extracted and is kept
        log.debug("extract.metadata_failed", url=url, error=str(exc))

    return Extraction(
        text=text,
        title=title,
        description=description,
        published_at=published,
        author=author,
    )


def public_preview(extraction: Extraction, max_chars: int) -> str | None:
    """Return the publisher-visible abstract or opening paragraph, bounded.

    Sitemap discovery often supplies only a headline. Article pages still
    nominate a description for link previews, including when the remainder is
    gated. Preserve that short public material before discarding paywalled body
    text so a later analysis can state exactly what it was based on.
    """
    description = " ".join((extraction.description or "").split())
    opening = ""
    if extraction.text:
        opening = next(
            (" ".join(line.split()) for line in extraction.text.splitlines() if line.strip()), ""
        )
    if description and opening:
        if description in opening:
            preview = opening
        elif opening in description:
            preview = description
        else:
            preview = f"{description} {opening}"
    else:
        preview = description or opening
    return preview[:max_chars] or None
