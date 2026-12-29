"""A local fake of the Google Calendar API (v3), enough for Themi's event writing.

    fake_gcal.add_calendar("erin@gmail.com", "Themi")   # one the family made by hand
    fake_gcal.fail("insert", 500, times=2)
    fake_gcal.lose_answer("insert")                     # it's done, but the answer never comes
    fake_gcal.events("erin@gmail.com", "Themi")         # what Cozyla would show
    fake_gcal.add_series("erin@gmail.com", start, end, "RRULE:FREQ=WEEKLY;COUNT=6")  # MV1

Requests are authorised with access tokens from the fake Google. Each address
has its own calendars. Event ids are checked the way Google checks them
(base32hex, 5 to 1024 characters). As in Google, a deleted event keeps its id:
inserting it again is a 409, and updating it brings it back.

MV1: a repeating event (one with `recurrence`: DAILY or WEEKLY, INTERVAL, COUNT, UNTIL and
EXDATE lines) is listed as its instances, ids `<series>_<UTC start>` as Google makes them.
An instance can be read, changed or deleted (cancelled) on its own; `instances` lists them;
`move` takes an event or a whole series to another calendar of the same address.
`sent_updates` keeps each call's `sendUpdates`.
"""

from __future__ import annotations

import json
import re
import threading
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from tests.fakes._server import BackgroundServer
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.snapshot import Snapshots
from themi_google.connectors.google import GoogleConfig

EVENT_ID = re.compile(r"[a-v0-9]{5,1024}")


@dataclass
class _Calendar:
    id: str
    summary: str
    time_zone: str
    access_role: str = "owner"
    events: dict[str, dict[str, Any]] = field(default_factory=dict)
    # MV1: a series' instances changed or cancelled one by one: series id -> instance id -> it
    exceptions: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)


