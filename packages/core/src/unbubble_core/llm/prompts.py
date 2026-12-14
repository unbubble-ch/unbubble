"""Prompt files are versioned artefacts, not string literals in code.

``prompt_version`` on a synthesis row is the sha256 of the prompt file, so a
prompt change is always visible as a new version and never silently rewrites
past output.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from unbubble_core.paths import find_repo_data_root

PROMPTS_DIR_ENV = "UNBUBBLE_PROMPTS_DIR"


def _prompts_dir() -> Path:
    override = os.environ.get(PROMPTS_DIR_ENV)
    if override:
        return Path(override)
    return find_repo_data_root() / "prompts"


@lru_cache(maxsize=32)
def load_prompt(name: str) -> tuple[str, str]:
    """Return ``(template, sha256_prefix)`` for ``prompts/<name>.md``."""
    path = _prompts_dir() / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return text, digest


#: A placeholder is an identifier in braces. Deliberately wider than the
#: names the prompts use, so that `{Lang2}` in a template is a placeholder
#: `render` insists on filling rather than text it silently leaves behind. JSON
#: in the prompts is not caught: its braces wrap quoted keys.
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


class Xml(str):
    """Markup we built, which `render` and `xml_element` insert unchanged.

    Every other value is third-party text until proven otherwise and is
    escaped on the way in. The type is the proof: only `xml_element`,
    `xml_text` and `xml_join` make one, so a string reaches a prompt unescaped
    only when this module produced it. Before the type existed, every call
    site had to remember `xml_text`; one that forgot was indistinguishable
    from one that did not need to, until an article closed its own tag.
    """

    __slots__ = ()


def _insertable(value: object, *, what: str) -> str:
    """A value as it goes into a prompt: our markup unchanged, anything else escaped.

    None and collections are refused rather than rendered. `str(None)` puts
    the word "None" in front of the model as if a newsroom had written it,
    and `str([...])` a Python list; both are a caller's mistake, and a prompt
    is the wrong place to find out.
    """
    if isinstance(value, Xml):
        return value
    if value is None:
        raise ValueError(f"{what} is None; leave the element out or say it is unavailable")
    if isinstance(value, bool):
        return "true" if value else "false"
    if not isinstance(value, str | int | float):
        raise TypeError(f"{what} is a {type(value).__name__}; render it to text first")
    return str(value).replace("<", "&lt;")


def render(template: str, **values: object) -> str:
    """Minimal ``{placeholder}`` substitution -- no template engine needed.

    Values built by `xml_element` are inserted as they are; everything else
    is escaped like `xml_text`, so a call site cannot forget to.

    Both checks read the *template* only, and substitution is a single pass
    that never looks at what it inserted. Article text is a publisher's prose
    and may contain anything a newsroom writes: "Swiss {ai} Weeks" is a real
    event whose name carries braces, and scanning the filled prompt for
    leftovers read that as an unfilled placeholder. Because the check ran
    before the model call and the classifier stores no label when it raises,
    one such article was re-selected every half hour and failed the ingest run
    each time. A prompt is ours and a headline is not; only ours is validated.
    """
    unused = [key for key in values if "{" + key + "}" not in template]
    if unused:
        raise ValueError(f"render(): values with no placeholder in the template: {unused}")
    missing = sorted(set(_PLACEHOLDER.findall(template)) - set(values))
    if missing:
        raise ValueError(f"render(): placeholders left unfilled: {missing}")
    filled = {key: _insertable(value, what=f"render(): {key!r}") for key, value in values.items()}
    return _PLACEHOLDER.sub(lambda match: filled[match.group(1)], template)


def xml_text(value: object) -> Xml:
    """Third-party text made safe to sit between two of our tags.

    Every prompt wraps publisher text in named tags so the model can tell our
    instructions from a newsroom's prose, and that boundary only holds if the
    prose cannot close the tag itself: an article quoting `</article>` would
    otherwise end the data early and let what follows read as ours.

    Only `<` is escaped, because only `<` can open or close a tag. `&` is left
    alone: "M&A" and "Procter & Gamble" occur in real headlines, several
    prompts ask for text copied or translated from them, and a model shown
    `&amp;` is liable to copy the entity into a headline a reader sees. So the
    prompts are not strict XML, and nothing needs them to be; they are read by
    a model, not a parser. A literal `&lt;` in an article is the one string
    this makes ambiguous.

    `render` and `xml_element` apply this to every value that is not already
    markup, so it is needed only where escaped text is assembled by hand.
    """
    return Xml(_insertable(value, what="xml_text()"))


def xml_attr(value: object) -> str:
    """An attribute value, quoted, on one line."""
    if isinstance(value, bool):
        value = "true" if value else "false"
    if not isinstance(value, str | int | float):
        raise TypeError(f"xml_attr(): a {type(value).__name__} is not an attribute value")
    flat = " ".join(str(value).split())
    return '"' + flat.replace("<", "&lt;").replace('"', "&quot;") + '"'


def xml_element(tag: str, content: object = "", /, **attributes: object) -> Xml:
    """`<tag a="1">content</tag>`, with attributes in the order given.

    ``content`` built by `xml_element` (or `xml_join`) is nested as it is;
    anything else is escaped as third-party text. Empty content closes the
    tag on itself.

    Attributes whose value is None or empty are left out rather than rendered
    empty, because `scope=""` reads to the model as a scope called nothing.
    """
    attrs = "".join(
        f" {name}={xml_attr(value)}"
        for name, value in attributes.items()
        if value is not None and value != ""
    )
    body = _insertable(content, what=f"<{tag}> content")
    if not body:
        return Xml(f"<{tag}{attrs}/>")
    if "\n" in body:
        return Xml(f"<{tag}{attrs}>\n{body}\n</{tag}>")
    return Xml(f"<{tag}{attrs}>{body}</{tag}>")


def xml_join(parts: Iterable[Xml], separator: str = "\n") -> Xml:
    """Several elements as one fragment, still recognisable as ours.

    `"\n".join` returns a plain string, which `render` would then escape as
    though a newsroom had written it. Refusing anything that is not already
    markup keeps a stray headline from being joined in unescaped.
    """
    items = list(parts)
    for item in items:
        if not isinstance(item, Xml):
            raise TypeError(f"xml_join(): {type(item).__name__} is not markup; wrap it first")
    return Xml(separator.join(items))


def prompt_digests() -> dict[str, str]:
    """Every prompt file on disk, by its digest.

    The inverse of what a synthesis row holds. `prompt_version` records the
    sha256 of the file that produced the text, which is what makes a synthesis
    traceable to the exact wording behind it -- and what makes deleting a
    prompt file a decision rather than housekeeping, because the hash does not
    say which commit to look in.
    """
    return {
        load_prompt(path.stem)[1]: path.stem
        for path in sorted(_prompts_dir().glob("*.md"))
        if path.stem != "README"
    }


def unresolvable(stored: Iterable[str], ignore: Iterable[str] = ()) -> dict[str, list[str]]:
    """Stored prompt versions whose text is no longer on disk.

    `stored` is the `prompt_version` column. A value may name several prompts
    joined by `+`, because a synthesis is assembled from more than one call, so
    each part is resolved separately and the parts that fail are reported.

    Not every part is a prompt hash: Stage 2 also records a version for the
    rules deciding which evidence reaches the model, which is versioned in code
    because there is no file to hash. `ignore` carries those, so a caller that
    knows about them does not have to read a deliberate label as a lost prompt.
    """
    have = prompt_digests()
    known = set(ignore)
    missing: dict[str, list[str]] = {}
    for version in stored:
        gone = [
            part for part in version.split("+") if part and part not in have and part not in known
        ]
        if gone:
            missing[version] = gone
    return missing


@dataclass(frozen=True)
class PromptRole:
    """Where a prompt runs and whether a reader ever meets its output.

    The registry exists because `/ai` publishes every prompt, and a file with
    no entry would be published with no explanation of what it does. The test
    in `packages/core/tests/test_prompts.py` fails when a prompt is added
    without one, so "we show you all of them" cannot quietly become "all the
    ones somebody remembered to describe".
    """

    #: Pipeline stage, as a key the frontend translates -- not prose, because
    #: this page exists in three languages and English labels would be a
    #: fourth.
    stage: str
    #: Whether text this prompt produced reaches a reader, directly or as the
    #: input another reader-facing call is written from.
    reader_facing: bool


#: Every file in ``prompts/``. Order is the order `/ai` lists them in: the
#: reader's path through the pipeline, not the alphabet.
PROMPT_ROLES: dict[str, PromptRole] = {
    "classify_opinion": PromptRole("read", reader_facing=True),
    # Decides where an article can go (docs/decisions/0023); the kind and its
    # reason are an audit log that no reader sees.
    "classify_kind": PromptRole("read", reader_facing=False),
    # Decide which articles a story or a debate holds; their labels and
    # reasons are an audit log that no reader sees.
    "confirm_event": PromptRole("read", reader_facing=False),
    "confirm_attachment": PromptRole("read", reader_facing=False),
    "confirm_debate": PromptRole("read", reader_facing=False),
    # The closed questions a decision model answers instead of the prompts
    # above when `decisions_backend = jev`: placement only, no text a reader
    # sees.
    "jev_questions": PromptRole("read", reader_facing=False),
    "extract": PromptRole("read", reader_facing=True),
    "framing_evidence": PromptRole("read", reader_facing=False),
    "slug": PromptRole("name", reader_facing=True),
    "thread_label": PromptRole("name", reader_facing=True),
    # Which stories share a subject on the front page (docs/decisions/0032);
    # the verdict and its reason are an audit log.
    "confirm_subject": PromptRole("check", reader_facing=False),
    "translate_headline": PromptRole("translate", reader_facing=True),
    "debate": PromptRole("write", reader_facing=True),
    "framing_perspective": PromptRole("write", reader_facing=True),
    "illustrate": PromptRole("write", reader_facing=True),
    "synthesis_alpha": PromptRole("write", reader_facing=True),
    # The turn after an answer the automatic checks rejected; what it asks for
    # is what the published text may then contain.
    "correct_synthesis": PromptRole("write", reader_facing=True),
    "correct_perspective": PromptRole("write", reader_facing=True),
    "review": PromptRole("check", reader_facing=False),
    "revise": PromptRole("check", reader_facing=False),
    "revise_perspective": PromptRole("check", reader_facing=False),
}


#: Prompt files that are data for a decision model rather than templates for a
#: language model: they are read as structured questions, never rendered with
#: article text, so the template rules (escaping, placeholders, a golden
#: render) do not apply to them. They are published on `/ai` like the rest.
QUESTION_FILES = frozenset({"jev_questions"})


def template_names() -> list[str]:
    """The prompt files that are language-model templates."""
    return [name for name in prompt_names() if name not in QUESTION_FILES]


def prompt_names() -> list[str]:
    """Every prompt file on disk, README excluded."""
    return sorted(path.stem for path in _prompts_dir().glob("*.md") if path.stem != "README")
