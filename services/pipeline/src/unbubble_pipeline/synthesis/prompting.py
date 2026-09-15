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
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import AnalysisScope, Language, RatingDimension
from unbubble_core.models import Outlet, Story
from unbubble_core.ratings import bucket_of
from unbubble_core.sources import is_confirmed_commentary, newsrooms_by_language
from unbubble_pipeline.synthesis.framing_inputs import profile_for, stable

log = structlog.get_logger(__name__)

LANGUAGE_NAMES = {Language.DE: "Deutsch", Language.FR: "français", Language.IT: "italiano"}

REGION_NAMES = {"de": "Deutschschweiz", "fr": "Romandie", "it": "italienischsprachige Schweiz"}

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
    members = [(m.article, False) for m in story.story_articles]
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
                "extraction": article.extraction,
                "profile": profile_for(article.outlet, settings),
                "ratings": [
                    {
                        "dimension": rating.dimension.value,
                        "value": rating.value,
                        "scale": rating.scale,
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

    return {"story_slug": story.slug, "outlets": per_outlet}, quotable


def render_extracts(snapshot: dict[str, Any]) -> str:
    return "\n\n".join(
        extract_block(slug, entry)
        for slug, entries in snapshot["outlets"].items()
        for entry in entries
    )


def extract_block(slug: str, entry: dict[str, Any]) -> str:
    """One article's block, as the model sees it.

    Split out of `render_extracts` so a single article can be rendered on its
    own: the per-newsroom paragraphs are now generated one call per article,
    and that call must see exactly one of these and nothing else.
    """
    extraction = entry["extraction"]
    rating = ""
    if entry["ratings"]:
        first = entry["ratings"][0]
        citation = first.get("citation") or {}
        bucket = BUCKET_LABELS.get(entry.get("lean_bucket") or "", "nicht eingestuft")
        # The resolved label and the study, and deliberately **no number**.
        #
        # The raw score used to sit right here beside the label, and the model
        # preferred it: told `Einstufung: Mitte` for outlets at 0, -2 and -6, it
        # wrote "die als links gemessenen Redaktionen wie SRF und RTS sowie die
        # Romandie-Le Temps" -- deriving a side from the sign of a number instead
        # of reading the word next to it. Nothing downstream needs the figure:
        # the prose is supposed to say "rechts eingestufte", never "+56", and the
        # page carries the exact value with its citation in the badge tooltip.
        # Removing it removes the temptation rather than policing it afterwards.
        rating = (
            f"\nEinstufung: {bucket} ({citation.get('study', 'fög')})"
            # Spelled as a prohibition as well as a fact, because the failure
            # was never ignorance of the label -- it was a paragraph that
            # grouped this newsroom with the wrong side two hundred tokens
            # later.
            f"\nDiese Redaktion NIE einer anderen Seite zuordnen als: {bucket}"
        )
    else:
        rating = "\nEinstufung: nicht eingestuft (von der Studie nicht gemessen)"
    region = REGION_LABELS.get(entry["language"], entry["language"])
    quote = extraction.get("notable_quote")
    quotable_line = (
        f"\nZitierfaehig (woertlich, nur dieser Satz): {quote}"
        if quote
        else "\nZitierfaehig: nichts - diese Redaktion darf nicht zitiert werden"
    )
    # Register and omissions are the evidence for two of the three
    # axes the insight has to cover -- how a newsroom argues, and what
    # it leaves out. Omitted from the block entirely when Stage 1 has
    # nothing, rather than printed empty: a blank "Auslassungen:" line
    # reads to the model as a finding of "nothing omitted", which is a
    # different claim from "not analysed".
    diction = extraction.get("diction")
    diction_line = f"\nSprachlicher Duktus: {diction}" if diction else ""
    omissions = extraction.get("omissions") or []
    omissions_line = (
        "\nAuslassungen:\n" + "\n".join(f"- {item}" for item in omissions) if omissions else ""
    )
    # Stated, not implied. A commentary is a full perspective and belongs in the
    # comparison -- but calling an argument a report would misdescribe both it
    # and the story, and the newsroom counts beside it deliberately exclude it
    # (docs/ARCHITECTURE.md 6). Naming the kind lets the synthesis write "X kommentiert"
    # rather than "X berichtet", which is the honest sentence in either case.
    kind = (
        "\nArt: Kommentar zum Thema (kein Bericht ueber das Ereignis; "
        "zaehlt nicht zur Redaktionszahl)"
        if entry.get("is_commentary")
        else ""
    )
    # The scope qualifier rides with the framing observations rather than
    # standing on its own: with no observations there is no claim whose
    # evidence base needs bounding, and a lone scope line would tell the model
    # about an analysis it was never given.
    framing = extraction.get("framing")
    framing_line = (
        "\nFraming observations (inferences, not quotations): " + stable(framing) if framing else ""
    )
    framing_scope = str(extraction.get("framing_scope") or AnalysisScope.FULL_TEXT.value)
    scope_line = ""
    if framing:
        scope_line = "\nFraming evidence scope: " + framing_scope
        if framing_scope in (
            AnalysisScope.PUBLIC_PREVIEW.value,
            AnalysisScope.TRUNCATED_TEXT.value,
        ):
            scope_line += (
                ". LIMITED INPUT: describe only what the supplied public preview or "
                "bounded text shows; never infer what the complete article omits."
            )
    return (
        f"### {slug} — {entry['outlet_name']} "
        f"(Redaktion: {entry['newsroom']}, Sprachregion: {region}){rating}{kind}\n"
        f"Schlagzeile: {entry['title']}\n"
        f"Analysegrundlage: {extraction.get('input', {'scope': 'unknown'})}. "
        "Bei Teaser, gekuerztem oder unbekanntem Text keine Auslassungen "
        "des Gesamtartikels behaupten.\n"
        f"Frame: {extraction.get('frame')}\n"
        f"Ton: {extraction.get('tone')}"
        f"{diction_line}\n"
        f"Kernaussagen:\n"
        + "\n".join(f"- {claim}" for claim in extraction.get("key_claims") or [])
        + omissions_line
        + framing_line
        + scope_line
        + (
            "\nSourced outlet context (not evidence of article stance): " + stable(entry["profile"])
            if entry.get("profile")
            else ""
        )
        + quotable_line
    )


_SCOPE_RANK = {
    AnalysisScope.FULL_TEXT.value: 0,
    AnalysisScope.TRUNCATED_TEXT.value: 1,
    AnalysisScope.PUBLIC_PREVIEW.value: 2,
}


def representative_with_framing(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Prefer usable full text over partial text and public previews."""
    usable = [entry for entry in entries if entry["extraction"].get("framing")]
    if not usable:
        return None
    return min(
        usable,
        key=lambda entry: _SCOPE_RANK.get(str(entry["extraction"].get("framing_scope")), 3),
    )


def coverage_breakdown(story: Story) -> tuple[str, set[str]]:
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
    # another language cannot vanish behind the group's representative.
    names = {a.outlet.newsroom_id: a.outlet.newsroom.name for a in articles}
    by_region: dict[str, list[str]] = {code: [] for code in REGION_NAMES}
    for code, newsroom_ids in newsrooms_by_language(articles).items():
        by_region.setdefault(code, []).extend(names[n] for n in newsroom_ids if n in names)

    lines = []
    for code, name in REGION_NAMES.items():
        newsrooms = sorted(set(by_region.get(code, [])))
        if newsrooms:
            lines.append(f"- {name}: {len(newsrooms)} Redaktion(en) -- {', '.join(newsrooms)}")
        else:
            lines.append(f"- {name}: keine Redaktion")
    covered = {code for code, newsrooms in by_region.items() if newsrooms}
    return "\n".join(lines), covered


def coverage_summary(story: Story) -> tuple[str, set[str]]:
    """The coverage paragraph the prompt carries, and the regions it names.

    The instruction travels with the breakdown rather than living in the prompt
    file, because it is only true of the lines directly above it: "say a region
    is missing only if it is listed with no newsroom" is unreadable without the
    listing, and the set returned here is what the guardrail then holds the
    answer to.
    """
    region_lines, covered_languages = coverage_breakdown(story)
    summary = (
        f"{story.article_count} Artikel aus {story.newsroom_count} Redaktionen.\n\n"
        f"Abdeckung nach Sprachregion (Syndizierung bereits zusammengefasst):\n"
        f"{region_lines}\n\n"
        f'Nenne eine Sprachregion in "Was fehlt" nur dann als Leerstelle, wenn '
        f'sie oben mit "keine Redaktion" steht. Fuer eine Region mit '
        f'mindestens einer Redaktion darfst du hoechstens "duenn" oder '
        f'"nur eine Redaktion" schreiben, niemals "keine Berichterstattung".'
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
