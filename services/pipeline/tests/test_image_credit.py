"""Naming the photographer behind a preview image."""

from urllib.parse import quote

from unbubble_pipeline.crawl.credit import (
    SOURCE_CAPTION_SOURCE,
    SOURCE_CREDIT_ELEMENT,
    SOURCE_FIGCAPTION,
    SOURCE_IMAGE_PAYLOAD,
    SOURCE_JSONLD_ARTICLE,
    SOURCE_JSONLD_IMAGE,
    SOURCE_META,
    agencies_mentioned,
    candidates,
    find,
)


def test_an_image_object_credit_is_preferred() -> None:
    """`creditText` on an ImageObject is the one field that exists for exactly
    this purpose, so it wins over anything inferred from page furniture."""
    html = (
        '<script type="application/ld+json">'
        '{"@type":"NewsArticle","image":{"@type":"ImageObject",'
        '"url":"https://img.example/p.jpg","creditText":"Keystone-SDA/Gaetan Bally"}}'
        "</script>"
        "<figcaption>Der Bundesrat vor dem Bundeshaus. Foto: irgendwer</figcaption>"
    )
    credit = find(html)
    assert credit is not None
    assert credit.text == "Keystone-SDA/Gaetan Bally"
    assert credit.source == SOURCE_JSONLD_IMAGE


def test_a_copyright_holder_object_is_read_by_name() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@type":"ImageObject","copyrightHolder":{"@type":"Organization","name":"Reuters"}}'
        "</script>"
    )
    credit = find(html)
    assert credit is not None
    assert credit.text == "Reuters"


def test_a_credit_element_is_read() -> None:
    html = '<span class="image__credit">Bild: Anna Muster</span>'
    credit = find(html)
    assert credit is not None
    assert credit.text == "Bild: Anna Muster"
    assert credit.source == SOURCE_CREDIT_ELEMENT


def test_a_meta_credit_is_read() -> None:
    html = '<meta name="photo_credit" content="AFP">'
    credit = find(html)
    assert credit is not None
    assert credit.source == SOURCE_META


def test_only_the_attributing_tail_of_a_caption_is_taken() -> None:
    """A figcaption is a sentence about the scene and the credit is a fragment
    of it. Printing the whole caption would put the publisher's prose under our
    tile, which is the reproduction this design avoids everywhere else."""
    html = (
        "<figcaption>Zwei Demonstrantinnen vor dem Bundeshaus in Bern "
        "&ndash; Foto: Keystone/Peter Klaunzer</figcaption>"
    )
    credit = find(html)
    assert credit is not None
    assert credit.text == "Foto: Keystone/Peter Klaunzer"
    assert credit.source == SOURCE_FIGCAPTION


def test_a_caption_with_no_attribution_yields_nothing() -> None:
    html = "<figcaption>Zwei Demonstrantinnen vor dem Bundeshaus in Bern</figcaption>"
    assert find(html) is None


def test_an_article_rights_holder_never_becomes_a_photo_credit() -> None:
    """It describes the text and only maybe the picture. Surveyed, because
    knowing publishers state it is useful; never printed, because a wrong
    attribution under a photograph is worse than a missing one."""
    html = (
        '<script type="application/ld+json">'
        '{"@type":"NewsArticle","copyrightHolder":{"name":"NZZ"}}'
        "</script>"
    )
    assert find(html) is None
    assert [c.source for c in candidates(html)] == [SOURCE_JSONLD_ARTICLE]


def test_an_agency_name_loose_in_the_page_is_not_a_credit() -> None:
    """Saying "Keystone appears on this page" and "this photo is by Keystone" are
    different statements, and printing the second from the first would invent
    an attribution."""
    html = "<p>Die Bildagentur Keystone meldete am Montag einen Umsatzrueckgang.</p>"
    assert find(html) is None
    assert agencies_mentioned(html) == {"keystone"}


def test_agency_names_do_not_match_inside_words() -> None:
    """`ap` and `sda` are substrings of ordinary German words, and an
    unbounded match would report an agency on every page."""
    assert agencies_mentioned("<p>Die Kapazitaet der Anlage ist knapp.</p>") == set()


def test_a_page_that_states_nothing_yields_nothing() -> None:
    """The intended outcome, not a degraded one: no credit means no image."""
    assert find("<html><body><img src='/inline.jpg'></body></html>") is None
    assert candidates("<html></html>") == []


def test_an_overlong_caption_is_not_a_credit() -> None:
    """Past a certain length it is a paragraph of the publisher's prose that
    happened to contain the word 'Foto'."""
    html = f"<figcaption>Foto: {'x' * 200}</figcaption>"
    assert find(html) is None


def test_a_caption_source_element_is_read() -> None:
    """How SRF names its photographers. `source` alone is too common a class to
    trust, so it counts only alongside caption or image furniture."""
    html = (
        '<figcaption><span class="media-caption__description">Die Schweiz wird grauer.</span>'
        '<span class="media-caption__source"> KEYSTONE / ANTHONY ANEX </span></figcaption>'
    )
    credit = find(html)
    assert credit is not None
    assert credit.text == "KEYSTONE / ANTHONY ANEX"
    assert credit.source == SOURCE_CAPTION_SOURCE


def test_a_bare_source_class_is_not_a_credit() -> None:
    """An article's own sourcing note is not a photo credit, and `source` is a
    common enough class name that trusting it alone would invent attributions."""
    assert find('<div class="article-source">Mit Material von Reuters</div>') is None


