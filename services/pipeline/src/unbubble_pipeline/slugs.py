"""Story slugs.

A published story's slug is its public URL and must never change (CLAUDE.md 6),
so slugs are language-neutral, generated once at promotion, and made unique by
suffix rather than by rewriting.
"""

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.models import Story

MAX_WORDS = 8
MAX_LENGTH = 80


def slugify(title: str) -> str:
    """ASCII, lowercase, hyphenated. Umlauts transliterate the German way."""
    text = title.strip()
    for source, target in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(source, target).replace(source.upper(), target)
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    words = [w for w in text.split("-") if w][:MAX_WORDS]
    return "-".join(words)[:MAX_LENGTH].strip("-") or "story"


def story_slug(title: str, session: Session) -> str:
    """A slug not yet taken. Collisions get a numeric suffix, never a rewrite."""
    base = slugify(title)
    candidate = base
    suffix = 2
    while session.scalar(select(Story.id).where(Story.slug == candidate)) is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate
