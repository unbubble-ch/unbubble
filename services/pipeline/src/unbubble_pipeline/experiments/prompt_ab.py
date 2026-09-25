"""Run the pipeline's prompts on a fixed story sample, and compare two runs.

Written to answer one question: did the tagged, rewritten prompts of decision
0018 make the output better or worse than the prompts they replaced? One arm is
this tree; the other is the same script run by path against an older checkout,
with that checkout's sources first on ``PYTHONPATH`` and its prompts in
``UNBUBBLE_PROMPTS_DIR`` -- so each arm pairs its prompts with the code that
renders them, which is the only fair comparison when the rendering changed too.

Everything runs through the real stage functions inside a transaction that is
rolled back, so the database is read and never written. Card reuse is switched
off in both arms, or the old arm would copy production's cards.

    run     <arm> <sample.txt> <out.jsonl>   story ids, one per line
    compare <old.jsonl> <new.jsonl>
"""

from __future__ import annotations

import json
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

#: Any quotation mark a model might set, straight or typographic.
QUOTE = re.compile(r"[«»„“”\"‹›]")  # noqa: RUF001  # naming these characters is the point
#: Most members synthesised per story, to bound the cost of one arm.
MAX_MEMBERS = 8


def run(arm: str, sample_path: str, out_path: str) -> None:
    from sqlalchemy import event, select
    from sqlalchemy.orm import Session

    from unbubble_core.config import get_settings
    from unbubble_core.db import get_session_factory
    from unbubble_core.enums import Language
    from unbubble_core.llm.client import LlmClient
    from unbubble_core.llm.translate import translate_headline
    from unbubble_core.models import Article, LlmCall, Story
    from unbubble_pipeline import opinion, slugs
    from unbubble_pipeline.synthesis import guardrails, perspectives, stage2
    from unbubble_pipeline.synthesis.stage1 import extract_one

    settings = get_settings()
    if settings.release_policy != "private_alpha":
        raise SystemExit("set UNBUBBLE_RELEASE_POLICY=private_alpha: it is what production runs")
    client = LlmClient(settings)
    factory = get_session_factory()
    out = Path(out_path).open("w", encoding="utf-8")  # noqa: SIM115  # held for the whole run

    def emit(**row: Any) -> None:
        out.write(json.dumps({"arm": arm, **row}, ensure_ascii=False, default=str) + "\n")
        out.flush()

    def capture(session: Session) -> list[object]:
        added: list[object] = []
        event.listen(session, "transient_to_pending", lambda _s, obj: added.append(obj))
        return added

    def calls(added: Iterable[object]) -> dict[str, dict[str, float]]:
        by: dict[str, dict[str, float]] = {}
        for call in (o for o in added if isinstance(o, LlmCall)):
            bucket = by.setdefault(call.purpose, {"n": 0, "errors": 0, "cost": 0.0})
            bucket["n"] += 1
            bucket["errors"] += 0 if call.ok else 1
            bucket["cost"] += call.cost_usd or 0.0
        return by

    # Replaced by name rather than imported, because the two arms are
    # different code and these module attributes are the seams both still have.
    setattr(perspectives, "previous_cards", lambda *_a, **_k: {})  # noqa: B010
    reports: list[dict[str, Any]] = []
    validate: Callable[..., Any] = getattr(guardrails, "validate_synthesis")  # noqa: B009

    def recording_validate(synthesis: Any, **kwargs: Any) -> Any:
        report = validate(synthesis, **kwargs)
        reports.append(
            {
                "language": str(kwargs.get("requested_language")),
                "errors": report.errors,
                "insight_errors": report.insight_errors,
                "insight_warnings": report.insight_warnings,
                "blind_spot_errors": report.blind_spot_errors,
                "quote_errors": report.quote_errors,
                "empty_insight": not synthesis.insight.strip(),
            }
        )
        return report

    setattr(guardrails, "validate_synthesis", recording_validate)  # noqa: B010

    story_ids = [line.strip() for line in Path(sample_path).read_text().splitlines() if line]
    for sid in story_ids:
        session = factory()
        added = capture(session)
        reports.clear()
        try:
            story = session.get(Story, uuid.UUID(sid))
            if story is None:
                emit(kind="error", story=sid, error="no such story")
                continue
            members = [m.article for m in story.story_articles][:MAX_MEMBERS]
            members += [link.article for link in story.commentary][:2]
            for article in members:
                if not (article.content and article.content.fulltext):
                    continue
                article.extraction = None
                started = time.time()
                ok = extract_one(session, article, client, settings)
                extraction: dict[str, Any] = article.extraction or {}
                headlines = extraction.get("headlines") or {}
                framing = extraction.get("framing") or {}
                emit(
                    kind="article",
                    story=story.slug,
                    article=str(article.id),
                    outlet=article.outlet.slug,
                    language=article.language.value,
                    ok=ok,
                    seconds=round(time.time() - started, 1),
                    identical_headline_slots=len(headlines) - len(set(headlines.values())),
                    diction=extraction.get("diction"),
                    diction_has_quote_marks=bool(QUOTE.search(extraction.get("diction") or "")),
                    framing_status=extraction.get("framing_status"),
                    findings=len(framing.get("findings") or []),
                    terms=framing.get("terms"),
                    terms_dropped=extraction.get("framing_terms_dropped"),
                )
            before = {s.id for s in story.syntheses}
            started = time.time()
            counts = stage2.synthesise_story(session, story, client, settings)
            session.flush()
            session.refresh(story)
            for row in (s for s in story.syntheses if s.id not in before):
                sections = row.sections or {}
                insight = sections.get("insight") or ""
                emit(
                    kind="synthesis",
                    story=story.slug,
                    language=row.language.value,
                    status=row.status.value,
                    insight=insight,
                    insight_quotes=re.findall(r"«\s*([^»]+?)\s*»", insight),
                    cards=[
                        {"outlet": p.get("outlet_slug"), "text": p.get("text")}
                        for p in sections.get("perspectives", [])
                    ],
                    shared_facts=sections.get("shared_facts"),
                    blind_spots=sections.get("blind_spots"),
                )
            emit(
                kind="story",
                story=story.slug,
                story_kind=story.kind.value,
                counts=counts,
                reports=list(reports),
                calls=calls(added),
                seconds=round(time.time() - started, 1),
            )
        except Exception as exc:  # noqa: BLE001  # an experiment: the row says what broke
            emit(kind="error", story=sid, error=f"{type(exc).__name__}: {exc}"[:500])
        finally:
            session.rollback()
            session.close()

    # The small prompts, on a fixed sample of recent articles and on the stories.
    setattr(slugs, "unpriced_today", lambda _s: 0)  # noqa: B010
    setattr(slugs, "over_cap", lambda *_a, **_k: False)  # noqa: B010
    fell_back: list[str] = []
    story_slug = slugs.story_slug

    def recording_story_slug(title: str, session: Session) -> str:
        fell_back.append(title)
        return story_slug(title, session)

    setattr(slugs, "story_slug", recording_story_slug)  # noqa: B010
    session = factory()
    added = capture(session)
    try:
        recent = session.scalars(
            select(Article)
            .where(Article.published_at.is_not(None))
            .order_by(Article.published_at.desc())
            .limit(400)
        ).all()
        articles = sorted(recent, key=lambda a: str(a.id))[:40]
        for article in articles:
            stored = article.is_opinion
            article.is_opinion = None
            opinion.classify_one(session, article, client, settings)
            emit(
                kind="classify",
                article=str(article.id),
                title=article.title,
                stored=stored,
                label=article.is_opinion,
            )
        targets = {Language.DE: Language.FR, Language.FR: Language.IT, Language.IT: Language.DE}
        for article in articles[:30]:
            headline, _call = translate_headline(
                client,
                model=f"openai/{settings.model_extraction}",
                title=article.title,
                source=article.language,
                target=targets[article.language],
            )
            emit(kind="translate", title=article.title, headline=headline, usable=bool(headline))
        for sid in story_ids:
            story = session.get(Story, uuid.UUID(sid))
            if story is None:
                continue
            titles = [m.article.title for m in story.story_articles]
            fell_back.clear()
            slug = slugs.neutral_slug(titles, titles[0], session, client, settings)
            # `neutral_slug` ends in `story_slug` either way; it fell back when the
            # title it passed on is the fallback headline rather than the model's.
            emit(kind="slug", story=story.slug, slug=slug, fell_back=fell_back[-1:] == titles[:1])
        emit(kind="small_calls", calls=calls(added))
    finally:
        session.rollback()
        session.close()
        out.close()


