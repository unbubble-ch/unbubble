"""Stage 1 and Stage 2 helpers, tested without a model or a database."""

import uuid
from datetime import UTC, datetime, timedelta
from xml.etree import ElementTree

import pytest

from unbubble_core.config import get_settings
from unbubble_core.enums import ArticleKind, Cadence, Language, PaywallModel
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis
from unbubble_core.models import Article, Newsroom, Outlet, Owner, Story, StoryArticle
from unbubble_pipeline.synthesis import stage2
from unbubble_pipeline.synthesis.persist import as_markdown
from unbubble_pipeline.synthesis.perspectives import PERSPECTIVE_MAX_OUTPUT_TOKENS
from unbubble_pipeline.synthesis.prompting import (
    build_input,
    coverage_breakdown,
    render_extracts,
)
from unbubble_pipeline.synthesis.selection import outgrown


def regions(lines: str) -> dict[str, tuple[str | None, str | None]]:
    """Code -> (newsroom count, names) from the rendered `<region>` elements."""
    return {
        str(region.get("code")): (region.get("newsrooms"), region.text)
        for region in ElementTree.fromstring(f"<coverage>{lines}</coverage>")
    }


def snapshot(quote: str | None = "Das ist woertlich so gesagt worden.") -> dict:
    return {
        "story_slug": "test",
        "outlets": {
            "nzz": [
                {
                    "outlet_name": "Neue Zürcher Zeitung",
                    "newsroom": "NZZ Redaktion",
                    "language": "de",
                    "lean_bucket": "right",
                    "title": "Kosten der Vorlage",
                    "extraction": {
                        "frame": "Kosten",
                        "tone": "skeptisch",
                        "key_claims": ["Die Vorlage kostet zwei Milliarden."],
                        "notable_quote": quote,
                    },
                    "ratings": [
                        {
                            "dimension": "left_right",
                            "value": 17.0,
                            "scale": "foeg_-100_100",
                            "citation": {"study": "fög", "year": "2023"},
                        }
                    ],
                }
            ]
        },
    }


def test_quotable_material_is_labelled_for_the_model() -> None:
    rendered = render_extracts(snapshot())
    quotable = ElementTree.fromstring(rendered).find(".//source/quotable_sentence")
    assert quotable is not None
    assert quotable.text == "Das ist woertlich so gesagt worden."


def test_an_outlet_with_nothing_verbatim_is_told_so() -> None:
    """Otherwise the model condenses our own paraphrased claims into
    plausible-looking quotes and attributes them to the newsroom."""
    rendered = render_extracts(snapshot(quote=None))
    quotable = ElementTree.fromstring(rendered).find(".//source/quotable_sentence")
    assert quotable is not None
    assert quotable.get("available") == "false"
    assert not quotable.text


def test_the_rating_reaches_the_model_as_a_label_and_never_as_a_number() -> None:
    """The resolved bucket and the study, with the raw score left out.

    The score used to sit beside the label and the model preferred it: told
    `Einstufung: Mitte` for outlets measured at 0, -2 and -6, it wrote "die als
    links gemessenen Redaktionen wie SRF und RTS sowie die Romandie-Le Temps" --
    deriving a side from the sign of a number rather than reading the word next
    to it. Nothing downstream needs the figure: the prose is meant to say
    "rechts eingestufte", never "+56", and the page carries the exact value and
    its citation in the badge tooltip.
    """
    rendered = render_extracts(snapshot())
    position = ElementTree.fromstring(rendered).find(".//source/position")
    assert position is not None
    assert position.text == "rechts / droite / destra"
    assert position.get("study") == "fög", "the study still travels with the label"
    assert "17.0" not in rendered, "no raw score"
    assert "foeg_-100_100" not in rendered, "and no scale, which is numbers too"


def test_perspective_output_budget_is_bounded_independently() -> None:
    """A short card must never inherit the 12k-token full-synthesis ceiling,
    and the bound sits above the validator's 900-character cap with room, so
    the recoverable error fires before the one that breaks the JSON."""
    from unbubble_core.llm.schemas import PERSPECTIVE_MAX_CHARS

    assert PERSPECTIVE_MAX_OUTPUT_TOKENS <= 1024
    assert PERSPECTIVE_MAX_OUTPUT_TOKENS >= PERSPECTIVE_MAX_CHARS / 2, (
        "German runs ~3-4 chars/token"
    )