def test_an_unlabelled_agency_tail_counts() -> None:
    """Publishers that print "KEYSTONE / NAME" with no "Foto:" in front of it
    are stating a credit just as plainly as those that label it."""
    html = "<figcaption>Blick auf den Rheinfall. KEYSTONE / Ennio Leanza</figcaption>"
    credit = find(html)
    assert credit is not None
    assert credit.text == "KEYSTONE / Ennio Leanza"


def test_a_long_sentence_mentioning_an_agency_is_not_a_credit() -> None:
    """The difference between "this photo is by Keystone" and "Keystone
    reported a loss": length is what separates a name from a sentence."""
    html = (
        "<figcaption>Die Bildagentur Keystone meldete am Montag einen deutlichen "
        "Umsatzrueckgang gegenueber dem Vorjahr</figcaption>"
    )
    assert find(html) is None


def test_a_site_rights_notice_is_not_a_photo_credit() -> None:
    """The one that made NZZ look fully credited: a `<meta name="copyright">`
    carrying the house's own notice fired on every article and would have
    named the publisher as the photographer of pictures it licensed."""
    assert find('<meta name="copyright" content="2026 Neue Zürcher Zeitung AG, Schweiz">') is None
    assert find('<span class="credit">© 2026 Tamedia. All Rights Reserved</span>') is None


def test_a_credit_is_cut_at_its_label_not_at_the_sentence() -> None:
    """Tages-Anzeiger states the credit at the end of a descriptive caption.
    Taking the tail wholesale put the publisher's prose under our tile."""
    html = (
        "<figcaption>Schriller Lautsprecher von Donald Trump: Howard Lutnick, "
        "Handelsminister der USA. Foto: Imago</figcaption>"
    )
    credit = find(html)
    assert credit is not None
    assert credit.text == "Foto: Imago"


def test_a_translation_byline_is_not_a_photo_credit() -> None:
    """RTS files "Adaptation web: ld" under a class matching `credit`, and a
    translator printed under a photograph is a false attribution."""
    assert find('<span class="rts-credit">Adaptation web: ld</span>') is None


WATSON_IMAGE = "https://www.watson.ch/imgdb/1a02/Z1200,675,1068,485/7778742727712419"


def _watson_payload(image_id: str, credit: str, creator: str = "") -> str:
    """Watson ships one entry per photograph, URL-encoded inside an attribute."""
    obj = (
        f'{{"url":"https://www.watson.ch/imgdb/e10e/Z100,100/{image_id}",'
        f'"title":"x","creator":"{creator}","credit":"{credit}","description":"y"}}'
    )
    return f'<div data-images="{quote(obj)}"></div>'


def test_a_payload_credit_is_bound_to_the_nominated_image() -> None:
    """The only reading that ties a credit to a particular photograph instead
    of to the page, which is why it outranks the rest."""
    html = _watson_payload("7778742727712419", "keystone-sda.ch", "Aaron Favila")
    credit = find(html, WATSON_IMAGE)
    assert credit is not None
    assert credit.text == "keystone-sda.ch / Aaron Favila"
    assert credit.source == SOURCE_IMAGE_PAYLOAD


def test_a_payload_credit_for_another_image_is_not_used() -> None:
    """A `"credit"` somewhere in a page's data is not this photograph's credit.
    Without the binding the reader would attribute the first picture the page
    happened to mention."""
    html = _watson_payload("1111111111111111", "REUTERS", "Fabian Bimmer")
    assert find(html, WATSON_IMAGE) is None


def test_an_empty_payload_credit_yields_nothing() -> None:
    """How a publisher that stops stating a credit stops having its images
    shown, with no code change on our side."""
    html = _watson_payload("7778742727712419", "")
    assert find(html, WATSON_IMAGE) is None


def test_a_repeated_name_is_not_printed_twice() -> None:
    html = _watson_payload(
        "7778742727712419", "Kantonspolizei Graubünden", "kantonspolizei graubünden"
    )
    credit = find(html, WATSON_IMAGE)
    assert credit is not None
    assert credit.text == "Kantonspolizei Graubünden"


def test_a_payload_is_ignored_without_an_image_to_bind_it_to() -> None:
    """Unbound it would be a guess wearing the most trustworthy source name."""
    html = _watson_payload("7778742727712419", "KEYSTONE", "Claudio Thoma")
    assert find(html) is None


def test_a_short_number_is_not_an_image_id() -> None:
    """A four-digit number collides with dates, counts and crop dimensions, so
    binding on one would attach an arbitrary credit to the picture."""
    html = _watson_payload("2026", "KEYSTONE")
    assert find(html, "https://www.watson.ch/imgdb/a/Z100/2026") is None


def test_a_creator_already_in_the_credit_is_not_repeated() -> None:
    """Publishers duplicate the name in every combination: the agency in both
    fields, or the photographer's name inside the agency's credit string."""
    html = _watson_payload("7778742727712419", "IMAGO/Rolf Poss", "imago images")
    credit = find(html, WATSON_IMAGE)
    assert credit is not None
    assert credit.text == "IMAGO/Rolf Poss"

    html = _watson_payload("7778742727712419", "KEYSTONE/AP/Jacques Boissinot", "Jacques Boissinot")
    credit = find(html, WATSON_IMAGE)
    assert credit is not None
    assert credit.text == "KEYSTONE/AP/Jacques Boissinot"


def test_a_creator_the_credit_does_not_name_is_added() -> None:
    """The agency licensed it, the photographer took it, and Art. 9 Abs. 1 URG
    is about the second one."""
    html = _watson_payload("7778742727712419", "keystone-sda.ch", "Aaron Favila")
    credit = find(html, WATSON_IMAGE)
    assert credit is not None
    assert credit.text == "keystone-sda.ch / Aaron Favila"
