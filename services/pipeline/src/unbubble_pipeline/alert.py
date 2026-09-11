"""``python -m unbubble_pipeline.alert`` -- run the health check and tell someone.

`make health` has been able to say STALE since the first evening of the
2026-08-23 outage. Nobody ran it, so a wedged scheduler went unnoticed for four
days. This closes that gap with the cheapest channel that already exists: the
review bot's Telegram token and its allow-listed chats. Sentry/GlitchTip
(docs/project-status.md 10 (open item 6)) is the right home for exceptions; this is for the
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

import structlog

from unbubble_core.config import get_settings
from unbubble_pipeline import health
from unbubble_pipeline.notify import telegram

log = structlog.get_logger(__name__)

#: Last verdict sent, so a standing fault reminds rather than floods. In the
#: container this is the runtime user's home; losing it on restart only costs
#: one duplicate message.
STATE = Path.home() / ".unbubble-alert-state.json"
REPEAT_AFTER = timedelta(hours=6)


def run_health() -> list[str]:
    """The problems the check found, or the fact that it could not run.

    The human report goes to a buffer and is discarded: `make health` is where
    a person reads it, and an alerter that echoes six screens of tables into a
    container log buries the one line it exists to send.
    """
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        try:
            report = health.check()
        except Exception as exc:  # noqa: BLE001  # the check crashing is itself a problem, and it is sent
            return [f"health check crashed: {exc!r}"]
    return report.problems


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
    chats = settings.telegram_chat_allowlist
    if settings.telegram_bot_token is None or not chats:
        # An alerter with no way to alert must not run quietly.
        raise SystemExit(
            "alert: UNBUBBLE_TELEGRAM_BOT_TOKEN and UNBUBBLE_TELEGRAM_ALLOWED_CHAT_IDS are "
            "required; refusing to monitor with no one to tell"
        )
    for chat in chats:
        # Truncated here rather than in the transport: this is the only sender
        # that can produce an over-long message on its own, because a standing
        # fault grows its problem list without bound, and the review bot sizes
        # its cards deliberately.
        telegram.send(chat, text[:3900])


def main() -> int:
    now = datetime.now(UTC)
    problems = run_health()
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