def test_claims_are_offered_but_never_as_quotable() -> None:
    rendered = render_extracts(snapshot(quote=None))
    assert "Die Vorlage kostet zwei Milliarden." in rendered
    quotable_section = rendered.split("<quotable_sentence")[1]
    assert "zwei Milliarden" not in quotable_section


# -- markdown rendering -----------------------------------------------------


#: Real text per language: the guardrails now check that a synthesis is
#: actually written in the language it claims, so fixtures must be too.
HEADLINES = {
    Language.DE: "Parlament verabschiedet die Vorlage",
    Language.FR: "Le Parlement adopte le projet de loi",
    Language.IT: "Il Parlamento approva il progetto di legge",
}
FACTS = {
    Language.DE: "Das Parlament hat die Vorlage verabschiedet, und die Kosten sind umstritten.",
    Language.FR: "Le Parlement a adopté le projet et les coûts sont contestés par les partis.",
    Language.IT: "Il Parlamento ha approvato il progetto e i costi sono contestati dai partiti.",
}


def make(language: Language, quote: str | None = None) -> StorySynthesis:
    return StorySynthesis(
        language=language,
        headline=HEADLINES[language],
        shared_facts=FACTS[language],
        perspectives=[PerspectiveParagraph(outlet_slug="nzz", text=FACTS[language], quote=quote)],
        blind_spots=FACTS[language],
        claims=[],
    )


@pytest.mark.parametrize(
    ("language", "heading"),
    [
        (Language.DE, "## Worum es geht"),
        (Language.FR, "## De quoi il s'agit"),
        (Language.IT, "## Di cosa si tratta"),
    ],
)
def test_headings_are_in_the_output_language(language: Language, heading: str) -> None:
    rendered = as_markdown(make(language))
    # The neutral headline comes first, then the fixed sections.
    assert rendered.startswith(f"# {HEADLINES[language]}")
    assert heading in rendered


def test_section_order_is_fixed() -> None:
    """The structure is a product constraint, not a stylistic preference."""
    rendered = as_markdown(make(Language.DE))
    assert rendered.index("Worum es geht") < rendered.index("Perspektiven")
    assert rendered.index("Perspektiven") < rendered.index("Was fehlt")


def test_no_conclusion_section_is_ever_rendered() -> None:
    """unbubble renders no verdict, so there is nowhere for one to go."""
    rendered = as_markdown(make(Language.DE)).lower()
    for forbidden in ("fazit", "schluss", "conclusion", "urteil", "bewertung"):
        assert forbidden not in rendered


def test_a_quote_is_rendered_as_a_blockquote() -> None:
    rendered = as_markdown(make(Language.DE, quote="So steht es da."))
    assert "> So steht es da." in rendered


def test_absent_quote_produces_no_empty_blockquote() -> None:
    assert ">" not in as_markdown(make(Language.DE))


# -- Stage 1 ----------------------------------------------------------------


def test_teaser_stands_in_when_there_is_no_full_text() -> None:
    """Paywalled outlets must stay in the comparison rather than drop out."""
    from unbubble_core.models import Article
    from unbubble_pipeline.synthesis.stage1 import body_for

    article = Article(url="https://x.ch/a", title="Titel", teaser="Ein Teaser.")
    assert body_for(article, None) == "Ein Teaser."


def test_full_text_is_capped() -> None:
    from unbubble_core.models import Article, ArticleContent
    from unbubble_pipeline.synthesis.stage1 import MAX_BODY_CHARS, body_for

    article = Article(url="https://x.ch/a", title="Titel", teaser="t")
    content = ArticleContent(article_id=uuid.uuid4(), fulltext="x" * 50_000)
    assert len(body_for(article, content)) == MAX_BODY_CHARS


