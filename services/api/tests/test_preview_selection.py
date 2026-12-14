"""Story illustration URL mapping."""

from types import SimpleNamespace

from unbubble_api.mappers import _illustration_url
from unbubble_core.config import Settings


def test_illustration_url_is_none_until_generated() -> None:
    story = SimpleNamespace(illustration_key=None)
    assert _illustration_url(story, Settings()) is None  # type: ignore[arg-type]


def test_illustration_url_joins_public_base_and_key() -> None:
    story = SimpleNamespace(illustration_key="marco-chiesa.webp")
    cfg = Settings(illustrations_public_base="/illustrations/")
    assert _illustration_url(story, cfg) == "/illustrations/marco-chiesa.webp"  # type: ignore[arg-type]
