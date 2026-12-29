"""Google Calendar as one of the calendar services (IN5): `CalendarClient`'s calls as
`themi.calendars` asks them, and Google's JSON as an `Event`."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from themi.accounts import LinkedAccount
from themi.calendars.event import Change, Draft, Event, When, from_html, make
from themi.calendars.service import (
    AccessLost,
    Calendar,
    Can,
    ChangedMeanwhile,
    EventNotFound,
    NotAnswering,
)
from themi.localtime import to_utc_iso
from themi_google.connectors.gcal.client import (
    CalendarAuthError,
    CalendarChanged,
    CalendarClient,
    CalendarConflict,
    CalendarNotFound,
)
from themi_google.connectors.gcal.client import CalendarError as GoogleCalendarError
from themi_google.connectors.gcal.sync import CalendarSync
from themi_google.connectors.google import CALENDAR_SCOPES, TokenRevoked
from themi_google.connectors.google.accounts import SERVICE


@contextmanager
def _said_plainly() -> Generator[None]:
    try:
        yield
    except (TokenRevoked, CalendarAuthError) as exc:
        raise AccessLost(str(exc)) from exc
    except CalendarNotFound as exc:
        raise EventNotFound(str(exc)) from exc
    except CalendarChanged as exc:
        raise ChangedMeanwhile(str(exc)) from exc
    except GoogleCalendarError as exc:
        raise NotAnswering(str(exc)) from exc


def _when(edge: dict[str, Any]) -> When | None:
    if "dateTime" in edge:
        return datetime.fromisoformat(edge["dateTime"].replace("Z", "+00:00"))
    return date.fromisoformat(edge["date"]) if "date" in edge else None


def _edge(when: When, tz: ZoneInfo) -> dict[str, str]:
    if isinstance(when, datetime):
        return {"dateTime": when.astimezone(tz).isoformat(), "timeZone": str(tz)}
    return {"date": when.isoformat()}


def event_body(event: Draft, tz: ZoneInfo) -> dict[str, Any]:
    """An event of Themi's as Google takes it."""
    body: dict[str, Any] = {
        "summary": event.title,
        "location": event.place,
        "start": _edge(event.starts, tz),
        "end": _edge(event.ends, tz),
    }
    if event.notes:
        body["description"] = event.notes
    if event.free:
        body["transparency"] = "transparent"
    if event.mark:
        body["extendedProperties"] = {"private": {"themi": event.mark}}
    return body


def parse_event(raw: dict[str, Any], tz: ZoneInfo) -> Event | None:
    """An event of Google's, or None when it says no times (some cancelled ones don't)."""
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
        cancelled=raw.get("status") == "cancelled",
        private=raw.get("visibility") in ("private", "confidential"),
        version=str(raw.get("etag") or ""),
        description=str(raw.get("description") or ""),
        original=raw,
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
        events = (parse_event(raw, self.tz) for raw in found)
        return [e for e in events if e is not None and not e.cancelled]

    async def get(self, calendar_id: str, event_id: str) -> Event:
        with _said_plainly():
            event = parse_event(await self.client.get_event(calendar_id, event_id), self.tz)
        if event is None:
            raise EventNotFound("deleted")
        return event

    async def add(
        self, calendar_id: str, key: str, event: Draft, known_id: str = ""
    ) -> tuple[str, str]:
        """The key is the event's id. Updating comes first; an event that isn't there is
        inserted, and if that collides (one with that id was deleted) updating restores it."""
        event_id = known_id or key
        body = {**event_body(event, self.tz), "id": event_id, "status": "confirmed"}
        with _said_plainly():
            try:
                stored = await self.client.update_event(calendar_id, event_id, body)
            except CalendarNotFound:
                try:
                    stored = await self.client.insert_event(calendar_id, body)
                except CalendarConflict:
                    stored = await self.client.update_event(calendar_id, event_id, body)
        return event_id, str(stored.get("iCalUID") or f"{event_id}@google.com")

    async def change(self, calendar_id: str, event: Event, change: Change) -> None:
        body = dict(event.original)
        if change.title is not None:
            body["summary"] = change.title
        if change.place is not None:
            body["location"] = change.place
        if change.notes is not None:
            body["description"] = change.notes
        if change.times is not None:
            body["start"], body["end"] = (_edge(w, self.tz) for w in change.times)
        with _said_plainly():
            await self.client.update_event(calendar_id, event.id, body, version=event.version)

    async def remove(self, calendar_id: str, event_id: str) -> None:
        with _said_plainly():
            await self.client.delete_event(calendar_id, event_id)

    async def move(self, calendar_id: str, event_id: str, to: str) -> str:
        with _said_plainly():
            return str((await self.client.move_event(calendar_id, event_id, to))["id"])

    async def make_calendar(self, name: str) -> str:
        with _said_plainly():
            return str((await self.client.create_calendar(name, str(self.tz)))["id"])


class GoogleCalendarService:
    """Google answers to `MAIN` ("primary") by itself."""

    name = SERVICE
    title = "Google Calendar"
    company = "Google"
    can = Can(write=True, move=True, make_calendar=True, quiet=True, unique_ids=True)

    def __init__(self, sync: CalendarSync) -> None:
        self.sync = sync

    def allowed(self, account: LinkedAccount) -> bool:
        return account.allows(*CALENDAR_SCOPES)

    def plans(self, account: LinkedAccount) -> bool:
        return True

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> GoogleCalendars:
        return GoogleCalendars(self.sync.client(account.id), tz)