def test_extraction_waits_for_pending_retrieval() -> None:
    from unbubble_core.enums import FulltextStatus
    from unbubble_pipeline.synthesis.stage1 import needs_basic_extraction

    article = Article(title="Titel", fulltext_status=FulltextStatus.PENDING)
    assert not needs_basic_extraction(article)
    article.fulltext_status = FulltextStatus.TEASER_ONLY
    assert needs_basic_extraction(article)


def test_extraction_refreshes_when_fulltext_arrives_or_changes() -> None:
    from unbubble_core.enums import FulltextStatus
    from unbubble_core.models import ArticleContent
    from unbubble_pipeline.synthesis.stage1 import input_metadata, needs_basic_extraction

    article = Article(title="Titel", teaser="Teaser", fulltext_status=FulltextStatus.TEASER_ONLY)
    article.extraction = {"input": input_metadata(article)}
    assert not needs_basic_extraction(article)
    article.fulltext_status = FulltextStatus.FETCHED
    article.content = ArticleContent(fulltext="Complete body")
    assert needs_basic_extraction(article)
    article.extraction = {"input": input_metadata(article)}
    assert not needs_basic_extraction(article)
    article.content.fulltext += " More text"
    assert needs_basic_extraction(article)
    article.content = None
    article.fulltext_status = FulltextStatus.PURGED
    assert not needs_basic_extraction(article)


def test_legacy_extraction_refresh_and_truncation_scope() -> None:
    from unbubble_core.enums import FulltextStatus
    from unbubble_core.models import ArticleContent
    from unbubble_pipeline.synthesis.stage1 import (
        MAX_BODY_CHARS,
        input_metadata,
        needs_basic_extraction,
    )

    article = Article(title="Titel", fulltext_status=FulltextStatus.FETCHED)
    article.content = ArticleContent(fulltext="x" * (MAX_BODY_CHARS + 1))
    article.extraction = {"frame": "legacy"}
    assert needs_basic_extraction(article)
    assert input_metadata(article)["truncated"] is True


def _outlet(slug: str, *, newsroom: str, language: Language) -> Outlet:
    owner = Owner(id=uuid.uuid4(), name=f"{newsroom} AG", slug=f"{newsroom}-ag")
    desk = Newsroom(id=uuid.uuid4(), name=newsroom, slug=newsroom, owner=owner)
    return Outlet(
        id=uuid.uuid4(),
        newsroom_id=desk.id,
        newsroom=desk,
        name=slug,
        slug=slug,
        url=f"https://{slug}.example",
        language=language,
        paywall_model=PaywallModel.FREE,
        cadence=Cadence.DAILY,
    )


def _member(outlet: Outlet) -> StoryArticle:
    article = Article(
        id=uuid.uuid4(),
        outlet=outlet,
        title=f"{outlet.slug} headline",
        url=f"https://{outlet.slug}.example/{uuid.uuid4()}",
        language=outlet.language,
    )
    return StoryArticle(article=article)


def test_coverage_breakdown_names_only_regions_with_a_newsroom() -> None:
    """The prompt input and the guardrail's `covered_languages` come from the
    same computation, so they can never disagree about what "covered" means."""
    srf = _outlet("srf-news", newsroom="srf", language=Language.DE)
    rts = _outlet("rts-info", newsroom="rts", language=Language.FR)
    story_articles = [_member(srf), _member(rts)]

    class FakeStory:
        pass

    fake = FakeStory()
    fake.story_articles = story_articles  # type: ignore[attr-defined]
    fake.commentary = []  # type: ignore[attr-defined]

    lines, covered = coverage_breakdown(fake)  # type: ignore[arg-type]
    assert covered == {"de", "fr"}
    assert regions(lines)["it"] == ("0", None)
    # Named as the text may name them: by masthead, not by newsroom.
    assert regions(lines)["de"] == ("1", "srf-news")


