"""The Umami API, as much of it as the reader statistics use.

Umami is our own service on the compose network, not a publisher, so this is
a plain httpx client rather than the polite crawler client: robots.txt and
per-host pacing are rules for reading other people's sites.

Every call here was checked against Umami seeded with known events
(docs/analytics.md, "How the numbers were checked"):

- `stats` counts page views and visitors, optionally for a path pattern;
- `values` counts *events* per value of one property, optionally narrowed by
  another property (`where`), so it answers "clicks", not "readers";
- `goal` counts distinct *visitors* who fired an event, with the same
  narrowing, so it answers "readers";
- `funnel` counts visitors reaching each step in order.

It reads with a view-only account. Nothing here can change the dashboard.

`goal` and `funnel` use the website-scoped GET endpoints Umami added in 3.4.
The POST /api/reports/* routes they replace still answer, through rewrites to
compatibility handlers, but Umami has announced their removal without a date.
"""

from __future__ import annotations

import json
from types import TracebackType
from typing import Any

import httpx
from pydantic import SecretStr

#: Umami's type code for a string property in a filter (`DATA_TYPE.string`).
_STRING = 1


class Umami:
    def __init__(
        self,
        base: str,
        website_id: str,
        username: str,
        password: SecretStr,
        *,
        timeout: float = 30.0,
    ) -> None:
        self.base = base.rstrip("/")
        self.website_id = website_id
        self.client = httpx.Client(timeout=timeout)
        response = self.client.post(
            f"{self.base}/api/auth/login",
            json={"username": username, "password": password.get_secret_value()},
        )
        response.raise_for_status()
        self.client.headers["Authorization"] = f"Bearer {response.json()['token']}"

    def __enter__(self) -> Umami:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.client.close()

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        response = self.client.get(
            f"{self.base}/api/websites/{self.website_id}/{path}", params=params
        )
        response.raise_for_status()
        return response.json()

    def stats(self, start_ms: int, end_ms: int, *, path_regex: str | None = None) -> dict[str, int]:
        params: dict[str, Any] = {"startAt": start_ms, "endAt": end_ms}
        if path_regex:
            params["path"] = f"re.{path_regex}"
        data = self._get("stats", params)
        return {key: int(data[key]) for key in ("pageviews", "visitors", "visits")}

    def values(
        self,
        start_ms: int,
        end_ms: int,
        event: str,
        prop: str,
        *,
        where: tuple[str, str] | None = None,
    ) -> dict[str, int]:
        params: dict[str, Any] = {
            "startAt": start_ms,
            "endAt": end_ms,
            "eventName": event,
            "propertyName": prop,
        }
        if where:
            params["epf0"] = _property_filter(*where)
        return {
            str(row["value"]): int(row["total"]) for row in self._get("event-data/values", params)
        }

    def goal(
        self, start_ms: int, end_ms: int, event: str, *, where: tuple[str, str] | None = None
    ) -> int:
        params: dict[str, Any] = {
            "startAt": start_ms,
            "endAt": end_ms,
            "type": "event",
            "value": event,
        }
        if where:
            params["epf0"] = _property_filter(*where)
        return int(self._get("goals/stats", params)["num"])

    def funnel(
        self, start_ms: int, end_ms: int, events: list[str], window_minutes: int
    ) -> list[int]:
        data = self._get(
            "funnels/stats",
            {
                "startAt": start_ms,
                "endAt": end_ms,
                "window": window_minutes,
                "steps": json.dumps([{"type": "event", "value": event} for event in events]),
            },
        )
        return [int(step["visitors"]) for step in data]


def _property_filter(name: str, value: str) -> str:
    return f"{_STRING}.eq.{name}.{value}"
