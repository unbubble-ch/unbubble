"""The Telegram Bot API, as much of it as this product uses.

There were two of these -- the review bot's and the alerter's -- each with its
own httpx client, its own base URL and its own reading of the `ok` flag, which
is two places to get the same thing wrong. The one that mattered was the flag:
a message Telegram refused reads as HTTP 200 with `"ok": false`, and treating
that as delivered is how a card the reviewer never saw was counted as shown.

The channel is deliberately plain. No parse_mode: the syntheses contain
markdown the model wrote, and Telegram's MarkdownV2 would need every stray
underscore and bracket escaped, where one missed character rejects the whole
message.

Who may be messaged is not decided here. The allowlist is the review bot's
entire authorisation model and belongs with the policy that refuses to start
without one, not with the socket.
"""

from types import TracebackType
from typing import Any

import httpx
from pydantic import SecretStr

from unbubble_core.config import get_settings

API = "https://api.telegram.org"


class Telegram:
    """One bot token and the connection it speaks over.

    A long-lived instance for the polling bot, which holds a `getUpdates` call
    open for tens of seconds at a time; a short-lived one via `send` below for
    anything that has a single thing to say.
    """

    def __init__(self, token: SecretStr | str, *, timeout: float = 40.0) -> None:
        secret = token.get_secret_value() if isinstance(token, SecretStr) else token
        self.base = f"{API}/bot{secret}"
        self.client = httpx.Client(timeout=timeout)

    def __enter__(self) -> "Telegram":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self.client.close()

    def call(self, method: str, **payload: Any) -> Any:
        response = self.client.post(f"{self.base}/{method}", json=payload)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            # A card Telegram refused was treated as delivered and the review
            # flow moved on; the reviewer never saw the story.
            raise RuntimeError(f"telegram {method}: {data.get('description')}")
        return data.get("result")

    def send(self, chat_id: int, text: str, keyboard: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if keyboard:
            payload["reply_markup"] = keyboard
        self.call("sendMessage", **payload)


def send(chat_id: int, text: str, keyboard: dict[str, Any] | None = None) -> None:
    """Send one message over a connection that lives only for it.

    For callers with a single thing to say and no loop to hold a client open
    across -- the health alerter, which speaks every few hours at most.
    """
    token = get_settings().telegram_bot_token
    if token is None:
        raise RuntimeError("UNBUBBLE_TELEGRAM_BOT_TOKEN is not set; nothing can be sent")
    with Telegram(token, timeout=30.0) as telegram:
        telegram.send(chat_id, text, keyboard)