class FakeGcal(Snapshots):
    SNAPSHOT = ("calendars", "_ids")  # D5a: what `make dev` keeps between runs

    def __init__(self, google: FakeGoogle) -> None:
        self.google = google
        self._lock = threading.Lock()
        self._ids = count(1)
        self.calendars: dict[str, dict[str, _Calendar]] = {}  # address -> id -> calendar
        self.failures: dict[str, list[int]] = {}
        self.lost: list[str] = []  # IN1: endpoints whose next answer never comes
        self.calls: list[tuple[str, str]] = []  # (endpoint, address)
        self.sent_updates: list[tuple[str, str]] = []  # MV1: (endpoint, sendUpdates)
        self.app = FastAPI()
        base = "/calendar/v3"
        self.app.add_api_route(f"{base}/users/me/calendarList", self._list, methods=["GET"])
        self.app.add_api_route(f"{base}/calendars", self._create_calendar, methods=["POST"])
        events = f"{base}/calendars/{{cid}}/events"
        self.app.add_api_route(events, self._insert, methods=["POST"])
        self.app.add_api_route(events, self._list_events, methods=["GET"])
        self.app.add_api_route(f"{events}/{{eid}}", self._get, methods=["GET"])
        self.app.add_api_route(f"{events}/{{eid}}", self._update, methods=["PUT"])
        self.app.add_api_route(f"{events}/{{eid}}", self._delete, methods=["DELETE"])
        self.app.add_api_route(f"{events}/{{eid}}/move", self._move, methods=["POST"])
        self.app.add_api_route(f"{events}/{{eid}}/instances", self._instances, methods=["GET"])
        self._background = BackgroundServer(self.app)

    @property
    def url(self) -> str:
        return self._background.url

    def config(self, base: GoogleConfig | None = None) -> GoogleConfig:
        return replace(base or self.google.config(), calendar_url=self.url)

    def start(self) -> None:
        self._background.start()

    def stop(self) -> None:
        self._background.stop()

    def reset(self) -> None:
        with self._lock:
            self.calendars = {}
            self.failures = {}
            self.lost = []
            self.calls = []
            self.sent_updates = []

    # ----- scripting ----------------------------------------------------------

    def add_calendar(self, address: str, summary: str, access_role: str = "owner") -> str:
        cal_id = f"c{next(self._ids)}@group.calendar.google.com"
        self._box(address)[cal_id] = _Calendar(cal_id, summary, "UTC", access_role)
        return cal_id

    def share(
        self, owner: str, calendar_id: str, address: str, access_role: str = "writer"
    ) -> None:
        """Another account reads (and, as a writer, changes) one of `owner`'s calendars: the
        same calendar, under that account's own role. MV2: a family calendar both adults
        read."""
        shared = self._box(owner)[calendar_id]  # its events are the same dicts
        self._box(address)[calendar_id] = replace(shared, access_role=access_role)

    def calendar(self, address: str, summary: str) -> _Calendar | None:
        return next((c for c in self._box(address).values() if c.summary == summary), None)

    def events(self, address: str, summary: str = "Themi") -> list[dict[str, Any]]:
        """The live (not deleted) events on a calendar, by start date."""
        cal = self.calendar(address, summary)
        if cal is None:
            return []
        live = [e for e in cal.events.values() if e.get("status") != "cancelled"]
        return sorted(live, key=lambda e: (e["start"].get("date", ""), e["id"]))

    def add_event(
        self,
        address: str,
        start: str,
        end: str,
        *,
        summary: str = "Something private",
        all_day: bool = False,
        transparency: str = "opaque",
        declined: bool = False,
        status: str = "confirmed",
        calendar: str = "primary",
        **extra: Any,
    ) -> str:
        """An event on someone's calendar (their primary one unless `calendar` is an id from
        `add_calendar`). `start`/`end`: RFC 3339, or dates. `extra`: more event fields
        (location, description, hangoutLink, extendedProperties...). Returns its id."""
        box = self._box(address)
        cal = box.get(calendar) or box.setdefault(
            "primary", _Calendar("primary", address, "UTC", "owner")
        )
        eid = f"e{next(self._ids)}"
        key = "date" if all_day else "dateTime"
        event: dict[str, Any] = {
            "id": eid,
            "summary": summary,
            "start": {key: start},
            "end": {key: end},
            "transparency": transparency,
            "status": status,
        }
        if declined:
            event["attendees"] = [{"email": address, "self": True, "responseStatus": "declined"}]
        cal.events[eid] = {**event, **extra}
        return eid

    def add_series(self, address: str, start: str, end: str, *rules: str, **kwargs: Any) -> str:
        """MV1: a repeating event from its first instance (`rules`: "RRULE:FREQ=WEEKLY;COUNT=4",
        "EXDATE:20261225T170000Z"). Returns the series' id."""
        zone = kwargs.pop("time_zone", "America/Los_Angeles")
        series = self.add_event(address, start, end, recurrence=list(rules), **kwargs)
        cal = self._box(address)[kwargs.get("calendar", "primary")]
        for edge in ("start", "end"):
            if "dateTime" in cal.events[series][edge]:
                cal.events[series][edge]["timeZone"] = zone
        return series

    def instance_id(self, series_id: str, start: str) -> str:
        """The id Google gives the instance of a series that starts at `start`."""
        return f"{series_id}_{_stamp(start)}"

    def find(self, address: str, event_id: str) -> tuple[str, dict[str, Any]] | None:
        """MV1: which calendar of theirs an event (or an instance) is on now, live, and it."""
        for cal in self._box(address).values():
            got = _get_event(cal, event_id)
            if got is not None and got.get("status") != "cancelled":
                return cal.id, got
        return None

    def live(self, address: str, calendar: str = "primary") -> list[dict[str, Any]]:
        """MV1: every live event on a calendar (by id), series as themselves."""
        cal = self._box(address).get(calendar)
        if cal is None:
            return []
        return sorted(
            (e for e in cal.events.values() if e.get("status") != "cancelled"),
            key=lambda e: e["id"],
        )

    def move_event(
        self, address: str, event_id: str, start: str, end: str, *, calendar: str = "primary"
    ) -> None:
        """Someone moved one of their events (F34f: its copy follows)."""
        event = self._box(address)[calendar].events[event_id]
        key = "date" if "date" in event["start"] else "dateTime"
        event["start"], event["end"] = {key: start}, {key: end}

    def delete_event(self, address: str, event_id: str, *, calendar: str = "primary") -> None:
        """Someone deleted one of their events (Google keeps it as cancelled)."""
        self._box(address)[calendar].events[event_id]["status"] = "cancelled"

    def fail(self, endpoint: str, status: int, *, times: int = 1) -> None:
        """The next `times` calls to `endpoint` fail.

        Endpoints: calendarList, create_calendar, insert, update, delete, list_events, get,
        move, instances.
        """
        self.failures.setdefault(endpoint, []).extend([status] * times)

    def lose_answer(self, endpoint: str) -> None:
        """IN1: the next call to `endpoint` (insert, update, delete) is carried out, and then
        answered as if it had failed."""
        self.lost.append(endpoint)

    def calls_to(self, endpoint: str) -> int:
        return sum(1 for e, _ in self.calls if e == endpoint)

    # ----- plumbing -----------------------------------------------------------

    def _answered(self, endpoint: str, answer: Response) -> Response:
        if endpoint in self.lost:
            self.lost.remove(endpoint)
            return _error(503, "The answer was lost")
        return answer

    def _box(self, address: str) -> dict[str, _Calendar]:
        """Someone's calendars; like a real account, there's always a primary one."""
        box = self.calendars.setdefault(address.lower(), {})
        box.setdefault("primary", _Calendar("primary", address, "UTC", "owner"))
        return box

    def _open(
        self, request: Request, endpoint: str
    ) -> tuple[dict[str, _Calendar] | None, JSONResponse | None]:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        address = self.google.state.access_tokens.get(token)
        self.calls.append((endpoint, address or "?"))
        if address is None:
            return None, _error(401, "Invalid Credentials")
        queued = self.failures.get(endpoint)
        if queued:
            return None, _error(queued.pop(0), "scripted failure")
        return self._box(address), None

    async def _list(self, request: Request) -> JSONResponse:
        box, error = self._open(request, "calendarList")
        if box is None:
            return error  # type: ignore[return-value]
        items = [
            {"id": c.id, "summary": c.summary, "accessRole": c.access_role}
            | ({"primary": True} if c.id == "primary" else {})
            for c in box.values()
        ]
        return JSONResponse({"items": items})

    async def _create_calendar(self, request: Request) -> JSONResponse:
        box, error = self._open(request, "create_calendar")
        if box is None:
            return error  # type: ignore[return-value]
        body = await request.json()
        cal_id = f"c{next(self._ids)}@group.calendar.google.com"
        box[cal_id] = _Calendar(cal_id, body["summary"], body.get("timeZone", "UTC"))
        return JSONResponse({"id": cal_id, "summary": body["summary"]})

    def _calendar(self, box: dict[str, _Calendar], cid: str) -> _Calendar | None:
        cal = box.get(cid)
        return cal if cal is not None and cal.access_role in ("owner", "writer") else None

    async def _insert(self, request: Request, cid: str) -> Response:
        box, error = self._open(request, "insert")
        if box is None:
            return error  # type: ignore[return-value]
        cal = self._calendar(box, cid)
        if cal is None:
            return _error(404, "Not Found")
        self._note_updates(request, "insert")
        event = await request.json()
        eid = event.get("id") or f"ev{next(self._ids):05d}"  # Google's own: long enough
        if not EVENT_ID.fullmatch(eid):
            return _error(400, "Invalid resource id value.")
        if eid in cal.events:
            return _error(409, "The requested identifier already exists.")
        cal.events[eid] = {**event, "id": eid, "status": event.get("status", "confirmed")}
        return self._answered("insert", JSONResponse(cal.events[eid]))

    async def _list_events(self, request: Request, cid: str) -> JSONResponse:
        box, error = self._open(request, "list_events")
        if box is None:
            return error  # type: ignore[return-value]
        cal = box.get(cid)
        if cal is None:
            return JSONResponse({"items": []})
        low = _when(request.query_params.get("timeMin", "1970-01-01T00:00:00Z"))
        high = _when(request.query_params.get("timeMax", "2999-01-01T00:00:00Z"))
        items: list[dict[str, Any]] = []
        for e in cal.events.values():
            if e.get("recurrence"):
                if e.get("status") != "cancelled":
                    items += _expand(cal, e, low, high, show_deleted=False)
            elif _overlaps(e, low, high):
                items.append(e)
        return JSONResponse({"items": [{**e, "etag": _etag(e)} for e in items]})

    async def _get(self, request: Request, cid: str, eid: str) -> JSONResponse:
        box, error = self._open(request, "get")
        if box is None:
            return error  # type: ignore[return-value]
        cal = box.get(cid)
        got = _get_event(cal, eid) if cal is not None else None
        if got is None:
            return _error(404, "Not Found")
        return JSONResponse({**got, "etag": _etag(got)})

    async def _update(self, request: Request, cid: str, eid: str) -> Response:
        box, error = self._open(request, "update")
        if box is None:
            return error  # type: ignore[return-value]
        cal = self._calendar(box, cid)
        if cal is None or _get_event(cal, eid, deleted=True) is None:
            return _error(404, "Not Found")
        asked = request.headers.get("If-Match")
        if asked and asked != _etag(_get_event(cal, eid) or {}):
            return _error(412, "Precondition Failed")
        event = await request.json()
        event.pop("etag", None)
        stored = {**event, "id": eid, "status": event.get("status", "confirmed")}
        if eid in cal.events:
            cal.events[eid] = stored
        else:  # one instance of a series, changed on its own
            series = eid.rsplit("_", 1)[0]
            cal.exceptions.setdefault(series, {})[eid] = stored
        return self._answered("update", JSONResponse(stored))

    async def _delete(self, request: Request, cid: str, eid: str) -> Response:
        box, error = self._open(request, "delete")
        if box is None:
            return error  # type: ignore[return-value]
        self._note_updates(request, "delete")
        cal = self._calendar(box, cid)
        got = _get_event(cal, eid, deleted=True) if cal is not None else None
        if cal is None or got is None:
            return _error(404, "Not Found")
        if got.get("status") == "cancelled":
            return _error(410, "Resource has been deleted")
        if eid in cal.events:
            cal.events[eid]["status"] = "cancelled"
        else:  # one instance of a series: cancelled on its own
            series = eid.rsplit("_", 1)[0]
            cal.exceptions.setdefault(series, {})[eid] = {**got, "status": "cancelled"}
        return self._answered("delete", Response(status_code=204))

    async def _move(self, request: Request, cid: str, eid: str) -> JSONResponse:
        box, error = self._open(request, "move")
        if box is None:
            return error  # type: ignore[return-value]
        self._note_updates(request, "move")
        source = self._calendar(box, cid)
        target = self._calendar(box, request.query_params.get("destination", ""))
        if source is None or target is None:
            return _error(404, "Not Found")
        if eid not in source.events:  # an instance can't move on its own
            return _error(400 if _get_event(source, eid) else 404, "Bad Request")
        if eid in target.events:
            return _error(409, "The requested identifier already exists.")
        if source.events[eid].get("eventType", "default") != "default":  # Google's rule (F102a)
            return _error(400, "This event can't be moved.", reason="eventTypeRestriction")
        target.events[eid] = source.events.pop(eid)
        if eid in source.exceptions:
            target.exceptions[eid] = source.exceptions.pop(eid)
        return JSONResponse(target.events[eid])

    async def _instances(self, request: Request, cid: str, eid: str) -> JSONResponse:
        box, error = self._open(request, "instances")
        if box is None:
            return error  # type: ignore[return-value]
        cal = box.get(cid)
        master = cal.events.get(eid) if cal is not None else None
        if cal is None or master is None or not master.get("recurrence"):
            return _error(404, "Not Found")
        low = _when(request.query_params.get("timeMin", "1970-01-01T00:00:00Z"))
        high = _when(request.query_params.get("timeMax", "2999-01-01T00:00:00Z"))
        deleted = request.query_params.get("showDeleted") == "true"
        return JSONResponse({"items": _expand(cal, master, low, high, show_deleted=deleted)})

    def _note_updates(self, request: Request, endpoint: str) -> None:
        self.sent_updates.append((endpoint, request.query_params.get("sendUpdates", "")))


