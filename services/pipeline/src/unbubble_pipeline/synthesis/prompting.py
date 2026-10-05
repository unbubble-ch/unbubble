"""What Stage 2 shows the model: the frozen input snapshot and its rendering.

Two things live here, and keeping them together is the point. `build_input`
decides which evidence a story contributes -- extracts rather than article
text, so retention can purge full text while syntheses stay reproducible
(docs/ARCHITECTURE.md 6) -- and the render functions turn that snapshot into the exact
prose the prompt carries. A change to one without the other is how a synthesis
ends up asserting something its own evidence contradicts.

`coverage_breakdown` is the clearest case: it returns both the lines the model
reads and the set the mechanical guardrail checks the answer against, so the
prompt and the check agree by construction (docs/ARCHITECTURE.md 7.3).
"""

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from unbubble_core.config import Settings
from unbubble_core.enums import (
    AnalysisScope,
    Language,
    RatingDimension,
    StoryKind,
    StoryStatus,
    SynthesisStatus,
)
from unbubble_core.follow_ups import reported_at
from unbubble_core.llm.guardrails.terms import term_key
from unbubble_core.llm.prompts import Xml, xml_element, xml_join
from unbubble_core.models import Outlet, Story, StoryThreadMember, Synthesis
from unbubble_core.ratings import bucket_of, is_editorial
from unbubble_core.sources import is_confirmed_commentary, mastheads_by_language
from unbubble_pipeline.synthesis.framing_inputs import OWNER_KEYS, profile_for, stable

log = structlog.get_logger(__name__)

LANGUAGE_NAMES = {Language.DE: "Deutsch", Language.FR: "français", Language.IT: "italiano"}

#: The three language regions, named in all three output languages at once for
#: the reason `BUCKET_LABELS` is: a model given only the German name has to
#: translate it for two calls in three, and "Deutschschweiz" surfaced
#: untranslated in French text.
REGION_NAMES = {
    "de": "Deutschschweiz / Suisse alémanique / Svizzera tedesca",
    "fr": "Romandie / Suisse romande / Svizzera romanda",
    "it": "italienischsprachige Schweiz / Suisse italienne / Svizzera italiana",
}

#: How a measured position is named to the model, so it can group outlets by
#: it in prose without inventing a label of its own.
#: The measured side, written out in all three output languages at once.
#:
#: It used to be German only, and the synthesis is written in German, French or
#: Italian -- so for two runs in three the model had to translate the label
#: before using it, and translation is where it broke. The guardrail caught the
#: results: `Corriere del Ticino centro` for an outlet classified *right*,
#: `SRF News destra` for one classified *centre*, `NZZ Mitte` for a measured
#: right. 24 stories exhausted their retries on that alone and published with no
#: synthesis at all.
#:
#: Giving all three spellings costs a few tokens and removes the step that
#: failed. Same reasoning as dropping the raw score from this line: do not ask
#: the model to derive something it can be told.
BUCKET_LABELS = {
    "left": "links / gauche / sinistra",
    "centre": "Mitte / centre / centro",
    "right": "rechts / droite / destra",
}
REGION_LABELS = REGION_NAMES
UNRATED_LABEL = "nicht eingestuft / non classé / non classificato"

#: Who placed an outlet on its side, as the `basis` the prompts are told about.
#: The difference is the one docs/product.md 1.3 turns on: a study measured
#: one, unbubble classified the other, and a text that calls the second
#: "measured" says in our voice what no study said.
MEASURED = "measured"
CLASSIFIED = "unbubble_classification"
UNRATED = "unrated"