def test_coverage_breakdown_collapses_syndication() -> None:
    """A wire story run by two mastheads of the same newsroom is one Redaktion
    in the breakdown -- otherwise the prompt tells the model there is more
    coverage than the story gate itself counted."""
    watson = _outlet("watson", newsroom="watson", language=Language.DE)
    blick = _outlet("blick", newsroom="blick", language=Language.DE)
    wire = uuid.uuid4()
    members = [_member(watson), _member(blick)]
    members[0].article.syndication_group_id = wire
    members[1].article.syndication_group_id = wire
    members[1].article.is_syndication_primary = False

    class FakeStory:
        pass

    fake = FakeStory()
    fake.story_articles = members  # type: ignore[attr-defined]
    fake.commentary = []  # type: ignore[attr-defined]

    lines, covered = coverage_breakdown(fake)  # type: ignore[arg-type]
    assert covered == {"de"}
    assert regions(lines)["de"][0] == "1"


def test_the_block_states_the_measured_bucket_and_region() -> None:
    """The prompt is asked to write "rechts eingestufte Medien wie X", which it
    can only ground if the block says which side X was measured on -- working
    it out from a raw score needs a threshold the model cannot see."""
    source = ElementTree.fromstring(render_extracts(snapshot())).find(".//source")
    assert source is not None
    assert source.findtext("position") == "rechts / droite / destra"
    assert source.get("region", "").startswith("Deutschschweiz")


def test_an_unmeasured_outlet_is_marked_as_such() -> None:
    """Silence would let the model quietly file it under Mitte."""
    payload = snapshot()
    payload["outlets"]["nzz"][0]["ratings"] = []
    rendered = render_extracts(payload)
    assert (
        ElementTree.fromstring(rendered)
        .findtext(".//source/position", "")
        .startswith("nicht eingestuft")
    )


class TestOutageDetection:
    """A run that achieves nothing must be red.

    On 2026-08-21/22 an absent credential made every model call fail for over a
    day while `extract_article` reported success: it had processed its whole
    batch, and `done == 0` was a number in the metadata that nobody read.
    """

    def test_a_batch_where_everything_failed_raises(self) -> None:
        from dagster import Failure

        from unbubble_pipeline.assets._common import fail_if_nothing_worked

        with pytest.raises(Failure, match="all 40 attempts failed"):
            fail_if_nothing_worked(asset="extract_article", done=0, failed=40)

    def test_a_partly_failing_batch_is_allowed_through(self) -> None:
        """Some failures are normal: an article the model will not return valid
        JSON for is a dead letter, not an outage. Only 'attempted work, achieved
        none' is treated as broken, so this must not raise."""
        from unbubble_pipeline.assets._common import fail_if_nothing_worked

        fail_if_nothing_worked(asset="extract_article", done=1, failed=39)

    def test_an_empty_batch_is_not_a_failure(self) -> None:
        """Nothing to do is the normal state on a quiet hour."""
        from unbubble_pipeline.assets._common import fail_if_nothing_worked

        fail_if_nothing_worked(asset="extract_article", done=0, failed=0)