def _load(path: str) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        rows[row["kind"]].append(row)
    return rows


def _share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "0/0"


def summarise(rows: dict[str, list[dict[str, Any]]]) -> dict[str, object]:
    s: dict[str, object] = {}
    arts = rows["article"]
    s["articles"] = len(arts)
    s["extraction ok"] = _share(sum(a["ok"] for a in arts), len(arts))
    s["untranslated headline slot"] = _share(
        sum(a["identical_headline_slots"] > 0 for a in arts), len(arts)
    )
    s["diction with quotation marks"] = _share(
        sum(a["diction_has_quote_marks"] for a in arts), len(arts)
    )
    s["framing ready"] = _share(sum(a["framing_status"] == "ready" for a in arts), len(arts))
    kept = sum(len(a["terms"] or []) for a in arts)
    dropped = sum(a["terms_dropped"] or 0 for a in arts)
    s["terms kept of proposed"] = _share(kept, kept + dropped)
    s["articles with a term"] = _share(sum(bool(a["terms"]) for a in arts), len(arts))

    first: Counter[str] = Counter()
    checked = retries = 0
    for story in rows["story"]:
        seen: set[str] = set()
        for rep in story["reports"]:
            if rep["language"] in seen:
                retries += 1
                continue
            seen.add(rep["language"])
            checked += 1
            first["hard error"] += bool(rep["errors"])
            first["insight error"] += bool(rep["insight_errors"])
            first["insight warning"] += bool(rep["insight_warnings"])
            first["blind-spot error"] += bool(rep["blind_spot_errors"])
            first["quote error"] += bool(rep["quote_errors"])
            first["empty insight"] += bool(rep.get("empty_insight"))
            first["clean"] += not (
                rep["errors"]
                or rep["insight_errors"]
                or rep["insight_warnings"]
                or rep["blind_spot_errors"]
            )
    s["languages checked"] = checked
    for key in (
        "clean",
        "hard error",
        "insight error",
        "insight warning",
        "blind-spot error",
        "quote error",
        "empty insight",
    ):
        s[f"first attempt: {key}"] = _share(first[key], checked)
    # Counted from the ledger, not from the reports: a salvage re-checks the
    # text too, and that is a validation, not a second model call.
    del retries
    s["synthesis retries (model calls)"] = int(
        sum(st["calls"].get("synthesize_retry", {}).get("n", 0) for st in rows["story"])
    )
    s["card calls per card"] = round(
        sum(st["calls"].get("perspective", {}).get("n", 0) for st in rows["story"])
        / max(1, sum(len(x["cards"]) for x in rows["synthesis"])),
        2,
    )

    syn = rows["synthesis"]
    s["syntheses"] = len(syn)
    s["status"] = dict(Counter(x["status"] for x in syn))
    s["final insight present"] = _share(sum(bool(x["insight"]) for x in syn), len(syn))
    quoted = [q for x in syn for q in x["insight_quotes"]]
    s["insights quoting a word"] = _share(sum(bool(x["insight_quotes"]) for x in syn), len(syn))
    s["quoted words"] = len(quoted)
    s["quoted words with a (gloss)"] = _share(
        sum(len(re.findall(r"»\s*\(", x["insight"])) for x in syn), len(quoted)
    )
    cards = [c for x in syn for c in x["cards"]]
    s["cards"] = len(cards)
    s["cards quoting a word"] = _share(sum("«" in (c["text"] or "") for c in cards), len(cards))
    counts: Counter[str] = Counter()
    for story in rows["story"]:
        counts.update(story["counts"] or {})
    s["stage-2 counts"] = {k: v for k, v in counts.items() if v}
    cost: Counter[str] = Counter()
    for row in [*rows["story"], *rows["small_calls"]]:
        for purpose, bucket in row["calls"].items():
            cost[purpose] += bucket["cost"]
    s["cost usd"] = round(sum(cost.values()), 3)
    s["errors"] = [e["error"][:100] for e in rows["error"]]

    classified = rows["classify"]
    s["classify agrees with stored label"] = _share(
        sum(c["label"] == c["stored"] for c in classified), len(classified)
    )
    s["translate usable"] = _share(
        sum(t["usable"] for t in rows["translate"]), len(rows["translate"])
    )
    s["slug fell back to a headline"] = _share(
        sum(x["fell_back"] for x in rows["slug"]), len(rows["slug"])
    )
    return s


def compare(old_path: str, new_path: str) -> None:
    old, new = _load(old_path), _load(new_path)
    a, b = summarise(old), summarise(new)
    print(f"| {'measure':38} | {'old':24} | {'new':24} |")
    print(f"|{'-' * 40}|{'-' * 26}|{'-' * 26}|")
    for key in dict.fromkeys([*a, *b]):
        print(f"| {key:38} | {a.get(key)!s:24} | {b.get(key)!s:24} |")
    labels = {c["article"]: c["label"] for c in old["classify"]}
    for c in new["classify"]:
        if c["article"] in labels and labels[c["article"]] != c["label"]:
            print(f"classify differs: old={labels[c['article']]} new={c['label']} {c['title']!r}")


if __name__ == "__main__":
    command, *arguments = sys.argv[1:]
    if command == "run":
        run(*arguments)
    elif command == "compare":
        compare(*arguments)
    else:
        raise SystemExit(__doc__)