def build_input(story: Story, settings: Settings) -> tuple[dict[str, Any], dict[str, str]] | None:
    """The frozen input snapshot, plus per-outlet source text for validation.

    Extracts rather than article text, so retention can purge full text while
    syntheses stay reproducible (docs/ARCHITECTURE.md 6).
    """
    per_outlet: dict[str, list[dict[str, Any]]] = {}
    # Commentary is a perspective, not a second-class citizen.
    #
    # It used to be excluded here, and the result was a synthesis blind to a
    # third of its own page: the Neutralitätsinitiative story showed Watson, SRF
    # and Corriere del Ticino as commentary cards while "Was auffällt" discussed
    # NZZ and Weltwoche alone, because those were the only two Stage 2 could
    # see. For a product whose subject is *how newsrooms frame things*, an
    # argument about the story is at least as revealing as another report of the
    # event -- and docs/ARCHITECTURE.md 4.4 records that event clustering structurally
    # cannot hold such pieces, which is why `story_commentary` exists at all.
    # Excluding them from the synthesis meant the outlets that write mostly
    # commentary -- the measured poles, the ones the feature was built for --
    # were the least likely to be discussed.
    #
    # What does *not* change is the counting. `story_articles` still drives the
    # gate and the "7 Artikel, 3 Redaktionen" transparency figure, because those
    # answer "how many newsrooms reported this event" and a commentary did not.
    # The entry carries `is_commentary` so the prompt can say so plainly rather
    # than presenting an argument as a report.
    #
    # A debate holds opinion pieces and nothing else (docs/decisions/0012), so
    # its members are argued positions, not reports of an event; calling them
    # reports put «Der Bericht» on cards about commentaries.
    debate = story.kind == StoryKind.DEBATE
    members = [(m.article, debate) for m in story.story_articles]
    members += [
        (link.article, True) for link in story.commentary if is_confirmed_commentary(link.article)
    ]
    for article, is_commentary in members:
        if not article.extraction:
            continue
        # Syndicated copies add nothing to a comparison of newsrooms.
        if article.syndication_group_id and not article.is_syndication_primary:
            continue
        per_outlet.setdefault(article.outlet.slug, []).append(
            {
                "is_commentary": is_commentary,
                "outlet_name": article.outlet.name,
                "newsroom": article.outlet.newsroom.name,
                "language": article.language.value,
                # The measured bucket, spelled out so the prompt can write
                # "rechts eingestufte Medien wie X" without having to work it
                # out from a raw score and a threshold it cannot see.
                "lean_bucket": bucket_of(article.outlet, settings),
                "title": article.title,
                # Not rendered: it decides which pieces a capped card reads.
                "published_at": (
                    article.published_at.isoformat() if article.published_at else None
                ),
                "extraction": article.extraction,
                "profile": profile_for(article.outlet),
                "ratings": [
                    {
                        "dimension": rating.dimension.value,
                        "value": rating.value,
                        "scale": rating.scale,
                        "basis": CLASSIFIED if is_editorial(rating) else MEASURED,
                        "citation": rating.source_citation,
                    }
                    for rating in article.outlet.ratings
                    if rating.dimension == RatingDimension.LEFT_RIGHT
                ],
            }
        )
    # One outlet is enough *only* when the story genuinely has one member.
    #
    # This guard was the reason the whole single-article feature never reached a
    # page. The gate promotes a unique perspective at a floor of one newsroom and
    # the front page has a section built to show them, but Stage 2 refused every
    # one of them with "fewer than two outlets" -- so they were clustered,
    # selected, reranked, gated and then never synthesised, never approvable, and
    # both sections that display them were permanently empty.
    #
    # Nothing downstream actually needed two: `validate_synthesis` already gates
    # its "name at least two newsrooms" rule on there being two to name, and
    # `coverage_breakdown` reporting two regions with zero coverage is not a
    # degenerate case for a single-source story -- it is the most interesting
    # thing such a page can say.
    #
    # The distinction that matters is *deliberate* against *incomplete*: a
    # five-article story whose other four extractions failed must still be
    # refused, because writing it up as one newsroom's view would misdescribe it.
    #
    # `deliberate` is counted *after* syndication collapse, not before, and that
    # distinction stranded eight stories permanently. Each paired an RTS article
    # with a Le Temps one that syndication detection had marked a non-primary
    # copy -- both running the same agency wire. The loop above correctly drops
    # the copy, leaving one outlet; the old check then compared that against a
    # raw member count of two, decided the story was `incomplete` rather than
    # single-source, and returned None. Every run picked them first (they were
    # the only stories never attempted), skipped all of them, wrote no row, and
    # so never recorded an attempt -- an unbreakable loop that also stalled the
    # backfill behind it.
    #
    # Collapsing syndication is a *deliberate* reduction: after it the story
    # genuinely has one independent voice, which is exactly the case the
    # single-source path exists for. A failed extraction is not, which is why
    # the count below is of members that survived syndication rather than of
    # members that produced an extract.
    eligible = [
        membership
        for membership in story.story_articles
        if not (
            membership.article.syndication_group_id
            and not membership.article.is_syndication_primary
        )
    ]
    deliberate = len(eligible) == 1
    if not per_outlet:
        # Not "too few outlets": *no extraction at all*. A prerequisite failure,
        # and it was being logged under the other reason.
        log.warning("synthesis.skipped", story=story.slug, reason="no member has an extraction")
        return None
    if len(per_outlet) < 2 and not deliberate:
        log.info("synthesis.skipped", story=story.slug, reason="fewer than two extracted outlets")
        return None

    # Quote validation runs against verbatim material *only*: an outlet's
    # notable_quote. key_claims are Stage 1's own paraphrase, so presenting one
    # inside quotation marks attributes wording to a newsroom that it never
    # wrote. The model was doing exactly that -- condensing claims into
    # plausible-looking quotes -- and a laxer check would have let it through.
    # Every outlet keeps a key, empty when it has nothing quotable, so a quote
    # attributed to it fails rather than silently passing.
    quotable: dict[str, str] = {}
    for slug, entries in per_outlet.items():
        quotes = [
            str(entry["extraction"]["notable_quote"])
            for entry in entries
            if entry["extraction"].get("notable_quote")
        ]
        quotable[slug] = " \n ".join(quotes)

    snapshot: dict[str, Any] = {"story_slug": story.slug, "outlets": per_outlet}
    steps = earlier_steps(story)
    if steps:
        snapshot["earlier_steps"] = steps
    return snapshot, quotable


