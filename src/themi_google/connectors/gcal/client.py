"""A small Google Calendar REST client (API v3) over `httpx`.

Only what Themi needs: the calendar list (to find the "Themi" calendar), making
a calendar, writing, updating and deleting events by id, and (MV1) moving an event to
another calendar and listing a repeating event's instances. Like the Gmail
client, a 401 drops the cached access token and retries once.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

from themi.http import tls
from themi.storage.secrets import Secret
from themi.usage import NO_TALLY, Tally

log = logging.getLogger(__name__)

TIMEOUT = 30.0

TokenSource = Callable[[], Awaitable[Secret]]


class CalendarError(Exception):
    pass


class CalendarAuthError(CalendarError):
    pass


class CalendarNotFound(CalendarError):
    pass


class CalendarConflict(CalendarError):
    """An event with that id already exists (possibly deleted)."""


class CalendarChanged(CalendarError):
    """The event is another version by now than the one sent (IN6a)."""


class CalendarClient:
    tally: Tally = NO_TALLY  # UC3: the Google meter, from GoogleAccounts

    def __init__(
        self, base_url: str, token: TokenSource, on_unauthorized: Callable[[], None]
    ) -> None:
        self.base = f"{base_url.rstrip('/')}/calendar/v3"
        self.token = token
        self.on_unauthorized = on_unauthorized

    async def calendars(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page: str | None = None
        while True:
            params = {"pageToken": page} if page else {}
            body = await self._request("GET", "/users/me/calendarList", params=params)
            items.extend(body.get("items", []))
            page = body.get("nextPageToken")
            if not page:
                return items

    async def create_calendar(self, name: str, timezone: str) -> dict[str, Any]:
        return await self._request(
            "POST", "/calendars", json={"summary": name, "timeZone": timezone}
        )

    async def get_event(self, calendar_id: str, event_id: str) -> dict[str, Any]:
        return await self._request("GET", f"{_events(calendar_id)}/{event_id}")

    async def update_event(
        self, calendar_id: str, event_id: str, event: dict[str, Any], *, version: str = ""
    ) -> dict[str, Any]:
        """The event as Google stored it. `version` (its etag as read): only if nobody has
        changed it since, else `CalendarChanged`."""
        headers = {"If-Match": version} if version else {}
        return await self._request(
            "PUT", f"{_events(calendar_id)}/{event_id}", json=event, headers=headers
        )

    async def insert_event(
        self, calendar_id: str, event: dict[str, Any], *, send_updates: str = ""
    ) -> dict[str, Any]:
        """The event as Google stored it (its id among the rest). `send_updates` (MV1):
        "all" tells its guests, "none" doesn't; "" leaves it to Google."""
        params = {"sendUpdates": send_updates} if send_updates else {}
        return await self._request("POST", _events(calendar_id), json=event, params=params)

    async def delete_event(
        self, calendar_id: str, event_id: str, *, send_updates: str = ""
    ) -> None:
        """Gone already (404, or 410 for deleted) counts as done. Deleting one instance of a
        repeating event cancels just that one."""
        params = {"sendUpdates": send_updates} if send_updates else {}
        with contextlib.suppress(CalendarNotFound):
            await self._request("DELETE", f"{_events(calendar_id)}/{event_id}", params=params)

    async def move_event(
        self, calendar_id: str, event_id: str, destination: str, *, send_updates: str = "none"
    ) -> dict[str, Any]:
        """MV1: an event (or a whole series) to another calendar of the same account. It keeps
        its id, its guests and its changed instances."""
        return await self._request(
            "POST",
            f"{_events(calendar_id)}/{event_id}/move",
            params={"destination": destination, "sendUpdates": send_updates},
        )

    async def instances(
        self,
        calendar_id: str,
        event_id: str,
        *,
        time_min: str = "",
        time_max: str = "",
        show_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        """MV1: a repeating event's instances, in [time_min, time_max) when given; cancelled
        ones too with `show_deleted`."""
        items: list[dict[str, Any]] = []
        page: str | None = None
        while True:
            params: dict[str, str] = {}
            if time_min:
                params["timeMin"] = time_min
            if time_max:
                params["timeMax"] = time_max
            if show_deleted:
                params["showDeleted"] = "true"
            if page:
                params["pageToken"] = page
            body = await self._request(
                "GET", f"{_events(calendar_id)}/{event_id}/instances", params=params
            )
            items.extend(body.get("items", []))
            page = body.get("nextPageToken")
            if not page:
                return items

    async def list_events(
        self, calendar_id: str, time_min: str, time_max: str
    ) -> list[dict[str, Any]]:
        """Events (single instances of repeating ones) overlapping [time_min, time_max)."""
        items: list[dict[str, Any]] = []
        page: str | None = None
        while True:
            params = {"timeMin": time_min, "timeMax": time_max, "singleEvents": "true"}
            if page:
                params["pageToken"] = page
            body = await self._request("GET", _events(calendar_id), params=params)
            items.extend(body.get("items", []))
            page = body.get("nextPageToken")
            if not page:
                return items

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        more: dict[str, str] = kwargs.pop("headers", {})
        for attempt in (1, 2):
            token = await self.token()
            try:
                async with httpx.AsyncClient(verify=tls(), timeout=TIMEOUT) as client:
                    response = await client.request(
                        method,
                        f"{self.base}{path}",
                        headers={**more, "Authorization": f"Bearer {token.reveal()}"},
                        **kwargs,
                    )
            except httpx.HTTPError as exc:
                raise CalendarError(
                    f"Google Calendar couldn't be reached ({type(exc).__name__})"
                ) from exc
            self.tally(response.status_code)
            if response.status_code == 401 and attempt == 1:
                self.on_unauthorized()
                continue
            return _result(response)
        raise AssertionError("unreachable")


def _events(calendar_id: str) -> str:
    return f"/calendars/{quote(calendar_id, safe='')}/events"


def _result(response: httpx.Response) -> dict[str, Any]:
    status = response.status_code
    if status in (200, 204):
        return response.json() if response.content else {}
    if status == 401:
        raise CalendarAuthError("Google Calendar refused the access token")
    if status in (404, 410):
        raise CalendarNotFound(response.request.url.path)
    if status == 409:
        raise CalendarConflict(response.request.url.path)
    if status == 412:
        raise CalendarChanged(response.request.url.path)
    reason = _reason(response)
    log.info(
        "Google Calendar returned HTTP %s%s for %s",
        status, f" ({reason})" if reason else "", response.request.url.path,
    )  # fmt: skip
    raise CalendarError(f"Google Calendar returned HTTP {status}")


def _reason(response: httpx.Response) -> str:
    """Google's reason code for a refusal (`errors[0].reason`, "eventTypeRestriction"), letters
    only: never its message, which can quote the event (F102a)."""
    try:
        errors = response.json().get("error", {}).get("errors") or []
        reason = str(errors[0].get("reason", "")) if errors else ""
    except (ValueError, AttributeError, TypeError):
        return ""
    return reason[:40] if reason.isalpha() else ""
