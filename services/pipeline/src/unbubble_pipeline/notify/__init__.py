"""Outbound channels. Currently one: Telegram."""

from unbubble_pipeline.notify.telegram import Telegram, send

__all__ = ["Telegram", "send"]