class TestOutgrown:
    """A story keeps absorbing articles after it is synthesised, so the
    synthesis has to be able to notice. Measured on the first fourteen published
    stories: six had grown, one by five newsrooms."""

    SYNTHESISED = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)

    def _story(self, members: list[StoryArticle]) -> Story:
        return Story(id=uuid.uuid4(), slug="a-story", story_articles=members)

    @staticmethod
    def _desk(name: str) -> Newsroom:
        """One newsroom object, shared by every masthead that belongs to it.

        `_outlet` mints a fresh Newsroom per call, so two outlets asked for the
        same newsroom by *name* still got different ids -- the very
        masthead/newsroom conflation the gate exists to avoid, reproduced in the
        fixtures.
        """
        owner = Owner(id=uuid.uuid4(), name=f"{name} AG", slug=f"{name}-ag")
        return Newsroom(id=uuid.uuid4(), name=name, slug=name, owner=owner)

    @staticmethod
    def _masthead(desk: Newsroom, slug: str, language: Language) -> Outlet:
        return Outlet(
            id=uuid.uuid4(),
            newsroom_id=desk.id,
            newsroom=desk,
            name=slug,
            slug=slug,
            url=f"https://{slug}.example",
            language=language,
            paywall_model=PaywallModel.FREE,
            cadence=Cadence.DAILY,
        )

    def _at(
        self, outlet: Outlet, when: datetime, *, group: uuid.UUID | None = None
    ) -> StoryArticle:
        member = _member(outlet)
        member.added_at = when
        if group is not None:
            member.article.syndication_group_id = group
        return member

    def test_an_unchanged_story_is_left_alone(self) -> None:
        srf = _outlet("srf", newsroom="srf", language=Language.DE)
        nzz = _outlet("nzz", newsroom="nzz", language=Language.DE)
        story = self._story(
            [
                self._at(srf, self.SYNTHESISED - timedelta(hours=2)),
                self._at(nzz, self.SYNTHESISED - timedelta(hours=1)),
            ]
        )
        assert outgrown(story, self.SYNTHESISED) is None

    def test_refreshed_evidence_triggers_synthesis(self) -> None:
        srf = _outlet("srf", newsroom="srf", language=Language.DE)
        member = self._at(srf, self.SYNTHESISED - timedelta(hours=2))
        story = self._story([member])
        member.article.extraction = {
            "extracted_at": (self.SYNTHESISED + timedelta(minutes=1)).isoformat()
        }
        assert "evidence refreshed" in outgrown(story, self.SYNTHESISED)
        assert outgrown(story, self.SYNTHESISED + timedelta(hours=1)) is None

    def test_a_new_newsroom_triggers_a_refresh(self) -> None:
        srf = _outlet("srf", newsroom="srf", language=Language.DE)
        nzz = _outlet("nzz", newsroom="nzz", language=Language.DE)
        story = self._story(
            [
                self._at(srf, self.SYNTHESISED - timedelta(hours=2)),
                self._at(nzz, self.SYNTHESISED + timedelta(hours=1)),
            ]
        )
        reason = outgrown(story, self.SYNTHESISED)
        assert reason is not None
        assert "newsroom" in reason

    def test_a_syndicated_copy_does_not_trigger_a_refresh(self) -> None:
        """The cost rule. Seven Tamedia mastheads carrying one text are one
        newsroom (docs/sources.md 3.3), so the comparison does not change and a
        re-synthesis would be spent for nothing."""
        group = uuid.uuid4()
        tamedia = self._desk("tamedia")
        tamedia_a = self._masthead(tamedia, "tages-anzeiger", Language.DE)
        tamedia_b = self._masthead(tamedia, "bernerzeitung", Language.DE)
        nzz = _outlet("nzz", newsroom="nzz", language=Language.DE)
        story = self._story(
            [
                self._at(tamedia_a, self.SYNTHESISED - timedelta(hours=2), group=group),
                self._at(nzz, self.SYNTHESISED - timedelta(hours=2)),
                self._at(tamedia_b, self.SYNTHESISED + timedelta(hours=1), group=group),
            ]
        )
        assert outgrown(story, self.SYNTHESISED) is None

    def test_a_second_outlet_of_the_same_newsroom_does_not_trigger(self) -> None:
        """Same newsroom, different masthead, genuinely different text: still one
        newsroom in the gate's terms, so the comparison is unchanged."""
        srf = self._desk("srf")
        a = self._masthead(srf, "srf-news", Language.DE)
        b = self._masthead(srf, "srf-sport", Language.DE)
        nzz = _outlet("nzz", newsroom="nzz", language=Language.DE)
        story = self._story(
            [
                self._at(a, self.SYNTHESISED - timedelta(hours=2)),
                self._at(nzz, self.SYNTHESISED - timedelta(hours=2)),
                self._at(b, self.SYNTHESISED + timedelta(hours=1)),
            ]
        )
        assert outgrown(story, self.SYNTHESISED) is None

    def test_new_language_coverage_triggers_a_refresh(self) -> None:
        """This is the one that matters most: a blind spot asserting "no
        coverage from the Romandie" becomes false the moment RTS publishes, and
        it was validated against the coverage that existed at generation time."""
        # Same newsroom on purpose, so only the language can be what changed.
        srg = self._desk("srg")
        srf = self._masthead(srg, "srf", Language.DE)
        rts = self._masthead(srg, "rts", Language.FR)
        story = self._story(
            [
                self._at(srf, self.SYNTHESISED - timedelta(hours=2)),
                self._at(rts, self.SYNTHESISED + timedelta(hours=1)),
            ]
        )
        reason = outgrown(story, self.SYNTHESISED)
        assert reason is not None
        assert "language" in reason

    def test_a_member_with_no_timestamp_counts_as_new(self) -> None:
        """Failing towards a refresh is the safe direction: the cost is one
        re-synthesis, and the alternative is serving a claim we cannot date."""
        srf = _outlet("srf", newsroom="srf", language=Language.DE)
        nzz = _outlet("nzz", newsroom="nzz", language=Language.DE)
        stale = _member(nzz)
        stale.added_at = None
        story = self._story([self._at(srf, self.SYNTHESISED - timedelta(hours=2)), stale])
        assert outgrown(story, self.SYNTHESISED) is not None


