"""The Content-Security-Policy must not switch the site off.

Nuxt's SSR bootstrap is an inline script. A `script-src` without
`'unsafe-inline'` leaves the markup intact and blocks the bootstrap, so the
page renders, hydration never runs, and every control that needs JavaScript --
the language switch, the source filters, the lens tabs, sharing -- silently
does nothing. It looks like a working site, which is why it shipped: the
served HTML is correct and only the browser knows.

Measured 2026-09-11 against the production build: `script-src 'self'` gives
`vueMounted=false`, adding `'unsafe-inline'` gives `vueMounted=true`.
"""

from pathlib import Path

CADDYFILE = Path(__file__).resolve().parents[3] / "deploy" / "caddy" / "Caddyfile"


def _csp() -> str:
    for line in CADDYFILE.read_text(encoding="utf-8").splitlines():
        if "Content-Security-Policy" in line:
            return line
    raise AssertionError("no Content-Security-Policy in the Caddyfile")


def test_script_src_allows_the_ssr_bootstrap() -> None:
    line = _csp()
    assert "script-src" in line, line
    directive = line.split("script-src", 1)[1].split(";", 1)[0]
    assert "'unsafe-inline'" in directive or "nonce-" in directive, (
        "script-src must permit Nuxt's inline bootstrap, by 'unsafe-inline' or a "
        f"nonce; without it nothing on the site hydrates. Got: script-src{directive}"
    )


def _directive(line: str, name: str) -> str:
    assert f"{name} " in line, f"{name} missing from the CSP"
    return line.split(f"{name} ", 1)[1].split(";", 1)[0]


def test_the_analytics_collector_can_load_and_send() -> None:
    """A CSP that omits the collector blocks it without any visible symptom.

    The page renders and works; only the Umami dashboard shows it, as zero
    visitors. That shipped once, from 2026-09-10 until it was noticed.
    """
    line = _csp()
    for name in ("script-src", "connect-src"):
        assert "https://{$ANALYTICS_DOMAIN}" in _directive(line, name), (
            f"{name} must allow the Umami origin, or no page view is recorded"
        )


def test_the_policy_still_pins_the_obvious_things() -> None:
    """The relaxation above is narrow: the rest of the policy still holds."""
    line = _csp()
    for directive in ("default-src 'self'", "frame-ancestors 'none'", "object-src 'none'"):
        assert directive in line, f"{directive} missing from the CSP"
