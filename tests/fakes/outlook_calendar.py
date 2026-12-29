"""The calendars of the fake Microsoft (IN12): what Graph answers about one account's.

Outlook picks the ids, refuses a `transactionId` it has seen (even of an event since deleted),
writes to the guests of an event whenever it changes, and gives each date of a repeating event an
id and an `iCalUId` of its own. Themi's hidden property comes only when it's asked for.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from html import escape, unescape
from typing import Any
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr
from fastapi import Request
from fastapi.responses import JSONResponse, Response

GLOBAL_ID = "040000008200E00074C5B7101A82E008"
FILTER = re.compile(
    r"singleValueExtendedProperties/Any\(ep: ep/id eq '(.+)' and startswith\(ep/value, '(.+)'\)\)"
)
EXPAND = re.compile(r"singleValueExtendedProperties\(\$filter=id eq '(.+)'\)")


def global_id(uid: str, day: date | None = None) -> str:
    """How Exchange writes an id that another service gave, for one date of a series."""
    data = b"vCal-Uid\x01\x00\x00\x00" + uid.encode() + b"\x00"
    when = f"{day.year:04X}{day.month:02X}{day.day:02X}" if day else "0" * 8
    return f"{GLOBAL_ID}{when}{'0' * 32}{len(data).to_bytes(4, 'little').hex()}{data.hex()}".upper()


def _said(when: datetime | date) -> dict[str, str]:
    if isinstance(when, datetime):
        return {"dateTime": f"{when.astimezone(UTC):%Y-%m-%dT%H:%M:%S}.0000000", "timeZone": "UTC"}
    return {"dateTime": f"{when.isoformat()}T00:00:00.0000000", "timeZone": "UTC"}


def _moment(event: dict[str, Any], edge: str) -> datetime:
    return datetime.fromisoformat(event[edge]["dateTime"][:19]).replace(tzinfo=UTC)


@dataclass
class Calendars:
    address: str
    names: dict[str, tuple[str, bool]] = field(default_factory=dict)  # id: (name, can be written)
    events: dict[str, dict[str, Any]] = field(default_factory=dict)
    seen: set[str] = field(default_factory=set)  # every transactionId
    guests_told: int = 0
    lose: str = ""  # the next answer to this method is lost, once what it asked is done

    def __post_init__(self) -> None:
        self.main = self.add_calendar("Calendar")

    # ----- the person's side ------------------------------------------------------------

    def add_calendar(self, name: str, writable: bool = True) -> str:
        calendar_id = f"AQc/{secrets.token_hex(4)}="
        self.names[calendar_id] = (name, writable)
        return calendar_id

    def add(
        self,
        title: str,
        starts: datetime | date,
        ends: datetime | date,
        *,
        calendar: str = "",
        place: str = "",
        notes: str = "",
        guests: Sequence[str] = (),
        by: str = "",  # who asked them to it, when it isn't theirs
        response: str = "organizer",
        free: bool = False,
        call: bool = False,
        uid: str = "",
        repeats: Sequence[str] = (),
    ) -> str:
        """Its id; for one that repeats, the series'."""
        uid = uid or f"{secrets.token_hex(6)}@elsewhere.example"
        people = [*guests, *([self.address] if by else [])]
        body = f"<div>{escape(notes)}</div>" + ("<div id='meeting'>Join</div>" if call else "")
        event = {
            "subject": title,
            "start": _said(starts),
            "end": _said(ends),
            "isAllDay": not isinstance(starts, datetime),
            "location": {"displayName": place},
            "body": {"contentType": "html", "content": f"<html><body>{body}</body></html>"},
            "attendees": [{"type": "required", "emailAddress": {"address": g}} for g in people],
            "organizer": {"emailAddress": {"address": by or self.address}},
            "isOrganizer": not by,
            "responseStatus": {"response": response},
            "showAs": "free" if free else "busy",
            "isOnlineMeeting": call,
            "iCalUId": uid,
        }
        if not repeats:
            return self._keep(event, calendar)
        assert isinstance(starts, datetime) and isinstance(ends, datetime)
        master = self._keep({**event, "type": "seriesMaster", "iCalUId": global_id(uid)}, calendar)
        for at in _dates(starts, repeats):
            one = {
                **event, "type": "occurrence", "seriesMasterId": master, "start": _said(at),
                "end": _said(at + (ends - starts)), "iCalUId": global_id(uid, at.date()),
                "originalStart": f"{at.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}",
            }  # fmt: skip
            self._keep(one, calendar)
        return master

    def _keep(self, event: dict[str, Any], calendar: str = "") -> str:
        event_id = f"AAe/{len(self.events)}+{secrets.token_hex(4)}="
        self.events[event_id] = {
            "type": "singleInstance", "sensitivity": "normal", "isCancelled": False,
            "originalStart": None, "isOrganizer": True, "attendees": [], "isOnlineMeeting": False,
            "responseStatus": {"response": "organizer"},
            "organizer": {"emailAddress": {"address": self.address}},
            "iCalUId": f"{GLOBAL_ID}{'0' * 32}{secrets.token_hex(16)}".upper(),
            **event, "id": event_id, "calendar": calendar or self.main,
        }  # fmt: skip
        self._changed(event_id)
        return event_id

    def _changed(self, event_id: str) -> None:
        self.events[event_id]["changeKey"] = secrets.token_hex(6)

    def rewrite(self, event_id: str, **to: Any) -> None:
        self.events[event_id].update(to)
        self._changed(event_id)

    def dates_of(self, series: str) -> list[str]:
        return [i for i, e in self.events.items() if e.get("seriesMasterId") == series]

    # ----- Graph's --------------------------------------------------------------------------

    def answer(self, request: Request, path: str, body: dict[str, Any]) -> Response | None:
        """None when it isn't about calendars."""
        method, losing = request.method, self.lose
        answer = self._answer(request, path, body)
        if answer is not None and losing == method and answer.status_code < 300:
            self.lose = ""
            return _refused(504, "gatewayTimeout")
        return answer

    def _answer(self, request: Request, path: str, body: dict[str, Any]) -> Response | None:
        asked, prefer = request.query_params, request.headers.get("Prefer", "")
        if path == "me/calendars":
            if request.method == "POST":
                made = self.add_calendar(body["name"])
                return JSONResponse({"id": made, "name": body["name"]}, 201)
            return JSONResponse({"value": [
                {"id": i, "name": name, "canEdit": writable, "isDefaultCalendar": i == self.main,
                 "owner": {"address": self.address.title() if writable else "office@x.example"}}
                for i, (name, writable) in self.names.items()
            ]})  # fmt: skip
        if path.startswith("me/events/"):
            return self._one(request, path.removeprefix("me/events/"), body)
        found = re.fullmatch(r"me/calendar(?:s/(.+=))?/(calendarView|events)", path)
        if found is None:
            return None
        calendar = found[1] or self.main
        if calendar not in self.names:
            return _refused(404, "ErrorItemNotFound")
        if request.method == "POST":
            if body["transactionId"] in self.seen:
                return _refused(409, "ErrorDuplicateTransactionId")
            self.seen.add(body.pop("transactionId"))
            return JSONResponse(self._shown(self._keep(body, calendar), asked, prefer), 201)
        here = [e for e in self.events.values() if e["calendar"] == calendar]
        if found[2] == "events":
            by = FILTER.fullmatch(asked["$filter"])
            assert by is not None, asked["$filter"]
            here = [e for e in here if e["type"] in ("singleInstance", "seriesMaster")
                    and _property(e, by[1]).lower().startswith(by[2].lower())]  # fmt: skip
            return JSONResponse({"value": [self._shown(e["id"], asked, prefer) for e in here]})
        low, high = (datetime.fromisoformat(asked[k]) for k in ("startDateTime", "endDateTime"))
        # Ones that only touch the range too: Microsoft doesn't say
        here = [e for e in here if e["type"] != "seriesMaster"
                and _moment(e, "start") <= high and _moment(e, "end") >= low]  # fmt: skip
        size = min(int(asked.get("$top", 10)), 3)  # a small page, so there's always a next one
        done = int(asked.get("$skip", 0))
        value = [self._shown(e["id"], asked, prefer) for e in here[done : done + size]]
        page: dict[str, Any] = {"value": value}
        if here[done + size :]:
            after = request.url.include_query_params(**{"$skip": done + size})
            page["@odata.nextLink"] = str(after)
        return JSONResponse(page)

    def _one(self, request: Request, event_id: str, body: dict[str, Any]) -> Response:
        event = self.events.get(event_id)
        if event is None:
            return _refused(404, "ErrorItemNotFound")
        if request.method == "DELETE":
            self.guests_told += bool(event["attendees"])
            del self.events[event_id]
            return Response(status_code=204)
        if request.method == "PATCH":
            wanted = request.headers.get("If-Match")
            if wanted and wanted != f'W/"{event["changeKey"]}"':
                return _refused(412, "ErrorIrresolvableConflict")
            self.guests_told += bool(event["attendees"])
            if event["type"] == "occurrence":
                body = {**body, "type": "exception"}
            self.rewrite(event_id, **body)
        shown = self._shown(event_id, request.query_params, request.headers.get("Prefer", ""))
        return JSONResponse(shown)

    def _shown(self, event_id: str, asked: Any, prefer: str) -> dict[str, Any]:
        event = self.events[event_id]
        wanted = asked.get("$select")
        names = wanted.split(",") if wanted else [k for k in event if k != "calendar"]
        out = {k: event.get(k) for k in names if k != "singleValueExtendedProperties"}
        if "body" in out and 'body-content-type="text"' in prefer:
            text = re.sub(r"<[^>]+>", "", event["body"]["content"].replace("</div>", "\r\n"))
            out["body"] = {"contentType": "text", "content": unescape(text)}
        expand = EXPAND.fullmatch(asked.get("$expand", ""))
        if expand and (value := _property(event, expand[1])):
            out["singleValueExtendedProperties"] = [{"id": expand[1], "value": value}]
        return {**out, "id": event_id, "@odata.etag": f'W/"{event["changeKey"]}"'}


def _property(event: dict[str, Any], name: str) -> str:
    props = event.get("singleValueExtendedProperties") or []
    return next((p["value"] for p in props if p["id"] == name), "")


def _dates(starts: datetime, lines: Sequence[str]) -> list[datetime]:
    zone = starts.tzinfo
    assert isinstance(zone, ZoneInfo)
    (rule,) = (line.removeprefix("RRULE:") for line in lines if line.startswith("RRULE:"))
    skipped = {
        datetime.strptime(line.removeprefix("EXDATE:"), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        for line in lines
        if line.startswith("EXDATE:")
    }
    dates = [d.replace(tzinfo=zone) for d in rrulestr(rule, dtstart=starts.replace(tzinfo=None))]
    return [d for d in dates if d.astimezone(UTC) not in skipped]


def _refused(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": code}}, status)