def test_an_empty_blind_spot_section_prints_no_heading() -> None:
    """A cleared section left a bare "## Was fehlt" at the end of the document,
    so a reviewer reading it on a phone saw an unfinished text."""
    from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis

    output = StorySynthesis(
        language=Language.DE,
        headline="Grossbrand in Thusis",
        insight="",
        shared_facts="Am Freitag brach ein Brand aus.",
        perspectives=[PerspectiveParagraph(outlet_slug="srf-news", text="SRF nennt die Zahlen.")],
        blind_spots="   ",
        claims=[],
    )
    rendered = as_markdown(output)
    assert "Was fehlt" not in rendered
    assert rendered.rstrip().endswith("SRF nennt die Zahlen.")


def test_a_real_blind_spot_section_still_prints() -> None:
    from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis

    output = StorySynthesis(
        language=Language.DE,
        headline="Grossbrand in Thusis",
        insight="",
        shared_facts="Am Freitag brach ein Brand aus.",
        perspectives=[PerspectiveParagraph(outlet_slug="srf-news", text="SRF nennt die Zahlen.")],
        blind_spots="Keine Berichterstattung aus der italienischsprachigen Schweiz.",
        claims=[],
    )
    assert "Was fehlt" in as_markdown(output)


class TestSingleSourceInput:
    """A deliberate single-article story must be synthesisable.

    `build_input` returned None for anything with fewer than two outlets, which
    silently disabled the whole single-article feature downstream: the gate
    promotes a unique perspective at a floor of one newsroom, the front page has
    two sections built to show them, and every one of them was refused here with
    "fewer than two outlets". They were clustered, selected, reranked, gated --
    and then never synthesised, never approvable, and never displayed.
    """

    @staticmethod
    def _extracted(outlet: Outlet) -> StoryArticle:
        member = _member(outlet)
        member.article.extraction = {
            "key_claims": ["a claim"],
            "frame": "costs",
            "tone": "neutral",
            "notable_quote": "a verbatim sentence",
            "is_opinion": True,
        }
        return member

    def test_one_outlet_is_enough_when_the_story_has_one_member(self) -> None:
        woz = _outlet("woz", newsroom="woz", language=Language.DE)
        story = Story(id=uuid.uuid4(), slug="a-woz-essay", story_articles=[self._extracted(woz)])

        built = build_input(story, get_settings())

        assert built is not None, "a deliberate single-source story must be synthesisable"
        snapshot, quotable = built
        assert list(snapshot["outlets"]) == ["woz"]
        assert quotable["woz"] == "a verbatim sentence"

    def test_a_multi_member_story_with_one_extraction_is_still_refused(self) -> None:
        """The distinction is deliberate against incomplete.

        Writing a five-article story up as one newsroom's view would misdescribe
        it, so only genuinely single-member stories get the exception.
        """
        woz = _outlet("woz", newsroom="woz", language=Language.DE)
        nzz = _outlet("nzz", newsroom="nzz", language=Language.DE)
        story = Story(
            id=uuid.uuid4(),
            slug="half-extracted",
            story_articles=[self._extracted(woz), _member(nzz)],
        )

        assert build_input(story, get_settings()) is None

    def test_a_syndicated_copy_does_not_make_a_story_look_incomplete(self) -> None:
        """Collapsing syndication is a deliberate reduction, not a failure.

        Eight French stories sat permanently unsynthesised on this: each paired
        an RTS article with a Le Temps one that syndication detection had marked
        a non-primary copy, both running the same agency wire. The copy is
        rightly dropped, leaving one outlet -- but `deliberate` was counted from
        the raw member count of two, so the story read as *incomplete* and was
        refused. Nothing ever wrote a synthesis row for it, so nothing recorded
        an attempt, so every later run picked the same eight first and skipped
        them again.

        After collapse the story genuinely has one independent voice, which is
        precisely what the single-source path is for.
        """
        rts = _outlet("rts-info", newsroom="rts", language=Language.FR)
        letemps = _outlet("le-temps", newsroom="letemps", language=Language.FR)
        copy = self._extracted(letemps)
        copy.article.syndication_group_id = uuid.uuid4()
        copy.article.is_syndication_primary = False
        story = Story(
            id=uuid.uuid4(),
            slug="agency-wire-in-two-titles",
            story_articles=[self._extracted(rts), copy],
        )

        built = build_input(story, get_settings())
        assert built is not None, "one voice after syndication collapse is still a voice"
        snapshot, _ = built
        assert list(snapshot["outlets"]) == ["rts-info"]

    def test_a_single_member_with_no_extraction_is_refused(self) -> None:
        woz = _outlet("woz", newsroom="woz", language=Language.DE)
        story = Story(id=uuid.uuid4(), slug="nothing-to-write", story_articles=[_member(woz)])

        assert build_input(story, get_settings()) is None