#: Earlier stories of the subject the writer is shown, newest first. The
#: newest steps are the ones a new headline is read beside on the page.
MAX_EARLIER_STEPS = 4


def earlier_steps(story: Story) -> dict[str, list[dict[str, str | None]]]:
    """The published headlines of the subject's earlier stories, per language.

    Every article on a later step recaps the first one, so a writer naming
    the story from its articles named the first step again: on 2026-10-05 the
    story of the Flydubai co-pilot having planned the attack was headed
    «Angriff im Cockpit eines Flydubai-Flugs nach Tel Aviv», like the attack
    itself two days before, and the subject block showed them side by side.
    Shown the earlier headlines, the writer can name what is new
    (docs/decisions/0032).

    Each language gets its own published headlines (rule 5). Empty for a
    story in no subject, or the first of one.
    """
    session = object_session(story)
    if session is None:
        return {}
    thread = session.scalar(
        select(StoryThreadMember.thread_id).where(StoryThreadMember.story_id == story.id)
    )
    if thread is None:
        return {}
    earlier = list(
        session.scalars(
            select(Story.id)
            .join(StoryThreadMember, StoryThreadMember.story_id == Story.id)
            .where(
                StoryThreadMember.thread_id == thread,
                Story.id != story.id,
                Story.status == StoryStatus.PUBLISHED,
                Story.created_at < story.created_at,
            )
            .order_by(Story.created_at.desc())
            .limit(MAX_EARLIER_STEPS)
        )
    )
    if not earlier:
        return {}
    dates = reported_at(session, earlier)
    headlines: dict[tuple[Any, str], str] = {
        (story_id, language.value): headline
        for story_id, language, headline in session.execute(
            select(Synthesis.story_id, Synthesis.language, Synthesis.headline)
            .join(Story, Story.id == Synthesis.story_id)
            .where(
                Synthesis.story_id.in_(earlier),
                Synthesis.status == SynthesisStatus.PUBLISHED,
                Synthesis.release_id == Story.published_release_id,
            )
        )
    }
    steps: dict[str, list[dict[str, str | None]]] = {}
    for language in Language:
        listed = [
            {
                "headline": headlines[(story_id, language.value)],
                "reported_at": dates[story_id].date().isoformat() if story_id in dates else None,
            }
            for story_id in earlier
            if (story_id, language.value) in headlines
        ]
        if listed:
            steps[language.value] = listed
    return steps


