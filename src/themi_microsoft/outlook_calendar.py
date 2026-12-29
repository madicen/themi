"""Outlook's calendars, as one of the calendar services (IN12; the Themi Calendar Plan, "Outlook").

- Reading asks for the calendar's view of a range, where Outlook has worked out each date of what
  repeats. Times are asked for and written in UTC, and a whole day as midnight to midnight.
- Outlook picks an event's id. Themi's key goes with it twice: as the `transactionId`, which stops
  a repeat sent by a retry, and in a hidden property with Themi's mark, by which the event is found
  again when an answer was lost (Microsoft doesn't say how long it remembers the first).
- The guests of an event always hear of a change or a deletion, so `Can.quiet` is off.
- A change goes to the version Themi read. Microsoft's page on changing an event doesn't mention
  asking for that, so besides asking, the version is looked at once more just before.
- A whole series isn't read or made here (`Can.series`), and its times aren't changed as one.
"""

from __future__ import annotations

import hashlib
import html
import secrets
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from themi.accounts import LinkedAccount
from themi.calendars.event import Change, Draft, Event, When, make
from themi.calendars.service import (
    MAIN,
    AccessLost,
    Calendar,
    CalendarError,
    Can,
    ChangedMeanwhile,
    EventNotFound,
    NotAnswering,
)
from themi_microsoft.graph import AccountGraph, Graph, GraphError, NotThere, OutOfStep, Refused
from themi_microsoft.sign_in import PROVIDER

# The hidden property's name, in a set of Themi's own: never change it, or Themi's events are
# strangers to it
MARK = "String {5b0f3c0e-6f0a-4b52-9d0c-7a1f2d6c4e31} Name themi"
WANTED = (
    "id,iCalUId,subject,start,end,isAllDay,isCancelled,isOrganizer,isOnlineMeeting,location,"
    "attendees,organizer,responseStatus,showAs,sensitivity,type,originalStart,changeKey,body"
)
WITH_MARK = f"singleValueExtendedProperties($filter=id eq '{MARK}')"
AS_TEXT = 'outlook.timezone="UTC", outlook.body-content-type="text"'
# How Exchange writes a meeting's shared id: this, the date of a repeating one, then the rest
GLOBAL_ID = "040000008200E00074C5B7101A82E008"
FOREIGN = b"vCal-Uid\x01\x00\x00\x00"  # what comes before an id that another service gave


@contextmanager
def _said_plainly() -> Generator[None]:
    try:
        yield
    except Refused as exc:
        raise AccessLost(str(exc)) from exc
    except NotThere as exc:
        raise EventNotFound(str(exc)) from exc
    except OutOfStep as exc:
        raise ChangedMeanwhile(str(exc)) from exc
    except GraphError as exc:
        raise NotAnswering(str(exc)) from exc


def shared_uid(said: str) -> str:
    """The id every copy of an event has, at any service. Exchange puts the date of one of a
    series into its own, and wraps an id that came from another service."""
    if not said.upper().startswith(GLOBAL_ID):
        return said
    whole = f"{said[:32]}00000000{said[40:]}"
    try:
        rest = bytes.fromhex(whole[80:])  # after when it was made, and how long the rest is
    except ValueError:
        return whole
    if rest.startswith(FOREIGN):
        return rest.removeprefix(FOREIGN).rstrip(b"\x00").decode("utf-8", "replace")
    return whole


def _edge(raw: dict[str, Any], whole_days: bool) -> When:
    said = str(raw["dateTime"])
    if whole_days:
        return date.fromisoformat(said[:10])
    return datetime.fromisoformat(said[:19]).replace(tzinfo=UTC)


def _occurs(raw: dict[str, Any], whole_days: bool) -> When | None:
    if raw.get("type") not in ("occurrence", "exception"):
        return None
    said = str(raw.get("originalStart") or "")
    if not said:
        return _edge(raw["start"], whole_days) if raw["type"] == "occurrence" else None
    return date.fromisoformat(said[:10]) if whole_days else datetime.fromisoformat(said)


def _kept_mark(raw: dict[str, Any]) -> tuple[str, str]:
    """Themi's key and mark on an event, or empty."""
    for prop in raw.get("singleValueExtendedProperties") or []:
        if str(prop.get("id", "")).lower() == MARK.lower():
            key, _, mark = str(prop.get("value") or "").partition("|")
            return key, mark
    return "", ""


