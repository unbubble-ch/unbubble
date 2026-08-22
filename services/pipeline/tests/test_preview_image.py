"""Finding the publisher's own nominated preview image."""

from unbubble_pipeline.crawl.preview import find

BASE = "https://www.blick.ch/ausland/artikel-123"


def test_encoded_ampersands_are_decoded() -> None:
    """The real failure: Blick's og:image carries five query parameters joined
    by `&amp;`, the attribute is read with a regex so entities arrive raw, and
    the undecoded URL 404s. Every Blick preview silently fell back to the
    branded placeholder -- including in the front-page hero, where half the
    panel then read as a broken page rather than a missing image.
    """
    html = (
        '<meta property="og:image" content="https://img.blick.ch/x.jpg'
        '?imwidth=2000&amp;ratio=16_9&amp;x=0&amp;y=372">'
    )
    assert find(html, BASE) == "https://img.blick.ch/x.jpg?imwidth=2000&ratio=16_9&x=0&y=372"


def test_a_plain_url_is_untouched() -> None:
    html = '<meta property="og:image" content="https://img.example/photo.jpg">'
    assert find(html, BASE) == "https://img.example/photo.jpg"


def test_a_relative_url_is_resolved_against_the_article() -> None:
    html = '<meta property="og:image" content="/media/photo.jpg">'
    assert find(html, BASE) == "https://www.blick.ch/media/photo.jpg"


def test_a_logo_is_not_a_preview_image() -> None:
    """A masthead logo is not a picture of the story, and showing one would
    misrepresent what the article is about."""
    html = '<meta property="og:image" content="https://img.example/logo-square.png">'
    assert find(html, BASE) is None


def test_json_ld_entities_are_decoded() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@type":"NewsArticle","image":"https://img.example/p.jpg?a=1&amp;b=2"}'
        "</script>"
    )
    assert find(html, BASE) == "https://img.example/p.jpg?a=1&b=2"


def test_no_nominated_image_is_none_rather_than_a_guess() -> None:
    """Never substitute a picture found in the body: the publisher nominates an
    og:image precisely to say which one is theirs to share."""
    assert find("<html><body><img src='/inline.jpg'></body></html>", BASE) is None
