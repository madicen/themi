"""Google Calendar as one of the calendar services (IN5): `CalendarClient`'s calls as
`themi.calendars` asks them, and Google's JSON as an `Event`."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from themi.accounts import LinkedAccount
from themi.calendars.event import Event, When, from_html, make
from themi.calendars.service import AccessLost, Calendar, Can, NotAnswering
from themi.localtime import to_utc_iso
from themi_google.connectors.gcal.client import (
    CalendarAuthError,
    CalendarClient,
    CalendarNotFound,
)
from themi_google.connectors.gcal.client import CalendarError as GoogleCalendarError
from themi_google.connectors.gcal.sync import CalendarSync
from themi_google.connectors.google import TokenRevoked
from themi_google.connectors.google.accounts import SERVICE

MAIN = "primary"  # Google's name for an account's own calendar


@contextmanager
def _said_plainly() -> Generator[None]:
    try:
        yield
    except (TokenRevoked, CalendarAuthError) as exc:
        raise AccessLost(str(exc)) from exc
    except GoogleCalendarError as exc:
        raise NotAnswering(str(exc)) from exc


def _when(edge: dict[str, Any]) -> When | None:
    if "dateTime" in edge:
        return datetime.fromisoformat(edge["dateTime"].replace("Z", "+00:00"))
    return date.fromisoformat(edge["date"]) if "date" in edge else None


def parse_event(raw: dict[str, Any], tz: ZoneInfo) -> Event | None:
    """An event of Google's, or None for a cancelled one."""
    if raw.get("status") == "cancelled":
        return None
    starts, ends = _when(raw.get("start", {})), _when(raw.get("end", {}))
    if starts is None or ends is None:
        return None
    attendees = raw.get("attendees", [])
    return make(
        str(raw.get("id", "")),
        str(raw.get("summary") or ""),
        starts,
        ends,
        tz,
        uid=str(raw.get("iCalUID") or ""),
        occurs=_when(raw.get("originalStartTime") or {}),
        place=str(raw.get("location") or ""),
        notes=from_html(str(raw.get("description") or "")),
        call_link=bool(raw.get("hangoutLink") or raw.get("conferenceData")),
        free=raw.get("transparency") == "transparent",
        guests=sum(1 for a in attendees if not a.get("self") and not a.get("resource")),
        organizes=bool((raw.get("organizer") or {"self": True}).get("self")),
        repeats=bool(raw.get("recurringEventId") or raw.get("recurrence")),
        mark=(raw.get("extendedProperties") or {}).get("private", {}).get("themi"),
        declined=any(a.get("self") and a.get("responseStatus") == "declined" for a in attendees),
        version=str(raw.get("etag") or ""),
    )


class GoogleCalendars:
    """One person's calendars (`themi.calendars.service.Calendars`)."""

    def __init__(self, client: CalendarClient, tz: ZoneInfo) -> None:
        self.client = client
        self.tz = tz

    async def calendars(self) -> list[Calendar]:
        with _said_plainly():
            listed = await self.client.calendars()
        return [
            Calendar(
                str(c["id"]),
                str(c.get("summaryOverride") or c.get("summary") or c["id"]),
                str(c.get("accessRole") or "reader"),
                bool(c.get("primary")),
            )
            for c in listed
        ]

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        with _said_plainly():
            found = await self.client.list_events(calendar_id, to_utc_iso(starts), to_utc_iso(ends))
        return [e for raw in found if (e := parse_event(raw, self.tz)) is not None]

    async def get(self, calendar_id: str, event_id: str) -> Event | None:
        with _said_plainly():
            try:
                raw = await self.client.get_event(calendar_id, event_id)
            except CalendarNotFound:
                return None
        return parse_event(raw, self.tz)


class GoogleCalendarService:
    name = SERVICE
    title = "Google Calendar"
    main = MAIN
    can = Can(write=True, move=True, make_calendar=True, quiet=True, unique_ids=True)

    def __init__(self, sync: CalendarSync) -> None:
        self.sync = sync

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> GoogleCalendars:
        return GoogleCalendars(self.sync.client(account.id), tz)