def parse_event(raw: dict[str, Any], me: str, tz: ZoneInfo) -> Event:
    whole_days = bool(raw.get("isAllDay"))
    organizes = bool(raw.get("isOrganizer", True))
    others = {
        str((a.get("emailAddress") or {}).get("address") or "").lower()
        for a in raw.get("attendees") or []
        if a.get("type") != "resource"
    }
    if not organizes:  # who asked them is somebody else on it
        by = (raw.get("organizer") or {}).get("emailAddress") or {}
        others.add(str(by.get("address") or "").lower())
    text = str((raw.get("body") or {}).get("content") or "").replace("\r\n", "\n").strip()
    return make(
        str(raw["id"]), str(raw.get("subject") or ""),
        _edge(raw["start"], whole_days), _edge(raw["end"], whole_days), tz,
        uid=shared_uid(str(raw.get("iCalUId") or "")),
        occurs=_occurs(raw, whole_days),
        place=str((raw.get("location") or {}).get("displayName") or ""),
        notes=text,
        call_link=bool(raw.get("isOnlineMeeting")),
        free=raw.get("showAs") == "free",
        guests=len(others - {me.lower()}),
        organizes=organizes,
        repeats=raw.get("type") in ("occurrence", "exception", "seriesMaster"),
        mark=_kept_mark(raw)[1] or None,
        declined=(raw.get("responseStatus") or {}).get("response") == "declined",
        cancelled=bool(raw.get("isCancelled")),
        private=raw.get("sensitivity") in ("private", "confidential"),
        version=str(raw.get("changeKey") or ""),
        description=text,
        original=raw,
    )  # fmt: skip


def _times(starts: When, ends: When) -> dict[str, Any]:
    def edge(when: When) -> dict[str, str]:
        if isinstance(when, datetime):
            return {"dateTime": f"{when.astimezone(UTC):%Y-%m-%dT%H:%M:%S}", "timeZone": "UTC"}
        return {"dateTime": f"{when.isoformat()}T00:00:00", "timeZone": "UTC"}

    whole_days = not isinstance(starts, datetime)
    return {"start": edge(starts), "end": edge(ends), "isAllDay": whole_days}


def _body(key: str, event: Draft) -> dict[str, Any]:
    return {
        **({"sensitivity": "private"} if event.private else {}),
        "subject": event.title,
        "location": {"displayName": event.place},
        "body": {"contentType": "text", "content": event.notes},
        "showAs": "free" if event.free else "busy",
        **_times(event.starts, event.ends),
        "singleValueExtendedProperties": [{"id": MARK, "value": f"{key}|{event.mark}"}],
    }


def _calendar(calendar_id: str) -> str:
    if calendar_id == MAIN:
        return "/me/calendar"
    return f"/me/calendars/{quote(calendar_id, safe='')}"


def _event(event_id: str) -> str:
    return f"/me/events/{quote(event_id, safe='')}"


def _moment(when: datetime) -> str:
    return f"{when.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


