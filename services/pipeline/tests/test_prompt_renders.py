"""Every prompt, rendered by the code that sends it, from hostile third-party text.

A prompt is two halves written in two places: the file says what the data
means, the builder decides what the data is. An audit that rendered all of
them found the escaping sound and the descriptions wrong in a dozen places:
attributes no prompt mentioned, a coverage list in names the writer was
forbidden to use, a `<retrieval>` element carrying an instruction nobody had
described. Nothing failed, because nothing compared the halves.

This file does, for every prompt in `prompts/`:

* the render equals a committed golden file, so any change to what a model
  reads shows up in review as a diff of exactly that;
* no hostile string closes one of our tags or opens one of its own;
* every element and attribute the builder emits is described by the prompt,
  and every element the prompt describes is emitted.

`make golden-prompts` rewrites the golden files after a deliberate change.
A change to what Stage 2 reads is a change to the evidence: decide whether it
earns a backfill (`policy.INPUT_POLICY_VERSION`), and note it in the PR.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from xml.etree import ElementTree

import pytest

from unbubble_core.config import Settings
from unbubble_core.enums import (
    ArticleKind,
    Cadence,
    FulltextStatus,
    Language,
    PaywallModel,
    RatingDimension,
    StoryKind,
)
from unbubble_core.llm.client import LlmError
from unbubble_core.llm.prompts import load_prompt, render, template_names, xml_element, xml_join
from unbubble_core.llm.schemas import ArticlePerspective, PerspectiveParagraph, StorySynthesis
from unbubble_core.llm.translate import translate_headline
from unbubble_core.models import (
    Article,
    ArticleContent,
    Newsroom,
    Outlet,
    OutletRating,
    Owner,
    Story,
    StoryArticle,
    StoryCommentary,
    Synthesis,
)
from unbubble_pipeline import article_kind, opinion, slugs
from unbubble_pipeline.clustering import confirm, threads
from unbubble_pipeline.synthesis import framing, guardrails, prompting, revision, stage1, triage
from unbubble_pipeline.synthesis.policy import (
    PERSPECTIVE_CORRECTION_PROMPT,
    PromptSet,
    correction_turns,
)
from unbubble_pipeline.synthesis.triage import Issue

HERE = Path(__file__).parent
FIXTURE = HERE / "fixtures" / "hostile_story.json"
GOLDEN = HERE / "golden" / "prompts"
#: Set by `make golden-prompts`: write the renders instead of comparing them.
UPDATE = os.environ.get("UNBUBBLE_UPDATE_GOLDEN") == "1"

_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_OPEN = re.compile(r"<([a-z_]+)((?:\s+[a-z_]+=\"[^\"]*\")*)\s*/?>")
_ATTR = re.compile(r"([a-z_]+)=\"")
_BACKTICKED = re.compile(r"`([^`\n]+)`")


@dataclass
class World:
    settings: Settings
    hostile: str
    articles: dict[str, Article]
    story: Story
    debate: Story


def _with_hostile(value: Any, hostile: str) -> Any:
    if isinstance(value, str):
        return value.replace("HOSTILE", hostile)
    if isinstance(value, list):
        return [_with_hostile(item, hostile) for item in value]
    if isinstance(value, dict):
        return {key: _with_hostile(item, hostile) for key, item in value.items()}
    return value


def _world() -> World:
    """The fixture as ORM objects, built afresh: some builders write to articles."""
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    hostile = raw["hostile"]
    data = _with_hostile(raw, hostile)
    newsrooms: dict[str, Newsroom] = {}
    outlets: dict[str, Outlet] = {}
    for spec in data["outlets"]:
        desk = newsrooms.get(spec["newsroom"])
        if desk is None:
            owner = spec["owner"]
            desk = Newsroom(
                id=uuid.uuid5(uuid.NAMESPACE_URL, spec["newsroom"]),
                name=spec["newsroom"],
                slug=spec["newsroom"].lower().replace(" ", "-"),
                owner=Owner(
                    name=owner["name"],
                    slug=owner["name"].lower().replace(" ", "-"),
                    legal_form=owner.get("legal_form"),
                    controlled_by=owner.get("controlled_by"),
                    shareholders=owner.get("shareholders"),
                    ties=owner.get("ties"),
                    source_url=owner.get("source_url"),
                ),
            )
            newsrooms[spec["newsroom"]] = desk
        outlet = Outlet(
            id=uuid.uuid5(uuid.NAMESPACE_URL, spec["slug"]),
            newsroom_id=desk.id,
            newsroom=desk,
            name=spec["name"],
            slug=spec["slug"],
            url=f"https://{spec['slug']}.example",
            language=Language(spec["language"]),
            paywall_model=PaywallModel.FREE,
            cadence=Cadence.DAILY,
        )
        rating = spec["rating"]
        outlet.ratings = (
            [
                OutletRating(
                    dimension=RatingDimension.LEFT_RIGHT,
                    value=rating["value"],
                    side=rating["side"],
                    scale=rating["scale"],
                    source_citation=rating["citation"],
                )
            ]
            if rating
            else []
        )
        outlets[spec["slug"]] = outlet

    articles: dict[str, Article] = {}
    for spec in data["articles"]:
        outlet = outlets[spec["outlet"]]
        article = Article(
            id=uuid.uuid5(uuid.NAMESPACE_URL, spec["key"]),
            outlet=outlet,
            outlet_id=outlet.id,
            title=spec["title"],
            teaser=spec["teaser"],
            url=spec["url"],
            language=outlet.language,
            published_at=(
                datetime.fromisoformat(spec["published_at"]) if spec["published_at"] else None
            ),
            fulltext_status=FulltextStatus.FETCHED if spec["body"] else FulltextStatus.TEASER_ONLY,
            kind=ArticleKind(spec["kind"]),
            is_syndication_primary=True,
            extraction=spec["extraction"],
        )
        if spec["body"]:
            article.content = ArticleContent(fulltext=spec["body"])
        articles[spec["key"]] = article

    def story(kind: StoryKind, members: list[str], commentary: list[str]) -> Story:
        item = Story(
            id=uuid.uuid4(),
            slug=f"bundesrat-plan-b-{kind.value}",
            kind=kind,
            article_count=len(members) + len(commentary),
            newsroom_count=len({articles[k].outlet.newsroom_id for k in members}),
        )
        item.story_articles = [StoryArticle(article=articles[k]) for k in members]
        item.commentary = [StoryCommentary(article=articles[k]) for k in commentary]
        return item

    event = story(
        StoryKind.EVENT,
        ["nzz-report", "watson-report", "watson-romandie-report", "rsi-report"],
        ["nzz-commentary"],
    )
    debate = story(StoryKind.DEBATE, ["nzz-commentary", "watson-romandie-report"], [])
    return World(Settings(_env_file=None), hostile, articles, event, debate)  # type: ignore[call-arg]


class _Capture:
    """A client that records what it was sent and answers nothing.

    Every builder below catches a provider error, so raising one stops each
    of them right after the prompt is built, with nothing written anywhere.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def structured(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        raise LlmError("captured")

    @property
    def last_turn(self) -> str:
        """What the model reads last: the user turn of a continued conversation, or the prompt."""
        call = self.calls[-1]
        history = call.get("history")
        return str(history[-1]["content"]) if history else str(call["user"])


def _session() -> Mock:
    # `get` answers None: no stored verdict, so the check is asked.
    return Mock(get=Mock(return_value=None))


def _snapshot(world: World, story: Story | None = None) -> dict[str, Any]:
    built = prompting.build_input(story or world.story, world.settings)
    assert built is not None
    return built[0]


def _draft(world: World, language: Language, snapshot: dict[str, Any]) -> Synthesis:
    return Synthesis(
        id=uuid.uuid4(),
        language=language,
        version=2,
        headline=f"Der Plan B {world.hostile}",
        sections={"insight": f"Die NZZ nennt es eine «Zumutung». {world.hostile}"},
        output_md=f"## Worum es geht\n\n{world.hostile}",
        claims=[],
        input_snapshot=snapshot,
    )


def _output(world: World) -> StorySynthesis:
    return StorySynthesis(
        language=Language.DE,
        headline="Der Plan B des Bundesrats",
        insight=f"Die NZZ nennt den Plan eine «Zumutung». {world.hostile}",
        shared_facts="Der Bundesrat legt einen Plan vor.",
        blind_spots="Die Gemeinden kommen nicht zu Wort.",
        claims=[],
    )


def _issues(world: World) -> list[Issue]:
    return [Issue(severity="block", text=f"Unbelegt: {world.hostile}", sentence=world.hostile)]


def _captured(run: Callable[[_Capture], Any]) -> str:
    client = _Capture()
    run(client)
    assert client.calls, "the builder never reached the model"
    return client.last_turn


def _classify_opinion(w: World) -> str:
    return opinion.prompt_for(w.articles["nzz-report"], w.settings)


def _classify_kind(w: World) -> str:
    # No teaser and no text: both are marked unavailable rather than empty.
    return article_kind.prompt_for(w.articles["nzz-commentary"], w.settings)


def _confirm_event(w: World) -> str:
    members = ["nzz-report", "watson-report", "watson-romandie-report", "rsi-report"]
    return _captured(
        lambda c: confirm.check_cluster(
            _session(),
            c,  # type: ignore[arg-type]
            w.settings,
            [w.articles[k] for k in members],
        )
    )


def _confirm_attachment(w: World) -> str:
    return _captured(
        lambda c: confirm._ask_relations(
            _session(),
            c,  # type: ignore[arg-type]
            w.settings,
            purpose="confirm_attachment",
            subject=uuid.uuid4(),
            anchors=[w.articles["nzz-report"], w.articles["watson-romandie-report"]],
            candidates=[
                w.articles["watson-report"],
                w.articles["nzz-commentary"],
                w.articles["rsi-report"],
            ],
        )
    )


def _confirm_debate(w: World) -> str:
    return _captured(
        lambda c: confirm.check_debate(
            _session(),
            c,  # type: ignore[arg-type]
            w.settings,
            [w.articles["nzz-commentary"], w.articles["watson-report"]],
        )
    )


def _extract(w: World) -> str:
    return _captured(
        lambda c: stage1.extract_one(_session(), w.articles["nzz-report"], c, w.settings)  # type: ignore[arg-type]
    )


def _framing_evidence(w: World) -> str:
    return _captured(
        lambda c: framing.enrich(_session(), w.articles["nzz-report"], c, w.settings)  # type: ignore[arg-type]
    )


def _slug(w: World) -> str:
    return slugs.prompt_for([a.title for a in w.articles.values()])


def _confirm_subject(w: World) -> str:
    titles = [a.title for a in w.articles.values()]
    half = len(titles) // 2
    return threads.subject_prompt(
        xml_join(xml_element("headline", t, date="2026-10-02") for t in titles[:half]),
        xml_join(xml_element("headline", t, date="2026-10-04") for t in titles[half:]),
    )


def _thread_label(w: World) -> str:
    # Headlines are unbubble's own, but written from newsroom text, so the
    # hostile string reaches them too.
    return threads.prompt_for([a.title for a in w.articles.values()], Language.IT)


def _translate_headline(w: World) -> str:
    return _captured(
        lambda c: translate_headline(
            c,  # type: ignore[arg-type]
            model="openai/test",
            title=w.articles["nzz-report"].title,
            source=Language.DE,
            target=Language.FR,
        )
    )


def _synthesis(w: World, story: Story, language: Language) -> str:
    coverage, _covered = prompting.coverage_summary(story)
    snapshot = _snapshot(w, story)
    # Our own headlines, but written from newsroom text, so the hostile
    # string reaches them too.
    snapshot["earlier_steps"] = {
        language.value: [
            {"headline": f"Bundesrat legt Plan B vor {w.hostile}", "reported_at": "2026-09-28"},
            {"headline": "Kantone reagieren auf Plan B", "reported_at": None},
        ]
    }
    return PromptSet().synthesis_user(
        story.kind,
        language,
        coverage=coverage,
        extracts=prompting.render_extracts(snapshot),
        earlier=prompting.render_earlier_steps(snapshot, language),
    )


def _framing_perspective(w: World) -> str:
    entries = _snapshot(w)["outlets"]["nzz"]
    request = PromptSet().perspective_request("nzz", entries, Language.IT)
    assert request is not None
    return request.user


def _review(w: World) -> str:
    snapshot = _snapshot(w)
    drafts = {code: _draft(w, Language(code), snapshot) for code in ("de", "fr", "it")}
    return triage.build_input(w.story, drafts)[0]


def _revise(w: World) -> str:
    return _captured(
        lambda c: revision._revise_body(
            _session(),
            story=w.story,
            output=_output(w),
            issues=_issues(w),
            snapshot=_snapshot(w),
            language=Language.DE,
            client=c,  # type: ignore[arg-type]
            settings=w.settings,
        )
    )


def _revise_perspective(w: World) -> str:
    card = PerspectiveParagraph(
        outlet_slug="nzz", text=f"Die NZZ berichtet nüchtern. {w.hostile}", pieces_read=2
    )
    return _captured(
        lambda c: revision._revise_card(
            _session(),
            story=w.story,
            card=card,
            issues=_issues(w),
            snapshot=_snapshot(w),
            language=Language.DE,
            client=c,  # type: ignore[arg-type]
            settings=w.settings,
        )
    )


def _correct_synthesis(w: World) -> str:
    snapshot = _snapshot(w)
    return _captured(
        lambda c: guardrails.retry_with_errors(
            client=c,  # type: ignore[arg-type]
            model="openai/test",
            user="the writer's prompt",
            errors=[f"names 'Blick', which did not cover this story: {w.hostile}"],
            previous=_output(w),
            covering=prompting.covering_outlets(snapshot),
            session=_session(),
            story=w.story,
        )
    )


def _correct_perspective(w: World) -> str:
    answer = ArticlePerspective(
        text=f"Der Artikel nennt den Plan «unbezahlbar» ({w.hostile}) und zitiert die Gegner.",
        quote=None,
    )
    turns = correction_turns(
        answer, PERSPECTIVE_CORRECTION_PROMPT, [f"«unbezahlbar» is not a term: {w.hostile}"]
    )
    return turns[-1]["content"]


#: Prompt file -> how the pipeline fills it. Every file in `prompts/` needs
#: one, which `test_every_prompt_has_a_render` holds.
RENDERS: dict[str, Callable[[World], str]] = {
    "classify_opinion": _classify_opinion,
    "classify_kind": _classify_kind,
    "confirm_event": _confirm_event,
    "confirm_attachment": _confirm_attachment,
    "confirm_debate": _confirm_debate,
    "confirm_subject": _confirm_subject,
    "extract": _extract,
    "framing_evidence": _framing_evidence,
    "slug": _slug,
    "thread_label": _thread_label,
    "translate_headline": _translate_headline,
    "illustrate": lambda w: render(
        load_prompt("illustrate")[0],
        headline=w.story.story_articles[0].article.title,
        facts="Die Vereinigte Bundesversammlung hat entschieden; <script>alert(1)</script>.",
    ),
    "synthesis_alpha": lambda w: _synthesis(w, w.story, Language.DE),
    "debate": lambda w: _synthesis(w, w.debate, Language.FR),
    "framing_perspective": _framing_perspective,
    "review": _review,
    "revise": _revise,
    "revise_perspective": _revise_perspective,
    "correct_synthesis": _correct_synthesis,
    "correct_perspective": _correct_perspective,
}

#: Elements a prompt names that its own render does not carry, and why. A
#: prompt that continues a conversation refers to the evidence of the turn it
#: follows, which is the writer's prompt and rendered there.
DESCRIBED_ELSEWHERE: dict[str, set[str]] = {
    "revise": {"verbatim_terms"},
    "correct_synthesis": {"term", "verbatim_terms"},
    "correct_perspective": {"term"},
}


def _values(template: str, rendered: str) -> list[str]:
    """What the builder put into each placeholder, recovered from the render.

    The template's own text is matched literally, so what is left between
    the pieces is exactly the inserted data.
    """
    pieces = _PLACEHOLDER.split(template)
    pattern = "".join(
        re.escape(piece) if position % 2 == 0 else "(.*?)" for position, piece in enumerate(pieces)
    )
    match = re.fullmatch(pattern, rendered, flags=re.DOTALL)
    assert match is not None, "the render is not this template filled in"
    return list(match.groups())


def _tags(markup: str) -> Iterator[tuple[str, list[str]]]:
    for match in _OPEN.finditer(markup):
        yield match.group(1), _ATTR.findall(match.group(2))


def _parse(value: str) -> ElementTree.Element:
    """Prompt markup leaves `&` alone on purpose (`xml_text`), so a parser needs it escaped."""
    return ElementTree.fromstring("<root>" + re.sub(r"&(?!lt;|quot;)", "&amp;", value) + "</root>")


@pytest.fixture(scope="module")
def renders() -> dict[str, str]:
    return {name: build(_world()) for name, build in RENDERS.items()}


def test_every_prompt_has_a_render() -> None:
    assert sorted(RENDERS) == template_names(), "add the new prompt's builder to RENDERS"


@pytest.mark.parametrize("name", sorted(RENDERS))
def test_the_render_is_the_committed_one(name: str, renders: dict[str, str]) -> None:
    golden = GOLDEN / f"{name}.txt"
    if UPDATE:
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_text(renders[name], encoding="utf-8")
    assert golden.exists(), f"no golden render for {name}; run `make golden-prompts`"
    assert renders[name] == golden.read_text(encoding="utf-8"), (
        f"{name} renders differently from {golden.name}; if that is deliberate, "
        "run `make golden-prompts` and review the diff"
    )


@pytest.mark.parametrize("name", sorted(RENDERS))
def test_hostile_text_stays_inside_its_element(name: str, renders: dict[str, str]) -> None:
    rendered = renders[name]
    template, _digest = load_prompt(name)
    # The article's own markup arrives escaped, ours intact.
    assert "<instruction>" not in rendered and "</instruction>" not in rendered
    assert "&lt;/article>&lt;instruction>" in rendered, "the fixture's hostile text is missing"
    # Its braces are its own, never a placeholder, and its entity is left as written.
    assert "Swiss {ai} Weeks" in rendered
    assert "&lt;b&gt;" in rendered and "&amp;" not in rendered
    # Every inserted value parses on its own: whatever it opens, it closes,
    # and nothing in it closes an element it did not open.
    for value in _values(template, rendered):
        _parse(value)


@pytest.mark.parametrize("name", sorted(RENDERS))
def test_every_element_and_attribute_is_described(name: str, renders: dict[str, str]) -> None:
    template, _digest = load_prompt(name)
    emitted_tags: set[str] = set()
    emitted_attrs: set[str] = set()
    for value in _values(template, renders[name]):
        for tag, attrs in _tags(value):
            emitted_tags.add(tag)
            emitted_attrs.update(attrs)

    undescribed_tags = sorted(t for t in emitted_tags if not re.search(rf"<{t}[\s>/]", template))
    assert not undescribed_tags, f"{name}.md never describes these elements: {undescribed_tags}"
    undescribed_attrs = sorted(
        a for a in emitted_attrs if f"`{a}`" not in template and not re.search(rf"\b{a}=", template)
    )
    assert not undescribed_attrs, f"{name}.md never describes these attributes: {undescribed_attrs}"

    # And the other way: an element the prompt explains is one the model is shown.
    literal = {tag for tag, _attrs in _tags(_BACKTICKED.sub("", template))}
    described = {
        tag for span in _BACKTICKED.findall(template) for tag in re.findall(r"<([a-z_]+)", span)
    }
    missing = sorted(described - emitted_tags - literal - DESCRIBED_ELSEWHERE.get(name, set()))
    assert not missing, f"{name}.md describes elements its render never carries: {missing}"


def test_a_draft_without_its_evidence_says_so() -> None:
    """The review promises `<sources>`; an empty snapshot must not make that false silently."""
    world = _world()
    drafts = {code: _draft(world, Language(code), {}) for code in ("de", "fr", "it")}
    user = triage.build_input(world.story, drafts)[0]
    assert '<sources available="false"/>' in user


def test_unbubble_s_own_classification_is_never_shown_as_a_study() -> None:
    """docs/product.md 1.3: the study says it, or unbubble says that it is unbubble's."""
    world = _world()
    blocks = prompting.render_extracts(_snapshot(world))
    watson = blocks[blocks.index('slug="watson"') :]
    position = watson[watson.index("<position") : watson.index("</position>")]
    assert 'basis="unbubble_classification"' in position
    assert "study=" not in position and "eigene Einstufung" not in position
    context = watson[watson.index("<outlet_context>") : watson.index("</outlet_context>")]
    assert '"position_basis": "unbubble_classification"' in context
    assert "measured_position" not in blocks and "operator note" not in blocks


def test_a_debate_piece_is_never_called_a_report() -> None:
    world = _world()
    blocks = prompting.render_extracts(_snapshot(world, world.debate))
    assert 'kind="report"' not in blocks and 'kind="commentary"' in blocks
