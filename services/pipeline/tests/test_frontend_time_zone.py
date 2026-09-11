"""Dates must be formatted in one fixed zone, not the host's.

`Intl.DateTimeFormat` without an explicit `timeZone` uses the host's, and the
two hosts disagree: the web container runs in UTC while a Swiss reader is on
CET or CEST. Server and client then render the same instant as different text,
which Vue reports as a hydration mismatch and repairs by re-rendering the
component tree -- costing time to interactive, and risking broken listeners
and out-of-sync state.

Measured 2026-09-11 with the server forced to UTC and the browser on CEST:
`Hydration text content mismatch on dd.text-default.tabular-nums --
rendered on server: So., 11:44 - Mo., 19:30, expected on client:
So., 13:44 - Mo., 21:30`. It never reproduced locally because a developer's
server and browser share one timezone.

There is no JavaScript test runner in `apps/web`, so this guard lives here,
beside the Caddy CSP guard, for the same reason: the failure is invisible
from the server, which renders correct markup either way.
"""

from pathlib import Path

WEB = Path(__file__).resolve().parents[3] / "apps" / "web" / "app"
HELPER = WEB / "utils" / "datetime.ts"


def _sources() -> list[Path]:
    return [p for p in WEB.rglob("*") if p.suffix in {".vue", ".ts"} and p != HELPER]


def test_every_date_formatter_goes_through_the_shared_helper() -> None:
    offenders = [
        f"{p.relative_to(WEB)}:{n}"
        for p in _sources()
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if "new Intl.DateTimeFormat" in line
    ]
    assert not offenders, (
        "construct date formatters with `swissDateFormat` so the timezone is "
        f"pinned; a bare Intl.DateTimeFormat inherits the host's: {offenders}"
    )


def test_the_helper_pins_a_zone() -> None:
    source = HELPER.read_text(encoding="utf-8")
    assert "timeZone:" in source and "Europe/Zurich" in source