def earlier_headlines(snapshot: dict[str, Any]) -> dict[str, list[str]]:
    """Language code -> the earlier steps' headlines, for the headline check."""
    return {
        language: [step["headline"] for step in steps]
        for language, steps in (snapshot.get("earlier_steps") or {}).items()
    }


def render_earlier_steps(snapshot: dict[str, Any], language: Language) -> Xml:
    """`<earlier_steps>` in the writer's language, empty when there are none."""
    steps = (snapshot.get("earlier_steps") or {}).get(language.value, [])
    return xml_element(
        "earlier_steps",
        xml_join(xml_element("step", s["headline"], date=s.get("reported_at")) for s in steps),
    )


def render_extracts(snapshot: dict[str, Any]) -> Xml:
    """Every article's block inside one `<sources>` element, numbered, grouped by newsroom.

    The index is for the model's bookkeeping only; the slug is what every
    output field refers back to.

    One `<newsroom>` per masthead, saying how many reports and how many
    commentary pieces it holds (docs/decisions/0030). Listed flat, a newsroom
    with six reports and a commentary was seven blocks among many, and nothing
    told the writer they were one newsroom's coverage, which the insight has
    to describe as a whole or by the piece it means. The blocks inside are
    unchanged, so every check keyed on a slug reads them as before, and a
    snapshot frozen by older code renders the same way for the reviewer.
    """
    groups: list[Xml] = []
    index = 0
    for slug, entries in snapshot["outlets"].items():
        blocks = []
        for entry in entries:
            index += 1
            blocks.append(extract_block(slug, entry, index=index))
        commentaries = sum(1 for entry in entries if entry.get("is_commentary"))
        first = entries[0] if entries else {}
        groups.append(
            xml_element(
                "newsroom",
                xml_join(blocks, "\n\n"),
                name=first.get("newsroom") or first.get("outlet_name") or slug,
                outlet=first.get("outlet_name") or slug,
                slug=slug,
                reports=len(entries) - commentaries,
                commentaries=commentaries,
            )
        )
    return xml_element("sources", xml_join(groups, "\n\n"))


def _lines(tag: str, items: list[Any], child: str) -> Xml:
    return xml_element(tag, xml_join(xml_element(child, str(item)) for item in items))


def position_basis(entry: dict[str, Any]) -> str:
    """Who placed this outlet on its side: a study, unbubble, or nobody.

    Read from the rating the snapshot froze. A snapshot frozen before the
    basis was recorded still carries the value, and unbubble's own
    classification is the rating without one (`ratings.is_editorial`).
    """
    ratings = entry.get("ratings") or []
    if not ratings:
        return UNRATED
    rating = ratings[0]
    if "basis" in rating:
        return str(rating["basis"])
    return CLASSIFIED if rating.get("value") is None else MEASURED


def outlet_context(entry: dict[str, Any]) -> str:
    """The newsroom's context as the writer reads it: name, position, ownership.

    Only what the prompts describe. The profile used to be dumped whole, and
    it carried every rating's citation with the operator's note on how the
    rating was reached, and an English `measured_position` that called
    unbubble's own classification a measurement. The position comes from the
    same rating `<position>` is rendered from, so the two cannot disagree.
    """
    profile = entry.get("profile") or {}
    basis = position_basis(entry)
    ratings = entry.get("ratings") or []
    study = ((ratings[0].get("citation") or {}).get("study")) if ratings else None
    # `ownership` is the key snapshots frozen before this function used.
    owner = profile.get("owner", profile.get("ownership"))
    if isinstance(owner, dict) and "status" not in owner:
        owner = {key: owner[key] for key in OWNER_KEYS if owner.get(key)}
    else:
        owner = None
    context: dict[str, Any] = {
        "outlet": entry.get("outlet_name") or profile.get("outlet"),
        "position": entry.get("lean_bucket") if basis != UNRATED else None,
        "position_basis": basis,
        "position_source": study if basis == MEASURED else None,
        "owner": owner or "not sourced",
    }
    return stable({key: value for key, value in context.items() if value is not None})


