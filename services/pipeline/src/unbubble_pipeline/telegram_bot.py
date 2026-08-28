"""``python -m unbubble_pipeline.telegram_bot`` -- approve syntheses from a phone.

Launch policy is "a human approves everything" (CLAUDE.md 7.4), and human review
time is the scarce resource in the whole plan (CLAUDE.md 9). A queue that can
only be worked from a terminal is a queue worked once a day; one that can be
worked from a phone in a tram is worked continuously. That is the entire
rationale for this file.

It shares every state change with the CLI (`unbubble_pipeline.review`), because
"publish this story" must have exactly one implementation. This module only
handles transport: polling Telegram, rendering a card, and turning a button
press into a call into that one implementation.

Long polling rather than webhooks, deliberately. A webhook needs a public HTTPS
endpoint, which means another route through Caddy and another thing to
authenticate; `getUpdates` needs only outbound HTTPS and works unchanged behind
the VPS firewall.

**Authorisation.** A bot token is effectively a public endpoint: anyone who
learns the bot's username can message it, and these buttons publish to a live
site. `telegram_allowed_chat_ids` is the whole authorisation model, so an empty
allowlist answers nobody rather than everybody, and the bot refuses to start
without one.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.db import session_scope
from unbubble_core.models import Story
from unbubble_pipeline.review import (
    approve_story,
    draft_fingerprint,
    newest_drafts,
    reject_story,
    review_queue,
)

log = structlog.get_logger(__name__)

API = "https://api.telegram.org"

#: Telegram rejects messages over 4096 characters. Leave room for the header
#: and the truncation notice.
MAX_BODY = 3400

#: Telegram rejects callback_data over 64 bytes. A story slug can exceed that on
#: its own ("ruecktritt-nach-zehn-jahren-srg-verwaltungsratspraesident-..." is
#: 70 characters), so buttons carry the story id and the slug is looked up.
CALLBACK_LIMIT = 64

#: No score is asked for, and none is recorded. The judgement is already binary:
#: a reviewer who does not think a synthesis is good enough does not approve it,
#: so a 1-to-5 scale on top asks the same question twice and slows the queue --
#: which matters, because review time is the scarce resource (CLAUDE.md 9). The
#: signal that governs auto-publish is the rolling *approval rate*, which is what
#: a yes-or-no decision actually produces.


@dataclass(frozen=True)
class Card:
    """One story rendered for one screen, with no ORM objects in it."""

    story_id: str
    slug: str
    text: str
    languages: tuple[str, ...]
    shown: str
    #: Which draft versions this card was built from, so a tap can tell whether
    #: it is still acting on the text the reviewer actually read.
    fingerprint: str


def build_card(session: Session, slug: str, language: str | None = None) -> Card | None:
    """One story rendered for one screen, as plain data.

    Everything ORM-shaped stays inside the caller's session: an earlier version
    returned the `Story` itself and read its attributes after the session had
    closed, which is a `DetachedInstanceError` waiting for the first story whose
    relationship had not been loaded yet.
    """
    entry = next((e for e in review_queue(session) if e.slug == slug), None)
    story = session.scalar(select(Story).where(Story.slug == slug))
    if entry is None or story is None:
        return None

    drafts = newest_drafts(story)
    if not drafts:
        return None
    shown = language if language in drafts else ("de" if "de" in drafts else sorted(drafts)[0])
    draft = drafts[shown]
    fingerprint = draft_fingerprint(drafts)

    # The rendered markdown opens with the headline, which the card header
    # already shows. On a phone that is the first two lines of a small screen
    # spent saying the same thing twice.
    body = draft.output_md
    if body.startswith("# "):
        body = body.split("\n", 1)[1].lstrip("\n") if "\n" in body else ""
    if len(body) > MAX_BODY:
        body = body[:MAX_BODY].rsplit("\n", 1)[0] + "\n\n[...] gekuerzt"

    # Why a human is looking at this at all -- first, before the text, because
    # on a phone the reason is what decides whether the text gets read.
    raised = ""
    if entry.verdict == "raise":
        issues = "".join(f"\n- {issue}" for issue in entry.issues[:4])
        raised = f"VORGELEGT: {entry.reason or 'ohne Begruendung'}{issues}\n\n"
    header = (
        f"{raised}{draft.headline or story.slug}\n"
        f"{story.newsroom_count} Redaktionen - {story.article_count} Artikel - "
        f"{'/'.join(entry.languages)}\n"
        f"[ {shown.upper()} ]"
    )
    return Card(
        story_id=str(story.id),
        slug=slug,
        text=f"{header}\n\n{body}",
        languages=entry.languages,
        shown=shown,
        fingerprint=fingerprint,
    )


def is_quiet(hour: int, start: int, until: int) -> bool:
    """Whether `hour` falls inside the do-not-disturb window.

    Written as its own function because the interesting case is the one that
    wraps midnight: 22 to 8 is not `22 <= h < 8`, which is never true. A window
    that does not wrap (say 1 to 5) is the ordinary comparison, and start ==
    until means no quiet hours at all rather than all of them.
    """
    if start == until:
        return False
    if start > until:
        return hour >= start or hour < until
    return start <= hour < until


def nudge_due(*, idle_seconds: float, interval_hours: float, quiet: bool) -> bool:
    """Whether to offer a story unprompted.

    `interval_hours` of 0 disables nudging, which is the setting that restores
    the bot's original reply-only behaviour.
    """
    if interval_hours <= 0 or quiet:
        return False
    return idle_seconds >= interval_hours * 3600


def _keyboard(card: Card) -> dict[str, Any]:
    """Approve, reject, skip -- plus the other languages.

    Approving publishes every language, so the others are one tap away: it would
    be dishonest to make approving three languages easy and reading two of them
    hard.
    """
    others = [code for code in card.languages if code != card.shown]
    # Only Freigeben and Ablehnen carry the fingerprint. "Spaeter" and "read in
    # another language" are harmless on a stale card -- one skips, the other
    # displays -- and spending payload bytes to guard them would buy nothing.
    rows: list[list[dict[str, str]]] = [
        [
            {"text": "Freigeben", "callback_data": f"a:{card.story_id}:{card.fingerprint}"},
            {"text": "Ablehnen", "callback_data": f"r:{card.story_id}:{card.fingerprint}"},
        ],
        [{"text": "Spaeter", "callback_data": f"s:{card.story_id}"}],
    ]
    if others:
        rows.insert(
            1,
            [
                {"text": f"{code.upper()} lesen", "callback_data": f"l:{code}:{card.story_id}"}
                for code in others
            ],
        )
    for row in rows:
        for button in row:
            assert len(button["callback_data"].encode()) <= CALLBACK_LIMIT, button
    return {"inline_keyboard": rows}


class Bot:
    def __init__(self, settings: Settings) -> None:
        token = settings.telegram_bot_token
        if token is None:
            # Not configured is not a failure: the bot is simply off, and a
            # container restarting forever would be noise rather than signal.
            log.info("telegram.disabled", reason="no token configured")
            raise SystemExit(0)
        self.allowed = settings.telegram_chat_allowlist
        if not self.allowed:
            raise SystemExit(
                "UNBUBBLE_TELEGRAM_ALLOWED_CHAT_IDS is empty. That is the whole "
                "authorisation model and these buttons publish to a live site, so "
                "refusing to start rather than answering everyone."
            )
        self.settings = settings
        self.base = f"{API}/bot{token.get_secret_value()}"
        self.client = httpx.Client(timeout=40.0)
        self.offset: int | None = None

    # -- transport ---------------------------------------------------------

    def _call(self, method: str, **payload: Any) -> Any:
        response = self.client.post(f"{self.base}/{method}", json=payload)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            # A card Telegram refused was treated as delivered and the review
            # flow moved on; the reviewer never saw the story.
            raise RuntimeError(f"telegram {method}: {data.get('description')}")
        return data.get("result")

    def send(self, chat_id: int, text: str, keyboard: dict[str, Any] | None = None) -> None:
        # No parse_mode on purpose. The syntheses contain markdown the model
        # wrote; Telegram's MarkdownV2 would need every stray underscore and
        # bracket escaped, and one missed character rejects the whole message.
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if keyboard:
            payload["reply_markup"] = keyboard
        self._call("sendMessage", **payload)

    # -- review flow -------------------------------------------------------

    def next_card(self, skip: set[str]) -> Card | None:
        """The next reviewable story, most-covered first.

        Only `ready` entries: a candidate story has not passed the newsroom gate,
        and approving one from a phone would publish a story that never
        qualified.
        """
        with session_scope() as session:
            # With auto-publish on, the LLM has already published what it did
            # not object to; a human is only asked about what it raised.
            # A raised *candidate* needs the human as much as a raised published
            # story: the gate promoted it, the triage objected, and nobody else
            # will look. The old `ready_only` rule rested on a wrong premise --
            # candidates have passed the gate; approval is what publishes them.
            for entry in review_queue(
                session,
                ready_only=not self.settings.review_auto_publish,
                raised_only=self.settings.review_auto_publish,
            ):
                if entry.slug in skip:
                    continue
                card = build_card(session, entry.slug)
                if card is not None:
                    return card
        return None

    def show_next(self, chat_id: int, skip: set[str], lead: str | None = None) -> None:
        card = self.next_card(skip)
        if card is None:
            self.send(chat_id, "Nichts mehr zu pruefen.")
            return
        # One message, not two. A nudge that arrives as a count followed by a
        # card is two notifications on a phone for one piece of work.
        text = f"{lead}\n\n{card.text}" if lead else card.text
        self.send(chat_id, text, _keyboard(card))

    def _slug_of(self, story_id: str) -> str | None:
        try:
            key = uuid.UUID(story_id)
        except ValueError:
            # Callback data is ours, but an old button in the chat history can
            # outlive a format change, and a crash loop is a poor answer to a
            # stale tap.
            return None
        with session_scope() as session:
            story = session.get(Story, key)
            return story.slug if story else None

    def handle_callback(self, callback: dict[str, Any], skip: set[str]) -> None:
        chat_id = int(callback["message"]["chat"]["id"])
        data = str(callback.get("data", ""))
        # Answer first, always: an unanswered callback leaves the button
        # spinning on the phone whatever happens next.
        self._call("answerCallbackQuery", callback_query_id=callback["id"])

        if data.startswith("s:"):
            slug = self._slug_of(data[2:]) if len(data) > 2 else None
            if slug:
                skip.add(slug)
            self.show_next(chat_id, skip)
            return

        if data.startswith("l:"):
            _prefix, code, story_id = data.split(":", 2)
            slug = self._slug_of(story_id)
            if slug is None:
                self.send(chat_id, "Story nicht gefunden.")
                return
            with session_scope() as session:
                card = build_card(session, slug, language=code)
            if card is None:
                self.send(chat_id, "Story nicht mehr in der Warteschlange.")
                return
            self.send(chat_id, card.text, _keyboard(card))
            return

        action, _, rest = data.partition(":")
        story_id, _, stamped = rest.partition(":")
        slug = self._slug_of(story_id)
        if slug is None:
            self.send(chat_id, "Story nicht gefunden.")
            return

        # Refuse to act on a card whose text has been superseded.
        #
        # A card is a photograph and its buttons act on live state, so a stale
        # one is not merely useless -- it is actively wrong. This exact
        # situation arose: a story was queued with an empty Perspektiven
        # section, the bug was fixed, the story was re-synthesised, and the old
        # card sat in the chat with an "Ablehnen" button that would have
        # rejected the *repaired* text and, with two attempts already recorded
        # against it, locked the story out of re-synthesis for good.
        #
        # The reviewer is shown the current version instead of being second
        # -guessed, because the decision they made was about text they can no
        # longer see.
        if stamped:
            with session_scope() as session:
                story = session.scalar(
                    select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
                )
                current = draft_fingerprint(newest_drafts(story)) if story else ""
            if current != stamped:
                self.send(
                    chat_id,
                    "Diese Karte ist nicht mehr aktuell -- die Story wurde seither neu "
                    "geschrieben. Hier ist die aktuelle Fassung:",
                )
                self.show_next(chat_id, skip)
                return

        if action == "a":
            result = approve_story(slug, self.settings.telegram_reviewer)
        elif action == "r":
            result = reject_story(slug, self.settings.telegram_reviewer, "rejected from Telegram")
        else:
            return
        skip.discard(slug)
        self.send(chat_id, result)
        self.show_next(chat_id, skip)

    def handle_message(self, message: dict[str, Any], skip: set[str]) -> None:
        chat_id = int(message["chat"]["id"])
        text = str(message.get("text", "")).strip()
        if text in {"/start", "/next", "/naechste"}:
            skip.clear()
            self.show_next(chat_id, skip)
        elif text == "/queue":
            with session_scope() as session:
                entries = review_queue(session)
            ready = [entry for entry in entries if entry.ready]
            lines = [f"{len(ready)} freigabebereit, {len(entries) - len(ready)} Kandidaten", ""]
            lines += [
                f"{entry.newsrooms} Red. - {'/'.join(entry.languages)} - {entry.slug}"
                for entry in ready[:15]
            ]
            self.send(chat_id, "\n".join(lines))
        else:
            self.send(chat_id, "/next zeigt die naechste Story, /queue die Warteschlange.")

    # -- loop --------------------------------------------------------------

    def _nudge(self, skip: set[str]) -> None:
        """Offer the next story unprompted, to every allowed chat.

        Only when something is actually waiting. `ready_only` matters here in a
        way it does not for `/next`: a candidate story has not passed the
        three-newsroom gate and cannot be published, so nudging about one would
        be asking for a decision that has no button.
        """
        with session_scope() as session:
            waiting = len(review_queue(session, ready_only=True))
        if not waiting:
            return
        # Respect a recent "Spaeter": re-offering a story the reviewer just set
        # aside is exactly the behaviour that gets a bot muted. If everything
        # ready has been skipped this session, there is nothing to say.
        if self.next_card(skip) is None:
            return
        lead = (
            f"{waiting} Storys warten auf Freigabe."
            if waiting > 1
            else "Eine Story wartet auf Freigabe."
        )
        for chat_id in sorted(self.allowed):
            self.show_next(chat_id, skip, lead=lead)
        log.info("telegram.nudged", waiting=waiting, chats=len(self.allowed))

    def run(self) -> int:
        log.info(
            "telegram.started",
            allowed_chats=len(self.allowed),
            nudge_hours=self.settings.telegram_nudge_hours,
        )
        skip: set[str] = set()
        zone = ZoneInfo(self.settings.telegram_timezone)
        # The clock starts at boot rather than at zero, so a restart -- or a
        # crash loop -- earns a full interval of silence instead of firing a
        # nudge the moment the container comes up.
        last_contact = time.monotonic()
        while True:
            quiet = is_quiet(
                datetime.now(zone).hour,
                self.settings.telegram_quiet_from_hour,
                self.settings.telegram_quiet_until_hour,
            )
            if nudge_due(
                idle_seconds=time.monotonic() - last_contact,
                interval_hours=self.settings.telegram_nudge_hours,
                quiet=quiet,
            ):
                # Reset before sending, not after: if `_nudge` raises, the clock
                # has still moved, so a persistent failure retries on the next
                # interval rather than on every poll.
                last_contact = time.monotonic()
                try:
                    self._nudge(skip)
                except Exception as exc:
                    log.exception("telegram.nudge_failed", error=str(exc))

            try:
                updates = (
                    self._call(
                        "getUpdates",
                        offset=self.offset,
                        timeout=25,
                        allowed_updates=[
                            "message",
                            "callback_query",
                        ],
                    )
                    or []
                )
            except httpx.HTTPError as exc:
                # A dropped long poll is normal; back off rather than exiting,
                # so a network blip does not silently end the review channel.
                log.warning("telegram.poll_failed", error=str(exc))
                time.sleep(5)
                continue

            for update in updates:
                self.offset = int(update["update_id"]) + 1
                chat = (
                    update.get("message", {}).get("chat")
                    or update.get("callback_query", {}).get("message", {}).get("chat")
                    or {}
                )
                chat_id = chat.get("id")
                if chat_id is None or int(chat_id) not in self.allowed:
                    # Not an error and not answered: an unknown chat gets
                    # silence, so the bot cannot be probed for what it is.
                    log.warning("telegram.rejected_chat", chat_id=chat_id)
                    continue
                # The reviewer is present. Restart the idle clock so an
                # active session is never interrupted by a nudge, and so the
                # next one lands an interval after they stop rather than an
                # interval after the last nudge.
                last_contact = time.monotonic()
                try:
                    if "callback_query" in update:
                        self.handle_callback(update["callback_query"], skip)
                    elif "message" in update:
                        self.handle_message(update["message"], skip)
                # One bad update must not end the review channel for the day.
                except Exception as exc:
                    log.exception("telegram.handler_failed", error=str(exc))
                    self.send(int(chat_id), f"Fehler: {type(exc).__name__}")


def main() -> int:
    return Bot(get_settings()).run()


if __name__ == "__main__":
    raise SystemExit(main())