class TestPromptVersions:
    """The prompt files are observable source assets, so Dagster can see a
    prompt edit as what it is: a change to an *input* of the synthesis assets.

    `synthesis.prompt_version` already made a prompt change cause re-synthesis
    on the next run; what was missing was any way to see that it was pending.
    """

    def test_each_stage_watches_the_prompts_it_actually_loads(self) -> None:
        """Read from the stage modules, never written out again here.

        A second copy of the prompt name in the asset would keep watching that
        file after a stage was pointed at a different one -- the asset would look
        healthy and report a version nothing reads, which is worse than not
        watching at all.
        """
        import hashlib

        from unbubble_core.llm.prompts import load_prompt
        from unbubble_pipeline.assets.prompt_versions import extract_prompt, synthesis_prompt
        from unbubble_pipeline.synthesis import policy, stage1

        assert extract_prompt.observe_fn is not None
        extract = extract_prompt.observe_fn()
        assert extract.value == load_prompt(stage1.PROMPT)[1]

        assert synthesis_prompt.observe_fn is not None
        synthesis = synthesis_prompt.observe_fn()
        assert synthesis.value == stage2.current_prompt_version()
        material = "|".join(
            [
                load_prompt(stage2.EVENT_PROMPT)[1],
                load_prompt(policy.EVIDENCE_PROMPT)[1],
                load_prompt(stage2.PERSPECTIVE_PROMPT)[1],
                load_prompt(stage2.DEBATE_PROMPT)[1],
                load_prompt(policy.SYNTHESIS_CORRECTION_PROMPT)[1],
                load_prompt(policy.PERSPECTIVE_CORRECTION_PROMPT)[1],
                stage2.INPUT_POLICY_VERSION,
            ]
        )
        assert synthesis.value == hashlib.sha256(material.encode()).hexdigest()[:32], (
            "every Stage 2 prompt, in order: event, framing evidence, perspective, debate, "
            "and the two corrections"
        )

    def test_the_two_stages_are_separate_assets(self) -> None:
        """Stage 1 runs a model call per *article*, so marking it stale whenever
        the synthesis prompt changes would be an expensive lie -- and a false
        staleness signal teaches you to ignore the real one."""
        from unbubble_pipeline.assets.prompt_versions import extract_prompt, synthesis_prompt

        assert extract_prompt.key != synthesis_prompt.key