def extract_block(slug: str, entry: dict[str, Any], *, index: int | None = None) -> Xml:
    """One article's `<source>` element, as the model sees it.

    What is ours and what is the newsroom's is carried by the markup, not by
    prose around it: attributes are our metadata, element text is either the
    newsroom's own words (`headline`, `term`, `quotable_sentence`) or Stage 1's
    paraphrase of them, and all of it is escaped so no article can close a tag.
    """
    extraction = entry["extraction"]
    # `.get` throughout: the reviewer renders snapshots frozen by older code.
    ratings = entry.get("ratings") or []
    rated = bool(ratings)
    bucket = entry.get("lean_bucket") if rated else None
    citation = (ratings[0].get("citation") or {}) if rated else {}
    # The resolved label and the study, and deliberately **no number**.
    #
    # The raw score used to sit right beside the label, and the model preferred
    # it: told `Mitte` for outlets at 0, -2 and -6, it wrote "die als links
    # gemessenen Redaktionen wie SRF und RTS sowie die Romandie-Le Temps" --
    # deriving a side from the sign of a number instead of reading the word
    # next to it. Nothing downstream needs the figure: the prose is supposed to
    # say "rechts eingestufte", never "+56", and the page carries the exact
    # value with its citation in the badge tooltip.
    basis = position_basis(entry)
    if rated:
        label = BUCKET_LABELS.get(bucket or "", UNRATED_LABEL)
        # Spelled as a prohibition as well as a fact, because the failure was
        # never ignorance of the label -- it was a paragraph that grouped this
        # newsroom with the wrong side two hundred tokens later.
        rule = f"Never place this newsroom on any side other than: {label}."
        if basis == CLASSIFIED:
            # No study measured this title, and the seeds' "study" for it is
            # unbubble's own name. Shown as `study=`, it read to the model as a
            # measurement.
            rule += " No study measured it: never call this position measured."
        position = xml_element(
            "position",
            label,
            basis=basis,
            study=citation.get("study", "fög") if basis == MEASURED else None,
            rule=rule,
        )
    else:
        position = xml_element("position", UNRATED_LABEL, basis=UNRATED)

    parts = [position, xml_element("headline", entry["title"])]
    # What the analysis could read. A teaser or truncated body bounds every
    # claim about what the article leaves out, and the prompts say so once
    # rather than in every block.
    read = extraction.get("input") or {}
    parts.append(xml_element("analysis_basis", scope=read.get("scope", "unknown")))
    parts.append(xml_element("frame", extraction.get("frame") or ""))
    parts.append(xml_element("tone", extraction.get("tone") or ""))
    # Register and omissions are the evidence for two of the three axes the
    # insight has to cover -- how a newsroom argues, and what it leaves out.
    # Omitted entirely when Stage 1 has nothing, rather than rendered empty: an
    # empty `<omissions/>` reads to the model as a finding of "nothing
    # omitted", which is a different claim from "not analysed".
    if extraction.get("diction"):
        parts.append(xml_element("diction", extraction["diction"]))
    parts.append(_lines("key_claims", extraction.get("key_claims") or [], "claim"))
    if extraction.get("omissions"):
        parts.append(_lines("omissions", extraction["omissions"], "omission"))
    # The scope rides with the framing observations rather than standing on its
    # own: with no observations there is no claim whose evidence base needs
    # bounding, and a lone scope would describe an analysis never given.
    framing = extraction.get("framing")
    if framing:
        scope = str(extraction.get("framing_scope") or AnalysisScope.FULL_TEXT.value)
        limited = scope in (AnalysisScope.PUBLIC_PREVIEW.value, AnalysisScope.TRUNCATED_TEXT.value)
        parts.append(
            xml_element(
                "framing_observations",
                stable(observations(framing)),
                scope=scope,
                limited="true" if limited else "false",
            )
        )
        if framing.get("terms"):
            parts.append(verbatim_terms(framing, entry["language"]))
    if entry.get("profile"):
        parts.append(xml_element("outlet_context", outlet_context(entry)))
    quote = extraction.get("notable_quote")
    parts.append(
        xml_element("quotable_sentence", quote, language=entry["language"])
        if quote
        else xml_element("quotable_sentence", available="false")
    )
    return xml_element(
        "source",
        xml_join(parts),
        index=index,
        slug=slug,
        outlet=entry["outlet_name"],
        newsroom=entry.get("newsroom"),
        region=REGION_LABELS.get(entry["language"], entry["language"]),
        language=entry["language"],
        # Stated, not implied. A commentary is a full perspective and belongs in
        # the comparison -- but calling an argument a report would misdescribe
        # both it and the story, and the newsroom counts deliberately exclude it
        # (docs/ARCHITECTURE.md 6).
        kind="commentary" if entry.get("is_commentary") else "report",
    )


