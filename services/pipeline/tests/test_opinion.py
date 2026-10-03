"""The opinion label for articles that never become story members.

The commentary linker and the debate gate read this label on non-members, and
Stage 1 never labels a non-member; measured on 2026-09-14 that left 98% of the
candidate pool unclassified (docs/decisions/0012). The cases here are the ones
that decide whether the label can be trusted: who is asked, what they are
shown, and what happens to the answer.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy.dialects import postgresql

from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.llm.schemas import OpinionLabel
from unbubble_pipeline import opinion

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]


def test_the_lead_is_cut_at_a_sentence_end() -> None:
    body = "Erster Satz. Zweiter Satz mit\n mehr Text.  Dritter Satz, der abgeschnitten wird."
    lead = opinion.lead_text(body, chars=40)
    assert lead == "Erster Satz. Zweiter Satz mit mehr Text."
    # No boundary within reach: a hard cut rather than nothing.
    assert len(opinion.lead_text("x" * 500, chars=100)) == 100
    assert opinion.lead_text(None, chars=100) == ""


def test_only_unlabelled_primaries_with_text_are_asked() -> None:
    session = Mock()
    session.scalars.return_value.all.return_value = []

    opinion.pending_articles(session, limit=10, window_days=14)

    sql = str(session.scalars.call_args.args[0].compile(dialect=postgresql.dialect()))
    where = sql.split("WHERE", 1)[1]
    assert "article.is_opinion IS NULL" in where
    assert "article.is_syndication_primary IS true" in where
    assert "article.fulltext_status != " in where
    assert "LIMIT" in sql


def _article(
    *,
    is_opinion: bool | None = None,
    body: str | None = "Ein Text.",
    title: str = "Kommentar: Die Neutralität ist kein Museum",
    teaser: str = "Ein Plädoyer.",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=title,
        teaser=teaser,
        url="https://www.woz.ch/2640/meinung/die-neutralitaet/!ABC",
        language=Language.DE,
        is_opinion=is_opinion,
        outlet=SimpleNamespace(name="WOZ"),
        content=SimpleNamespace(fulltext=body) if body is not None else None,
    )


def test_the_answer_lands_on_the_article_and_in_the_ledger(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    session = Mock()
    client = Mock()
    client.structured.return_value = (OpinionLabel(is_opinion=True, genre="commentary"), Mock())
    recorded: list[dict[str, object]] = []
    monkeypatch.setattr(opinion, "record", lambda _s, **kw: recorded.append(kw))
    article = _article()

    assert opinion.classify_one(session, article, client, SETTINGS)  # type: ignore[arg-type]

    assert article.is_opinion is True
    assert recorded and recorded[0]["purpose"] == "classify" and recorded[0].get("error") is None
    user = client.structured.call_args.kwargs["user"]
    assert "Die Neutralität ist kein Museum" in user and "Ein Text." in user


def test_stage_one_s_label_is_never_overwritten() -> None:
    """Stage 1 read the whole text; a label from the opening does not outrank it."""
    client = Mock()
    assert not opinion.classify_one(Mock(), _article(is_opinion=False), client, SETTINGS)  # type: ignore[arg-type]
    client.structured.assert_not_called()


def test_a_failed_call_leaves_the_article_for_the_next_run(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = Mock()
    client.structured.side_effect = RuntimeError("502")
    recorded: list[dict[str, object]] = []
    monkeypatch.setattr(opinion, "record", lambda _s, **kw: recorded.append(kw))
    article = _article()

    assert not opinion.classify_one(Mock(), article, client, SETTINGS)  # type: ignore[arg-type]

    assert article.is_opinion is None
    assert recorded and recorded[0]["error"] == "502"


def test_an_article_whose_own_words_contain_braces_is_classified(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The article that stopped ingestion on 2026-09-19, through the real prompt.

    Corriere del Ticino reported on the Swiss {ai} Weeks -- the event's actual
    name. Rendering it left a brace pair in the filled prompt, the leftover
    scan called that an unfilled placeholder, and the raise happened before the
    call and therefore before this function's error handling: no label, no
    dead letter, and the same article back in the next batch half an hour later.
    """
    session = Mock()
    client = Mock()
    client.structured.return_value = (OpinionLabel(is_opinion=False, genre="report"), Mock())
    monkeypatch.setattr(opinion, "record", lambda _s, **kw: None)
    article = _article(
        title="AI integrata o aperta: a Bioggio il confronto",
        teaser="L'incontro è inserito nel calendario delle Swiss {ai} Weeks.",
        body="Le Swiss {ai} Weeks portano a Bioggio due approcci all'intelligenza artificiale.",
    )

    assert opinion.classify_one(session, article, client, SETTINGS)  # type: ignore[arg-type]

    assert article.is_opinion is False
    user = client.structured.call_args.kwargs["user"]
    assert "Swiss {ai} Weeks" in user
