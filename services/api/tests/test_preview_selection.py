"""Which photograph a story shows, and the credit that permits showing it.

A press photo on a Swiss news page is usually the agency's work rather than the
outlet's, so an outlet cannot permit it on the agency's behalf and Art. 9 Abs. 1
URG gives the photographer the right to be named. The rule these tests hold in
place is therefore not "prefer a credit" but "no credit, no image": an
unattributed photograph on a page about several newsrooms is the thing this
product must not be doing (docs/legal.md 2.1).
"""

import uuid

from unbubble_api.mappers import _preview
from unbubble_core.config import Settings
from unbubble_core.enums import Cadence, Language, PaywallModel
from unbubble_core.models import Article, Outlet

SETTINGS = Settings()


def make_outlet(slug: str, name: str) -> Outlet:
    return Outlet(
        id=uuid.uuid4(),
        slug=slug,
        name=name,
        url=f"https://{slug}.example",
        language=Language.DE,
        paywall_model=PaywallModel.FREE,
        cadence=Cadence.DAILY,
        newsroom_id=uuid.uuid4(),
    )


def make_article(outlet: Outlet, *, image: str | None, credit: str | None) -> Article:
    return Article(
        id=uuid.uuid4(),
        outlet=outlet,
        title="headline",
        url=f"https://{outlet.slug}.example/a/{uuid.uuid4()}",
        language=Language.DE,
        preview_image_url=image,
        preview_image_credit=credit,
    )


def test_an_uncredited_photograph_is_skipped_for_a_credited_one() -> None:
    """The selector is what makes "no credit, no image" affordable: most
    stories have a member that states one even when the first does not."""
    uncredited = make_article(make_outlet("blick", "Blick"), image="https://img/1", credit=None)
    credited = make_article(
        make_outlet("srf-news", "SRF News"), image="https://img/2", credit="KEYSTONE / A. Anex"
    )

    found = _preview([uncredited, credited], SETTINGS)

    assert found is not None
    assert found.url == "https://img/2"
    assert found.credit == "KEYSTONE / A. Anex"
    assert found.outlet_name == "SRF News"
    # The credit is an outbound link; it is counted against the outlet by key.
    assert found.outlet_slug == "srf-news"


def test_a_story_whose_photographs_are_all_uncredited_shows_none() -> None:
    """Not a degraded outcome. Showing the picture anyway is the case the rule
    exists to prevent, and the branded panel is the honest alternative."""
    articles = [
        make_article(make_outlet("blick", "Blick"), image="https://img/1", credit=None),
        make_article(make_outlet("rsi", "RSI News"), image="https://img/2", credit=None),
    ]

    assert _preview(articles, SETTINGS) is None


def test_the_credit_carries_the_article_it_ran_with() -> None:
    """So the picture sends readers to the newsroom that paid for it rather
    than only further into unbubble (docs/product.md 1.3)."""
    outlet = make_outlet("le-temps", "Le Temps")
    article = make_article(outlet, image="https://img/3", credit="© E. Leanza / KEYSTONE")

    found = _preview([article], SETTINGS)

    assert found is not None
    assert found.article_url == article.url


def test_member_order_decides_not_publisher_readability() -> None:
    """Taking "the best-credited outlet" instead of "the first that can be
    credited" would pick whose photographs the front page shows by whose CMS
    we happen to parse, which is an editorial choice made on a technical
    criterion."""
    first = make_article(
        make_outlet("srf-news", "SRF News"), image="https://img/1", credit="KEYSTONE"
    )
    second = make_article(
        make_outlet("tages-anzeiger", "Tages-Anzeiger"), image="https://img/2", credit="Foto: Imago"
    )

    found = _preview([first, second], SETTINGS)

    assert found is not None
    assert found.outlet_name == "SRF News"


def test_display_switched_off_hides_even_a_credited_photograph() -> None:
    """`display_preview_images` is the switch that answers a publisher asking
    us to stop, so a credit must not be able to override it."""
    article = make_article(
        make_outlet("srf-news", "SRF News"), image="https://img/1", credit="KEYSTONE"
    )

    assert _preview([article], Settings(display_preview_images=False)) is None