def observations(framing: dict[str, Any]) -> dict[str, Any]:
    """The framing findings without their terms, which are rendered on their own."""
    return {key: value for key, value in framing.items() if key != "terms"}


def verbatim_terms(framing: dict[str, Any], language: str) -> Xml:
    """The article's verified terms, the only words a writer may put in quotation marks.

    Carries the article's language because the writer glosses a term only when
    it differs from the output language: «belle» (schön) in German, plain
    «belle» in French.
    """
    return xml_element(
        "verbatim_terms",
        xml_join(
            xml_element("term", term["text"], voice=term.get("voice"))
            for term in framing.get("terms") or []
        ),
        language=language,
    )


def terms_of(entries: list[dict[str, Any]]) -> list[str]:
    """The verified terms of one newsroom's articles, as the model was shown them."""
    return [
        str(term["text"])
        for entry in entries
        for term in (((entry.get("extraction") or {}).get("framing") or {}).get("terms") or [])
    ]


def term_languages(snapshot: dict[str, Any]) -> dict[str, str]:
    """A term's `term_key` -> the language of the article it was copied from.

    What the gloss check needs: a term is translated for the reader exactly
    when this differs from the language the text is written in.
    """
    languages: dict[str, str] = {}
    for entries in snapshot["outlets"].values():
        for entry in entries:
            for text in terms_of([entry]):
                languages[term_key(text)] = str(entry["language"])
    return languages


def quotable_terms(snapshot: dict[str, Any]) -> dict[str, list[str]]:
    """Slug -> the words each newsroom may be quoted with in the insight.

    Read off the frozen snapshot, so the check holds the answer to exactly the
    list the prompt carried, and a revision months later to the same one.
    """
    return {str(slug): terms_of(entries) for slug, entries in snapshot["outlets"].items()}


#: Most complete text basis first.
SCOPE_RANK = {
    AnalysisScope.FULL_TEXT.value: 0,
    AnalysisScope.TRUNCATED_TEXT.value: 1,
    AnalysisScope.PUBLIC_PREVIEW.value: 2,
}