class OutlookCalendars:
    """One person's calendars (`themi.calendars.service.Calendars`)."""

    def __init__(self, graph: AccountGraph, address: str, tz: ZoneInfo) -> None:
        self.graph = graph
        self.address = address
        self.tz = tz

    async def _all(self, path: str, params: dict[str, str], prefer: str = "") -> list[Any]:
        found: list[Any] = []
        page = await self.graph.get(path, {**params, "$top": "100"}, prefer)
        found += page.get("value", [])
        while page.get("@odata.nextLink"):
            page = await self.graph.get(str(page["@odata.nextLink"]), prefer=prefer)
            found += page.get("value", [])
        return found

    async def calendars(self) -> list[Calendar]:
        with _said_plainly():
            listed = await self._all(
                "/me/calendars", {"$select": "id,name,canEdit,isDefaultCalendar,owner"}
            )
        out: list[Calendar] = []
        for each in listed:
            owner = str((each.get("owner") or {}).get("address") or "").lower()
            main = bool(each.get("isDefaultCalendar"))
            theirs = main or not owner or owner == self.address.lower()
            access = ("owner" if theirs else "writer") if each.get("canEdit") else "reader"
            name = str(each.get("name") or "Calendar")
            out.append(Calendar(str(each["id"]), name, access, main))
        return out

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        with _said_plainly():
            found = await self._all(
                f"{_calendar(calendar_id)}/calendarView",
                {
                    "startDateTime": _moment(starts),
                    "endDateTime": _moment(ends),
                    "$select": WANTED,
                    "$expand": WITH_MARK,
                },
                AS_TEXT,
            )
        events = [parse_event(raw, self.address, self.tz) for raw in found]
        # Microsoft doesn't say whether one that ends as the range starts is in it
        return [e for e in events if not e.cancelled and e.starts < ends and e.ends > starts]

    async def _raw(self, event_id: str) -> dict[str, Any]:
        return await self.graph.get(
            _event(event_id), {"$select": WANTED, "$expand": WITH_MARK}, AS_TEXT
        )

    async def get(self, calendar_id: str, event_id: str) -> Event:
        with _said_plainly():
            return parse_event(await self._raw(event_id), self.address, self.tz)

    # ----- writing ----------------------------------------------------------------------------

    async def add(
        self, calendar_id: str, key: str, event: Draft, known_id: str = ""
    ) -> tuple[str, str]:
        body = _body(key, event)
        said = key if len(key) <= 60 else hashlib.sha256(key.encode()).hexdigest()
        with _said_plainly():
            there = known_id or await self._under(calendar_id, key)
            if there:
                try:
                    return self._made(await self.graph.send("PATCH", _event(there), body))
                except NotThere:
                    pass  # it was deleted since
            path = f"{_calendar(calendar_id)}/events"
            try:
                return self._made(
                    await self.graph.send("POST", path, {**body, "transactionId": said})
                )
            except OutOfStep:  # it remembers that key: from a try just now, or one since deleted
                there = await self._under(calendar_id, key)
            if there:
                return self._made(await self.graph.send("PATCH", _event(there), body))
            again = secrets.token_hex(16)
            return self._made(await self.graph.send("POST", path, {**body, "transactionId": again}))

    async def _under(self, calendar_id: str, key: str) -> str:
        """The id of the event Themi has there under `key`, by the hidden property."""
        said = key.replace("'", "''")
        found = await self.graph.get(
            f"{_calendar(calendar_id)}/events",
            {
                "$select": "id",
                "$filter": f"singleValueExtendedProperties/Any(ep: ep/id eq '{MARK}' and "
                f"startswith(ep/value, '{said}|'))",
            },
        )
        return next((str(e["id"]) for e in found.get("value", [])), "")

    @staticmethod
    def _made(answer: dict[str, Any]) -> tuple[str, str]:
        if not answer.get("id"):
            raise GraphError("Microsoft didn't say which event that is")
        return str(answer["id"]), shared_uid(str(answer.get("iCalUId") or ""))

    async def change(self, calendar_id: str, event: Event, change: Change) -> None:
        body: dict[str, Any] = {}
        if change.title is not None:
            body["subject"] = change.title
        if change.place is not None:
            body["location"] = {"displayName": change.place}
        if change.times is not None:
            if event.original.get("type") == "seriesMaster":
                raise CalendarError("a whole series can't be moved to another time there")
            body |= _times(*change.times)
        with _said_plainly():
            now = await self.graph.get(_event(event.id), {"$select": "id,changeKey,body"})
            if str(now.get("changeKey") or "") != event.version:
                raise ChangedMeanwhile("someone else changed it")
            if change.notes is not None:
                body["body"] = self._notes(event, change.notes, now)
            await self.graph.send(
                "PATCH", _event(event.id), body, version=str(now.get("@odata.etag") or "")
            )

    @staticmethod
    def _notes(event: Event, notes: str, now: dict[str, Any]) -> dict[str, str]:
        """What's added to a description goes after it as it stands, pictures, links and all: an
        online meeting stops being one if its part of the description is lost."""
        there = str((now.get("body") or {}).get("content") or "")
        is_html = str((now.get("body") or {}).get("contentType") or "").lower() == "html"
        if not is_html or not event.description:
            return {"contentType": "text", "content": notes}
        if not notes.startswith(event.description):
            if event.original.get("isOnlineMeeting"):
                raise CalendarError("its description holds its online meeting")
            return {"contentType": "text", "content": notes}
        more = html.escape(notes.removeprefix(event.description).strip("\n"))
        more = f"<div>{more.replace(chr(10), '<br>')}</div>"
        at = there.lower().rfind("</body>")
        whole = f"{there}{more}" if at < 0 else f"{there[:at]}{more}{there[at:]}"
        return {"contentType": "html", "content": whole}

    async def remove(self, calendar_id: str, event_id: str) -> None:
        with _said_plainly():
            try:
                await self.graph.send("DELETE", _event(event_id))
            except NotThere:
                return

    async def move(self, calendar_id: str, event_id: str, to: str) -> str:
        raise CalendarError("an event is copied across there, not moved")

    async def make_calendar(self, name: str) -> str:
        with _said_plainly():
            return str((await self.graph.send("POST", "/me/calendars", {"name": name}))["id"])


class OutlookCalendarService:
    name = PROVIDER
    title = "Outlook calendar"
    company = "Microsoft"
    can = Can(write=True, make_calendar=True)

    def __init__(self, graph: Graph) -> None:
        self.graph = graph

    def allowed(self, account: LinkedAccount) -> bool:
        return "calendar" in account.uses

    def plans(self, account: LinkedAccount) -> bool:
        return True

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> OutlookCalendars:
        return OutlookCalendars(self.graph.of(account.id), account.address, tz)