def test_coverage_breakdown_counts_commentary_as_a_region_present() -> None:
    """A region that only commented is not a silent region.

    Excluding commentary here reproduced, one layer down, the very bug that made
    it first-class elsewhere: a synthesis wrote "keine der beiden Sprachregionen
    Romandie oder italienischsprachige Schweiz ist vertreten" for a story whose
    own sidebar read `1/2 Svizzera italiana`, because Corriere del Ticino had
    commented on it. Both halves counted correctly from different sets and the
    page contradicted itself in front of the reader.

    The returned set is also what the blind-spot guardrail checks against, so
    the prompt and the check have to agree on this or the guardrail starts
    enforcing the contradiction.
    """
    srf = _outlet("srf-news", newsroom="srf", language=Language.DE)
    cdt = _outlet("corriere-del-ticino", newsroom="cdt", language=Language.IT)
    commentary = _member(cdt)
    commentary.article.kind = ArticleKind.PERSPECTIVE

    class FakeStory:
        pass

    fake = FakeStory()
    fake.story_articles = [_member(srf)]  # type: ignore[attr-defined]
    fake.commentary = [commentary]  # type: ignore[attr-defined]

    lines, covered = coverage_breakdown(fake)  # type: ignore[arg-type]

    assert covered == {"de", "it"}, "an Italian commentary makes the region present"
    assert regions(lines)["it"][0] == "1"


def _covered_with_commentary(kind: ArticleKind) -> tuple[list[str], set[str]]:
    srf = _outlet("srf-news", newsroom="srf", language=Language.DE)
    rts = _member(_outlet("rts-info", newsroom="rts", language=Language.FR))
    rts.article.kind = kind

    class FakeStory:
        pass

    fake = FakeStory()
    fake.story_articles = [_member(srf)]  # type: ignore[attr-defined]
    fake.commentary = [rts]  # type: ignore[attr-defined]
    return coverage_breakdown(fake)  # type: ignore[arg-type]


def test_coverage_breakdown_ignores_a_discard_linked_as_commentary() -> None:
    """A link to something comparable with nothing is no evidence for the
    synthesis (decision 0023)."""
    lines, covered = _covered_with_commentary(ArticleKind.DISCARD)
    assert covered == {"de"}
    assert regions(lines)["fr"] == ("0", None)


def test_coverage_breakdown_counts_a_report_linked_as_commentary() -> None:
    """The linker admits a report only where check B placed it on the story's
    occurrence as commentary (decision 0027), and the page shows it, so the
    region it comes from is covered."""
    _lines, covered = _covered_with_commentary(ArticleKind.REPORT)
    assert covered == {"de", "fr"}


class TestOffPeakDeferral:
    """A released story's re-write waits for the half-price hours; a first synthesis never does."""

    from datetime import UTC as _UTC
    from datetime import datetime as _dt

    PEAK = _dt(2026, 9, 14, 8, 0, tzinfo=_UTC)  # Monday 08:00 UTC
    OFF_PEAK = _dt(2026, 9, 14, 12, 0, tzinfo=_UTC)

    def test_only_released_stories_wait_and_only_at_peak(  # type: ignore[no-untyped-def]
        self, settings, monkeypatch
    ) -> None:
        from types import SimpleNamespace

        from unbubble_pipeline.synthesis.selection import waits_for_off_peak

        # The model fields are read through their env aliases, not by name.
        monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-flash")
        deepseek = settings()
        released = SimpleNamespace(published_release_id="r1")
        fresh = SimpleNamespace(published_release_id=None)
        assert waits_for_off_peak(released, self.PEAK, deepseek)  # type: ignore[arg-type]
        assert not waits_for_off_peak(released, self.OFF_PEAK, deepseek)  # type: ignore[arg-type]
        assert not waits_for_off_peak(fresh, self.PEAK, deepseek)  # type: ignore[arg-type]

    def test_a_flat_tariff_never_waits(self, settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
        from types import SimpleNamespace

        from unbubble_pipeline.synthesis.selection import waits_for_off_peak

        monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-v4-flash-0731")
        flat = settings()
        released = SimpleNamespace(published_release_id="r1")
        assert not waits_for_off_peak(released, self.PEAK, flat)  # type: ignore[arg-type]