def _etag(event: dict[str, Any]) -> str:
    """An event's version: another one whenever anything on it changes."""
    return f'"{zlib.crc32(json.dumps(event, sort_keys=True).encode())}"'


def _error(status: int, message: str, *, reason: str = "") -> JSONResponse:
    body: dict[str, Any] = {"code": status, "message": message}
    if reason:  # as Google gives it: errors[0].reason
        body["errors"] = [{"domain": "calendar", "reason": reason, "message": message}]
    return JSONResponse({"error": body}, status_code=status)


@pytest.fixture(scope="session")
def _fake_gcal_server(_fake_google_server: FakeGoogle) -> Iterator[FakeGcal]:
    server = FakeGcal(_fake_google_server)
    server.start()
    yield server
    server.stop()


@pytest.fixture
def fake_gcal(_fake_gcal_server: FakeGcal, fake_google: FakeGoogle) -> FakeGcal:
    _fake_gcal_server.reset()
    return _fake_gcal_server


def _when(value: str) -> datetime:
    """An RFC 3339 time or a plain date (as midnight UTC), for comparing."""
    if len(value) == 10:
        return datetime.fromisoformat(value).replace(tzinfo=UTC)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# ----- MV1: repeating events, as Google expands them -------------------------------------


def _start(event: dict[str, Any]) -> str:
    return event["start"].get("dateTime") or event["start"]["date"]


