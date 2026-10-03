"""Report, perspective or discard, for every fetched article.

The kind is collected beside the opinion label and read by nothing yet
(docs/decisions/0023). What these cases hold: who is asked, what they are
shown, that the answer lands on the article and never on ``is_opinion``, and
that an outage is visible rather than silent.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from dagster import build_asset_context
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, Language
from unbubble_core.llm.prompts import load_prompt
from unbubble_core.llm.schemas import ArticleKindLabel
from unbubble_pipeline import article_kind
from unbubble_pipeline.assets import classification

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]


def _article(
    *,
    kind: ArticleKind | None = None,
    body: str | None = "Der Bundesrat hat am Mittwoch entschieden.",
    url: str = "https://www.nzz.ch/meinung/die-fetten-jahre-sind-vorbei-ld.10025453?reduced=true",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        url=url,
        title="KOMMENTAR - Die fetten Jahre sind vorbei",
        teaser="Jahrelang wurde das Geld mit beiden Händen ausgegeben.",
        language=Language.DE,
        is_opinion=None,
        kind=kind,
        kind_reason=None,
        outlet=SimpleNamespace(name="NZZ"),
        content=SimpleNamespace(fulltext=body) if body is not None else None,
    )


def test_the_address_is_shown_without_host_or_query() -> None:
    """The section is evidence; the host repeats the newsroom and the query is noise."""
    assert (
        article_kind.url_path("https://www.nzz.ch/meinung/x-ld.1?reduced=true") == "/meinung/x-ld.1"
    )
    assert article_kind.url_path("https://www.woz.ch") == "/"


def test_only_primaries_without_a_kind_are_asked() -> None:
    session = Mock()
    session.scalars.return_value.all.return_value = []

    article_kind.pending_articles(session, limit=10, window_days=14)

    sql = str(session.scalars.call_args.args[0].compile(dialect=postgresql.dialect()))
    where = sql.split("WHERE", 1)[1]
    assert "article.kind IS NULL" in where
    assert "article.is_syndication_primary IS true" in where
    assert "article.fulltext_status != " in where
    assert "is_opinion" not in where
    assert "LIMIT" in sql
    # A commentary link older than the window is classified too: without a
    # kind it would drop off its story at the next release.
    assert "article.published_at >= " in where
    assert "story_commentary.article_id" in where


def test_the_answer_lands_on_the_kind_and_never_on_the_opinion_label(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = Mock()
    client.structured.return_value = (
        ArticleKindLabel(kind="perspective", reason="Filed under /meinung/."),
        Mock(),
    )
    recorded: list[dict[str, object]] = []
    monkeypatch.setattr(article_kind, "record", lambda _s, **kw: recorded.append(kw))
    article = _article()

    assert article_kind.classify_one(Mock(), article, client, SETTINGS)  # type: ignore[arg-type]

    assert article.kind is ArticleKind.PERSPECTIVE
    assert article.kind_reason == "Filed under /meinung/."
    assert article.is_opinion is None
    assert (
        recorded and recorded[0]["purpose"] == "classify_kind" and recorded[0].get("error") is None
    )
    user = client.structured.call_args.kwargs["user"]
    assert "/meinung/die-fetten-jahre-sind-vorbei-ld.10025453" in user
    assert "reduced=true" not in user
    assert "Der Bundesrat hat am Mittwoch entschieden." in user


def test_a_paywalled_article_is_judged_on_what_was_lawfully_read(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """No stored text, so none is shown, and the model is told why the opening is empty."""
    client = Mock()
    client.structured.return_value = (ArticleKindLabel(kind="report", reason="r"), Mock())
    monkeypatch.setattr(article_kind, "record", lambda _s, **kw: None)

    article_kind.classify_one(Mock(), _article(body=None), client, SETTINGS)  # type: ignore[arg-type]

    assert '<opening available="false"/>' in client.structured.call_args.kwargs["user"]


def test_a_classified_article_is_not_asked_again() -> None:
    client = Mock()
    article = _article(kind=ArticleKind.DISCARD)
    assert not article_kind.classify_one(Mock(), article, client, SETTINGS)  # type: ignore[arg-type]
    client.structured.assert_not_called()


def test_a_failed_call_leaves_the_article_for_the_next_run(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = Mock()
    client.structured.side_effect = RuntimeError("502")
    recorded: list[dict[str, object]] = []
    monkeypatch.setattr(article_kind, "record", lambda _s, **kw: recorded.append(kw))
    article = _article()

    assert not article_kind.classify_one(Mock(), article, client, SETTINGS)  # type: ignore[arg-type]

    assert article.kind is None
    assert recorded and recorded[0]["error"] == "502"


def test_only_the_three_kinds_validate() -> None:
    with pytest.raises(ValidationError):
        ArticleKindLabel(kind="opinion", reason="r")  # type: ignore[arg-type]
    assert {kind.value for kind in ArticleKind} == {"report", "perspective", "discard"}


def test_the_prompt_carries_no_specimen_answer() -> None:
    """A specimen answer in a prompt gets copied (docs/decisions/0022): the
    prompt states rules and contrasts and names the output keys, never a
    filled-in answer the model could echo."""
    template, _ = load_prompt(article_kind.PROMPT)
    assert '"kind":' not in template
    assert '"reason":' not in template
    assert "<examples>" not in template


def test_switched_off_the_asset_asks_nobody(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        classification,
        "get_settings",
        lambda: Settings(_env_file=None, classify_kind=False),  # type: ignore[call-arg]
    )
    db, llm = Mock(), Mock()

    result = classification.classify_kind(build_asset_context(resources={"db": db, "llm": llm}))

    assert result.value == 0
    db.session.assert_not_called()
    llm.client.assert_not_called()


def test_kind_totals_reads_a_real_result(pg_session: Any) -> None:
    """A stand-in session hid this: `dict()` of a real SQLAlchemy result fails."""
    from unbubble_pipeline.assets.classification import kind_totals

    totals = kind_totals(pg_session)

    assert all(kind is None or isinstance(kind, ArticleKind) for kind in totals)
    assert all(isinstance(n, int) and n >= 0 for n in totals.values())