def pieces_with_framing(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A newsroom's pieces that carry framing findings, in the order the card is shown them.

    Reports before commentary, the most complete text basis first, then by
    headline. The order is part of the prompt and so of the card's digest; it
    is fixed here rather than taken from the snapshot so that the same pieces
    are always the same question, whatever order the story's rows came back in.
    """
    usable = [entry for entry in entries if (entry.get("extraction") or {}).get("framing")]
    return sorted(
        usable,
        key=lambda entry: (
            bool(entry.get("is_commentary")),
            SCOPE_RANK.get(str(entry["extraction"].get("framing_scope")), 3),
            str(entry.get("title") or ""),
        ),
    )


def pieces_for_card(entries: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """The pieces a newsroom's card is written from: at most ``limit`` with findings.

    Commentary first, newest first, because a newsroom argues in few pieces
    and reports in many, and its argued position is what a reader cannot get
    from another newsroom. The rest of the budget goes to the reports with the
    fullest text basis, newest first. Order of the result is
    `pieces_with_framing`'s, so the same selection is always the same prompt.
    A snapshot frozen before `published_at` existed sorts its pieces as
    undated, which keeps the choice stable rather than right.
    """
    usable = pieces_with_framing(entries)
    newest_first = sorted(usable, key=lambda e: str(e.get("published_at") or ""), reverse=True)
    commentary = [e for e in newest_first if e.get("is_commentary")][:limit]
    reports = sorted(
        (e for e in newest_first if not e.get("is_commentary")),
        key=lambda e: SCOPE_RANK.get(str(e["extraction"].get("framing_scope")), 3),
    )
    chosen = commentary + reports[: limit - len(commentary)]
    return [e for e in usable if any(e is c for c in chosen)]


def coverage_breakdown(story: Story) -> tuple[Xml, set[str]]:
    """A per-region newsroom breakdown, and which regions genuinely have one.

    Spelled out explicitly rather than left for the model to infer from the
    per-outlet blocks below, because leaving it implicit is what produced a
    blind-spots section claiming "keine Berichterstattung aus der Romandie"
    while RTS Info's block sat a few hundred tokens above it. The returned set
    is also what the mechanical guardrail checks the output against
    (docs/ARCHITECTURE.md 7.3), so the prompt and the check agree by construction.

    **Commentary counts here too, and leaving it out reproduced the original
    bug one layer down.** With commentary excluded, a synthesis wrote "keine der
    beiden Sprachregionen Romandie oder italienischsprachige Schweiz ist
    vertreten" for a story whose sidebar showed `1/2 Svizzera italiana` --
    Corriere del Ticino had commented on it. Both halves were right about their
    own set and the page contradicted itself in front of the reader, which is
    exactly the failure that made commentary first-class in the first place.
    The blocks below label a commentary as one, so the model can still say a
    region only commented rather than reported.
    """
    articles = [membership.article for membership in story.story_articles]
    articles += [link.article for link in story.commentary if is_confirmed_commentary(link.article)]
    # One rule with the API's region map (`unbubble_core.sources`): a newsroom
    # counts in every language it published in, so a second masthead in
    # another language cannot vanish behind the group's representative. It is
    # named by its mastheads, the names the text may write, and counted once.
    by_region = mastheads_by_language(articles)

    lines = []
    for code, name in REGION_LABELS.items():
        newsrooms = sorted(" / ".join(sorted(names)) for names in by_region.get(code, {}).values())
        lines.append(
            xml_element(
                "region",
                ", ".join(newsrooms),
                code=code,
                name=name,
                newsrooms=len(newsrooms),
            )
        )
    covered = {code for code, newsrooms in by_region.items() if newsrooms}
    return xml_join(lines), covered


def coverage_summary(story: Story) -> tuple[Xml, set[str]]:
    """The coverage paragraph the prompt carries, and the regions it names.

    The instruction travels with the breakdown rather than living in the prompt
    file, because it is only true of the lines directly above it: "say a region
    is missing only if it is listed with no newsroom" is unreadable without the
    listing, and the set returned here is what the guardrail then holds the
    answer to.
    """
    region_lines, covered_languages = coverage_breakdown(story)
    summary = xml_element(
        "coverage",
        region_lines,
        articles=story.article_count,
        newsrooms=story.newsroom_count,
        syndication="collapsed",
        # No quotation marks in here: an attribute escapes them, and the
        # model was shown `newsrooms=&quot;0&quot;` as the condition to test.
        rule=(
            "Call a language region a blind spot only when its region element has a "
            "newsrooms count of 0. For a region with one newsroom or more, write at most that "
            "its coverage is thin or comes from one newsroom, never that it did not report."
        ),
    )
    return summary, covered_languages


def covering_outlets(snapshot: dict[str, Any]) -> dict[str, str]:
    """Slug -> display name for the outlets that did cover this story.

    What the insight must name. Keyed by slug so the check counts distinct
    newsrooms rather than distinct spellings, and carries the same display
    strings the model sees in the extract block headers.
    """
    return {
        str(slug): str(entries[0]["outlet_name"])
        for slug, entries in snapshot["outlets"].items()
        if entries
    }


def outlet_leans(snapshot: dict[str, Any]) -> dict[str, str | None]:
    """Slug -> measured bucket, so a lean *claim* can be checked against it.

    Checking that a named outlet exists catches an invented newsroom but not a
    real one put on the wrong side, which is the failure this feeds. Language
    independent, so one story builds it once for all three calls.
    """
    return {
        str(slug): entries[0].get("lean_bucket")
        for slug, entries in snapshot["outlets"].items()
        if entries
    }


def foreign_outlet_names(session: Session, present: set[str]) -> list[str]:
    """Outlets that exist but did not cover this story.

    Naming one of these in the prose is a false statement about a newsroom, and
    checking only the structured slug fields does not catch it.
    """
    return [
        name
        for name, slug in session.execute(select(Outlet.name, Outlet.slug))
        if slug not in present
    ]