def _overlaps(event: dict[str, Any], low: datetime, high: datetime) -> bool:
    return (
        _when(event["end"].get("dateTime") or event["end"]["date"]) > low
        and _when(_start(event)) < high
    )


def _stamp(value: str) -> str:
    """An instance id's part after the series id: the UTC start, or the date."""
    if len(value) == 10:
        return value.replace("-", "")
    return _when(value).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _rule_time(value: str) -> datetime:
    """UNTIL or EXDATE: 20261231T170000Z, or 20261231 (midnight UTC)."""
    if "T" in value:
        return datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
    return datetime.strptime(value, "%Y%m%d").replace(tzinfo=UTC)


def _occurrences(master: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(instance stamp, start, end) of each occurrence of a series, EXDATEs left out."""
    rule: dict[str, str] = {}
    skipped: set[str] = set()
    for line in master.get("recurrence", []):
        head, _, body = line.partition(":")
        if head == "RRULE":
            rule = dict(part.split("=", 1) for part in body.split(";") if "=" in part)
        elif head.startswith("EXDATE"):
            skipped |= {_stamp_of(_rule_time(v), "T" not in v) for v in body.split(",")}
    all_day = "date" in master["start"]
    first, last = (
        _when(_start(master)),
        _when(master["end"].get("dateTime") or master["end"]["date"]),
    )
    length = last - first
    step = timedelta(
        days=(7 if rule.get("FREQ") == "WEEKLY" else 1) * int(rule.get("INTERVAL", "1"))
    )
    count = int(rule["COUNT"]) if "COUNT" in rule else None
    until = _rule_time(rule["UNTIL"]) if "UNTIL" in rule else None
    # Repeats keep the wall-clock time in the series' time zone, as Google does
    zone = master["start"].get("timeZone")
    tz = ZoneInfo(zone) if zone else first.tzinfo
    out: list[tuple[str, str, str]] = []
    local_first, n = first.astimezone(tz), 0
    while n < (count or 400):
        at = local_first + step * n
        if until is not None and at > until:
            break
        n += 1
        stamp = _stamp_of(at, all_day)
        if stamp not in skipped:
            if all_day:
                out.append((stamp, at.date().isoformat(), (at + length).date().isoformat()))
            else:
                z = _start(master).endswith("Z")
                out.append((stamp, _iso(at, z), _iso(at + length, z)))
    return out


def _stamp_of(at: datetime, all_day: bool) -> str:
    return at.strftime("%Y%m%d") if all_day else at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _iso(at: datetime, utc: bool) -> str:
    if utc:
        return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return at.isoformat()


def _instance(master: dict[str, Any], stamp: str, start: str, end: str) -> dict[str, Any]:
    key = "date" if "date" in master["start"] else "dateTime"
    body = {k: v for k, v in master.items() if k not in ("recurrence", "id")}
    return {
        **body,
        "id": f"{master['id']}_{stamp}",
        "recurringEventId": master["id"],
        "originalStartTime": {key: start},
        "start": {**master["start"], key: start},
        "end": {**master["end"], key: end},
    }


def _expand(
    cal: _Calendar, master: dict[str, Any], low: datetime, high: datetime, *, show_deleted: bool
) -> list[dict[str, Any]]:
    changed = cal.exceptions.get(master["id"], {})
    out: list[dict[str, Any]] = []
    for stamp, start, end in _occurrences(master):
        made = _instance(master, stamp, start, end)
        event = changed.get(made["id"], made)
        if event.get("status") == "cancelled" and not show_deleted:
            continue
        if _overlaps(event, low, high):
            out.append(event)
    return out


def _get_event(cal: _Calendar, eid: str, *, deleted: bool = True) -> dict[str, Any] | None:
    """An event by id, or one instance of a series (changed, cancelled or as made)."""
    if eid in cal.events:
        return cal.events[eid]
    series, _, stamp = eid.rpartition("_")
    master = cal.events.get(series)
    if not series or master is None or not master.get("recurrence"):
        return None
    changed = cal.exceptions.get(series, {}).get(eid)
    if changed is not None:
        return changed if deleted or changed.get("status") != "cancelled" else None
    for got, start, end in _occurrences(master):
        if got == stamp:
            return _instance(master, got, start, end)
    return None
