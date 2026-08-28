"""``python -m unbubble_pipeline.alert`` -- run the health check and tell someone.

`make health` has been able to say STALE since the first evening of the
2026-08-23 outage. Nobody ran it, so a wedged scheduler went unnoticed for four
days. This closes that gap with the cheapest channel that already exists: the
review bot's Telegram token and its allow-listed chats. Sentry/GlitchTip
(CLAUDE.md open item 6) is the right home for exceptions; this is for the
absence of activity, which no exception ever reports.

Runs on a loop inside the `ops-monitor` container (docker-compose.yml), so it
deploys with the stack and dies with it -- which is fine, because an external
uptime check on /api/health covers "the whole box is down".

Quiet by design: a message goes out when the *set* of problems changes, and
again every `REPEAT_AFTER` while it persists, so a standing fault reminds
rather than floods. Recovery is announced once.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import structlog

from unbubble_core.config import get_settings
from unbubble_pipeline import health

log = structlog.get_logger(__name__)

#: Last verdict sent, so a standing fault reminds rather than floods. In the
#: container this is the runtime user's home; losing it on restart only costs
#: one duplicate message.
STATE = Path.home() / ".unbubble-alert-state.json"
REPEAT_AFTER = timedelta(hours=6)
API = "https://api.telegram.org"


def run_health() -> tuple[int, str]:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        try:
            code = health.main()
        except Exception as exc:  # noqa: BLE001  # the check crashing is itself a problem to report
            print(f"PROBLEMS (1):\n  - health check crashed: {exc!r}")
            code = 2
    return code, buffer.getvalue()


def problems_in(report: str) -> list[str]:
    lines = report.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("PROBLEMS"))
    except StopIteration:
        return [] if "healthy" in report else ["health check produced no verdict"]
    return [line.strip()[2:] for line in lines[start + 1 :] if line.strip().startswith("- ")]


def _load_state() -> dict[str, str]:
    try:
        data: dict[str, str] = json.loads(STATE.read_text())
        return data
    except FileNotFoundError:
        return {}
    except Exception as exc:  # noqa: BLE001  # corrupt state means 'never sent', but say so
        log.warning("alert.state_unreadable", error=str(exc)[:120])
        return {}


def _send(text: str) -> None:
    settings = get_settings()
    token = settings.telegram_bot_token
    chats = settings.telegram_chat_allowlist
    if token is None or not chats:
        # An alerter with no way to alert must not run quietly.
        raise SystemExit(
            "alert: UNBUBBLE_TELEGRAM_BOT_TOKEN and UNBUBBLE_TELEGRAM_ALLOWED_CHAT_IDS are "
            "required; refusing to monitor with no one to tell"
        )
    base = f"{API}/bot{token.get_secret_value()}"
    with httpx.Client(timeout=30) as client:
        for chat in chats:
            response = client.post(
                f"{base}/sendMessage", json={"chat_id": chat, "text": text[:3900]}
            )
            response.raise_for_status()
            if not response.json().get("ok"):
                raise RuntimeError(f"telegram refused the alert: {response.text[:200]}")


def main() -> int:
    now = datetime.now(UTC)
    _code, report = run_health()
    problems = problems_in(report)
    digest = hashlib.sha256("\n".join(problems).encode()).hexdigest()[:12] if problems else ""
    state = _load_state()
    last_digest = state.get("digest", "")
    last_sent = datetime.fromisoformat(state["sent_at"]) if "sent_at" in state else None
    settings = get_settings()
    where = f"({settings.environment}, image {settings.git_sha})"

    if problems:
        changed = last_digest != digest
        due = changed or last_sent is None or now - last_sent > REPEAT_AFTER
        if due:
            head = "unbubble pipeline: PROBLEMS" if changed else "unbubble pipeline: still failing"
            body = "\n".join(f"- {p}" for p in problems)
            _send(f"{head} {where}\n{body}")
            STATE.write_text(json.dumps({"digest": digest, "sent_at": now.isoformat()}))
            log.info("alert.sent", problems=len(problems))
        else:
            log.info("alert.suppressed", problems=len(problems))
        return 1
    if last_digest:
        _send(f"unbubble pipeline: recovered {where}")
        STATE.write_text(json.dumps({"digest": "", "sent_at": now.isoformat()}))
        log.info("alert.recovered")
    else:
        log.info("alert.healthy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
