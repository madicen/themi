"""Calendars at any service with CalDAV (IN9a, IN9b; the Themi Calendar Plan, "CalDAV").

- The person's calendars are found from the service's address by the standard's path (RFC 6764,
  4791): who they are there, where their calendars are kept, and which one new events go to.
- An event is a file with every date of it. Its id is the file's name, and the date for one of a
  series. Themi works out the dates itself (`ics.py`), and names a file it makes by its key, so
  a server refuses the second one of a retry.
- A change sends the version that was read, and is refused when someone else was first.
- The password goes only to the service's own addresses, encrypted, wherever a server points.
  Each address is looked up and checked by `themi.public`: one at home needs an admin's yes.

A server may write to an event's guests by itself, so `Can.quiet` is off and the hub asks first.
"""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

import httpx

from themi import clock
from themi.accounts import InvalidValue, LinkedAccount
from themi.calendars import ics, ics_write
from themi.calendars.event import Change, Draft, Event
from themi.calendars.series import Series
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
from themi.http import tls
from themi.public import AGENT, REDIRECTS, TIMEOUT, WHOLE, NotPublic, Public, Refused
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

MOST = 20 * 1024 * 1024  # of one answer
DAV, CAL = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"
SPACES = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:K="urn:ietf:params:xml:ns:carddav"'
)
FILE = {"Content-Type": "text/calendar; charset=utf-8"}


class AtHome(NotAnswering):
    """It's on the home network, and no admin has allowed it."""


class LeadsElsewhere(NotAnswering):
    """The server points somewhere that isn't its own, which doesn't get the password."""

    def __init__(self, host: str) -> None:
        super().__init__("it leads to another service")
        self.host = host


class NoCalendars(NotAnswering):
    """Something's there, and it isn't anyone's calendars."""


@dataclass(frozen=True)
class SignIn:
    start: str  # the address its calendars are found from
    name: str
    password: Secret
    domain: str = ""  # its own addresses are under this; empty: only the start's own host

    def owns(self, url: str) -> bool:
        parts, start = urlsplit(url), urlsplit(self.start)
        host, own = (parts.hostname or "").lower(), (self.domain or start.hostname or "").lower()
        return (
            parts.scheme == "https"
            and (host == own or host.endswith(f".{own}"))
            and (parts.port or 443) in (443, start.port or 443)
        )


@dataclass(frozen=True)
class Found:
    """Where a person's calendars are."""

    person: str  # who they are there, as an address
    home: str
    mine: frozenset[str]  # their email addresses
    main: str = ""  # the path of the calendar new events go to, when it says


@dataclass(frozen=True)
class Answer:
    status: int
    url: str
    body: bytes
    version: str


def typed_address(typed: str) -> str:
    """A calendar address as someone typed it. Raises `InvalidValue`, in words for them."""
    typed = typed.strip()
    if "://" not in typed:
        typed = f"https://{typed}"
    parts = urlsplit("")
    try:
        parts = urlsplit(typed)
        fine = bool(parts.hostname) and parts.username is None and (parts.port or 443) > 0
    except ValueError:
        fine = False
    if fine and parts.scheme == "http":
        raise InvalidValue("Themi only uses encrypted connections, so it starts with https://.")
    if not fine or parts.scheme != "https" or len(typed) > 1000 or any(c.isspace() for c in typed):
        raise InvalidValue("That isn't an address Themi can use. An example: cloud.example.org.")
    return typed


class Client:
    """One sign-in at one server."""

    def __init__(self, public: Public, sign_in: SignIn) -> None:
        self.public = public
        self.sign_in = sign_in

    async def ask(
        self,
        method: str,
        url: str,
        body: str | bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> Answer:
        """Whatever it answers, but for a refused sign-in and a failing server."""
        try:
            async with asyncio.timeout(WHOLE):
                answer = await self._ask(method, url, body, headers or {})
        except NotPublic:
            raise AtHome("the server is on the home network") from None
        except (Refused, httpx.HTTPError, TimeoutError) as exc:
            raise NotAnswering(f"the server didn't answer ({type(exc).__name__})") from None
        if answer.status == 401:
            raise AccessLost("the server refused the sign-in")
        if answer.status == 429 or answer.status >= 500:
            raise NotAnswering(f"the server answered {answer.status}")
        return answer

    async def _ask(
        self, method: str, url: str, body: str | bytes, headers: dict[str, str]
    ) -> Answer:
        who = f"{self.sign_in.name}:{self.sign_in.password.reveal()}".encode()
        async with httpx.AsyncClient(
            timeout=TIMEOUT, transport=self.public.transport, verify=tls(), trust_env=False
        ) as client:
            for _ in range(REDIRECTS + 1):
                if not self.sign_in.owns(url):  # before the password is anywhere near it
                    raise LeadsElsewhere(urlsplit(url).hostname or "another address")
                where, host, name = await self.public.checked(url)
                async with client.stream(
                    method, where, content=body,
                    headers={
                        "Host": host, "User-Agent": AGENT, "Accept-Encoding": "identity",
                        "Authorization": f"Basic {base64.b64encode(who).decode()}", **headers,
                    },
                    extensions={"sni_hostname": name},
                ) as response:  # fmt: skip
                    if response.status_code in (301, 302, 303, 307, 308):
                        url = urljoin(url, response.headers.get("location", ""))
                        continue
                    if response.headers.get("content-encoding", "identity") != "identity":
                        raise Refused("it's compressed")
                    said = bytearray()
                    async for chunk in response.aiter_raw():
                        said += chunk
                        if len(said) > MOST:
                            raise Refused("it's too much")
                    version = response.headers.get("etag", "")
                    return Answer(response.status_code, url, bytes(said), version)
        raise Refused("it leads on and on")

    async def props(self, url: str, wanted: str, depth: int = 0) -> list[tuple[str, Any]]:
        """Each address there with the properties it has, or nothing where there are none."""
        body = f"<D:propfind {SPACES}><D:prop>{wanted}</D:prop></D:propfind>"
        answer = await self.ask("PROPFIND", url, body, {**XML, "Depth": str(depth)})
        return listed(answer) if answer.status == 207 else []


XML = {"Content-Type": "application/xml; charset=utf-8"}


def listed(answer: Answer) -> list[tuple[str, Any]]:
    """A multi-status answer: (address, its properties)."""
    try:
        text = answer.body.decode("utf-8")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:  # none needs one, and it can unpack to more
            raise NotAnswering("the server's answer can't be read")
        tree = ElementTree.fromstring(text)
    except (ValueError, ElementTree.ParseError):
        raise NotAnswering("the server's answer can't be read") from None
    found: list[tuple[str, Any]] = []
    for response in tree.iter(f"{DAV}response"):
        href = response.findtext(f"{DAV}href") or ""
        props = ElementTree.Element("prop")
        for part in response.iter(f"{DAV}propstat"):
            if " 200" in (part.findtext(f"{DAV}status") or " 200"):
                for prop in part.iter(f"{DAV}prop"):
                    props.extend(list(prop))
                    break
        if href:
            found.append((urljoin(answer.url, href.strip()), props))
    return found


def href_of(props: Any, name: str) -> str:
    return (props.findtext(f"{name}/{DAV}href") or "").strip()


class CalDavCalendars:
    """One person's calendars (`themi.calendars.service.Calendars`). A calendar's id is its path,
    so a changed host in the database can't send the password anywhere."""

    def __init__(self, client: Client, tz: ZoneInfo, found: Found | None = None,
                 learned: Callable[[Found], None] = lambda found: None) -> None:  # fmt: skip
        self.client = client
        self.tz = tz
        self._found = found
        self._learned = learned

    # ----- finding them -----------------------------------------------------------------

    async def found(self) -> Found:
        if self._found is None:
            self._found = await self._find()
            self._learned(self._found)
        return self._found

    async def _find(self) -> Found:
        start = self.client.sign_in.start
        tries = [urljoin(start, "/.well-known/caldav"), urljoin(start, "/")]
        if urlsplit(start).path not in ("", "/"):
            tries.insert(0, start)
        for url in tries:
            for at, props in await self.client.props(url, "<D:current-user-principal/>"):
                if href := href_of(props, f"{DAV}current-user-principal"):
                    return await self._person(urljoin(at, href))
        raise NoCalendars("there are no calendars at that address")

    async def _person(self, person: str) -> Found:
        wanted = "<C:calendar-home-set/><C:calendar-user-address-set/><C:schedule-inbox-URL/>"
        for at, props in await self.client.props(person, wanted):
            home = href_of(props, f"{CAL}calendar-home-set")
            if not home:
                continue
            addresses = props.findall(f"{CAL}calendar-user-address-set/{DAV}href")
            mine = {(a.text or "").strip().lower().removeprefix("mailto:") for a in addresses}
            mine = {a for a in mine if "@" in a} | {self.client.sign_in.name.lower()}
            inbox = href_of(props, f"{CAL}schedule-inbox-URL")
            return Found(
                person, urljoin(at, home), frozenset(mine),
                await self._new_events_go(urljoin(at, inbox)) if inbox else "",
            )  # fmt: skip
        raise NoCalendars("there are no calendars at that address")

    async def _new_events_go(self, inbox: str) -> str:
        try:
            for _, props in await self.client.props(inbox, "<C:schedule-default-calendar-URL/>"):
                if href := href_of(props, f"{CAL}schedule-default-calendar-URL"):
                    return _path(urljoin(inbox, href))
        except AccessLost:
            raise
        except CalendarError as exc:  # it only says which one's first
            log.info("A calendar server didn't say where new events go (%s)", exc)
        return ""

    async def calendars(self) -> list[Calendar]:
        found = await self.found()
        wanted = (
            "<D:resourcetype/><D:displayname/><D:owner/><D:current-user-privilege-set/>"
            "<C:supported-calendar-component-set/>"
        )
        calendars: list[Calendar] = []
        for at, props in await self.client.props(found.home, wanted, depth=1):
            kinds = props.find(f"{DAV}resourcetype")
            if kinds is None or kinds.find(f"{CAL}calendar") is None:
                continue
            holds = props.findall(f"{CAL}supported-calendar-component-set/{CAL}comp")
            if holds and "VEVENT" not in {str(c.get("name", "")).upper() for c in holds}:
                continue  # a list of tasks
            if urlsplit(at).netloc != urlsplit(found.home).netloc:
                continue
            path = _path(at)
            name = " ".join((props.findtext(f"{DAV}displayname") or "").split())
            calendars.append(
                Calendar(path, name or unquote(path.rstrip("/").rsplit("/", 1)[-1]),
                         _access(props, urljoin(at, href_of(props, f"{DAV}owner") or "/"), found))
            )  # fmt: skip
        main = next(
            (c for c in calendars if c.id == found.main),
            next((c for c in calendars if c.writable), None),
        )
        return [replace(c, main=c is main) for c in calendars]

    async def _at(self, calendar_id: str) -> str:
        """A calendar's address, from its id."""
        found = await self.found()
        path = calendar_id
        if path == MAIN:
            path = found.main or next((c.id for c in await self.calendars() if c.main), "")
        if not path.startswith("/"):
            raise EventNotFound("there's no such calendar")
        parts = urlsplit(found.home)
        return f"{parts.scheme}://{parts.netloc}{path if path.endswith('/') else path + '/'}"

    # ----- reading ----------------------------------------------------------------------

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        found, url = await self.found(), await self._at(calendar_id)
        times = f'start="{_utc(starts)}" end="{_utc(ends)}"'
        answer = await self.client.ask(
            "REPORT",
            url,
            f"<C:calendar-query {SPACES}><D:prop><D:getetag/><C:calendar-data/></D:prop>"
            '<C:filter><C:comp-filter name="VCALENDAR"><C:comp-filter name="VEVENT">'
            f"<C:time-range {times}/></C:comp-filter></C:comp-filter></C:filter>"
            "</C:calendar-query>",
            {**XML, "Depth": "1"},
        )
        if answer.status == 404:
            raise EventNotFound("there's no such calendar")
        if answer.status != 207:
            raise NotAnswering(f"the server answered {answer.status}")
        files = [
            ics.File(_path(at).rsplit("/", 1)[-1], text, props.findtext(f"{DAV}getetag") or "")
            for at, props in listed(answer)
            if (text := props.findtext(f"{CAL}calendar-data"))
        ]
        try:
            told = await ics.read_files_apart(files, starts, ends, self.tz, found.mine)
        except ics.NotACalendar as exc:
            raise NotAnswering(str(exc)) from None
        if told.cut:
            log.warning("A calendar has more in it than Themi reads")
        return [e for e in told.events if e.starts < ends and e.ends > starts]

    async def _file(self, calendar_id: str, name: str) -> tuple[str, Answer]:
        url = f"{await self._at(calendar_id)}{_safe(name)}"
        answer = await self.client.ask("GET", url)
        if answer.status in (404, 410):
            raise EventNotFound("it's gone")
        _fine(answer)
        return url, answer

    async def get(self, calendar_id: str, event_id: str) -> Event:
        name, _, occurs = event_id.partition("#")
        _, answer = await self._file(calendar_id, name)
        text = answer.body.decode("utf-8", "replace")
        mine = (await self.found()).mine
        file = ics.File(name, text, answer.version)
        try:
            event = await ics.find_apart(file, occurs, self.tz, mine)
        except ics.NotACalendar as exc:
            raise NotAnswering(str(exc)) from None
        if event is None:
            raise EventNotFound("it's gone")
        return replace(event, original=text)

    # ----- writing ----------------------------------------------------------------------

    async def add(
        self, calendar_id: str, key: str, event: Draft, known_id: str = ""
    ) -> tuple[str, str]:
        """The key is the file's name and the event's UID. Asked to make it only if it isn't
        there; when it is, it's written over."""
        name = known_id or (key if key.endswith(".ics") else f"{key}.ics")
        uid = await self._made(
            calendar_id, name,
            lambda uid: ics_write.new_file(uid, event, clock.now()),
            lambda text: ics_write.written_whole(text, event, clock.now()),
        )  # fmt: skip
        return name, uid

    async def _made(
        self,
        calendar_id: str,
        name: str,
        new: Callable[[str], bytes],
        over: Callable[[str], bytes],
    ) -> str:
        """The file `name`, made by `new` (from its UID), or if it's there already, written over
        by `over` (from what it says). Its UID."""
        url, uid = f"{await self._at(calendar_id)}{_safe(name)}", name.removesuffix(".ics")
        for _ in range(2):
            body = await asyncio.to_thread(new, uid)
            made = await self.client.ask("PUT", url, body, {**FILE, "If-None-Match": "*"})
            if made.status != 412:
                _fine(made)
                return uid
            try:
                _, there = await self._file(calendar_id, name)
            except EventNotFound:  # removed just then
                continue
            text = there.body.decode("utf-8", "replace")
            _fine(await self._put(url, await asyncio.to_thread(over, text), there.version))
            return await asyncio.to_thread(ics_write.uid_of, text)
        raise NotAnswering("the server says it's there, and that it isn't")

    # ----- a series, whole (IN9d) ---------------------------------------------------------

    async def series(self, calendar_id: str, event_id: str) -> Series:
        name = event_id.partition("#")[0]
        _, answer = await self._file(calendar_id, name)
        text, mine = answer.body.decode("utf-8", "replace"), (await self.found()).mine
        return await asyncio.to_thread(ics_write.series_of, name, text, self.tz, mine)

    async def add_series(self, calendar_id: str, key: str, series: Series) -> str:
        name = f"{key}.ics"
        await self._made(
            calendar_id, name,
            lambda uid: ics_write.new_series(uid, series, clock.now()),
            lambda text: ics_write.series_written_whole(text, series, clock.now()),
        )  # fmt: skip
        return name

    def date_id(self, series_id: str, occurs: str) -> str:
        return ics.event_id(series_id, occurs)

    async def _put(self, url: str, body: bytes, version: str) -> Answer:
        answer = await self.client.ask("PUT", url, body, {**FILE, "If-Match": version or "*"})
        if answer.status == 412:
            raise ChangedMeanwhile("someone else changed it")
        return answer

    async def change(self, calendar_id: str, event: Event, change: Change) -> None:
        name, _, occurs = event.id.partition("#")
        url = f"{await self._at(calendar_id)}{_safe(name)}"
        body = await asyncio.to_thread(
            ics_write.changed, event.original, occurs, change, self.tz, clock.now()
        )
        _fine(await self._put(url, body, event.version))

    async def remove(self, calendar_id: str, event_id: str) -> None:
        name, _, occurs = event_id.partition("#")
        url = f"{await self._at(calendar_id)}{_safe(name)}"
        if not occurs:
            await self._delete(url)
            return
        for last in (False, True):
            try:
                _, there = await self._file(calendar_id, name)
            except EventNotFound:
                return
            text = there.body.decode("utf-8", "replace")
            body = await asyncio.to_thread(
                ics_write.without_date, text, occurs, self.tz, clock.now()
            )
            try:
                if body is None:
                    await self._delete(url, there.version)
                else:
                    _fine(await self._put(url, body, there.version))
            except ChangedMeanwhile:
                if last:
                    raise
                continue
            return

    async def _delete(self, url: str, version: str = "") -> None:
        answer = await self.client.ask(
            "DELETE", url, headers={"If-Match": version} if version else None
        )
        if answer.status == 412:
            raise ChangedMeanwhile("someone else changed it")
        if answer.status not in (404, 410):
            _fine(answer)

    async def move(self, calendar_id: str, event_id: str, to: str) -> str:
        raise CalendarError("an event is copied across there, not moved")

    async def make_calendar(self, name: str) -> str:
        found = await self.found()
        path = f"{found.home.rstrip('/')}/{quote(name.lower().replace(' ', '-'), safe='')}/"
        body = (
            f"<C:mkcalendar {SPACES}><D:set><D:prop><D:displayname>{escape(name)}</D:displayname>"
            '<C:supported-calendar-component-set><C:comp name="VEVENT"/>'
            "</C:supported-calendar-component-set></D:prop></D:set></C:mkcalendar>"
        )
        answer = await self.client.ask("MKCALENDAR", path, body, XML)
        if answer.status == 405:  # there's one at that address: theirs, or a try whose answer
            raise CalendarError("there's a calendar of that name already")  # was lost
        _fine(answer)
        return _path(path)


def _fine(answer: Answer) -> None:
    if answer.status in (404, 409, 410):
        raise EventNotFound("there's no such calendar")
    if not 200 <= answer.status < 300:
        raise CalendarError(f"the server answered {answer.status}")


def _access(props: Any, owner: str, found: Found) -> str:
    may = props.find(f"{DAV}current-user-privilege-set")
    if may is None:  # it doesn't say: a refusal will
        return "writer"
    names = {p.tag for each in may.iter(f"{DAV}privilege") for p in each}
    able = {f"{DAV}{n}" for n in ("all", "write", "write-content", "bind")}
    if not names & able:
        return "reader"
    return "owner" if _path(owner).rstrip("/") == _path(found.person).rstrip("/") else "writer"


def _path(url: str) -> str:
    return urlsplit(url).path


def _safe(name: str) -> str:
    """A file's name as it's put after its calendar's address: never a way out of it."""
    if not name or "/" in name or name in (".", "..") or "?" in name:
        raise EventNotFound("that isn't an event")
    return quote(name, safe="%@:!$&'()*+,;=~-._")


def _utc(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


class CalDavService:
    """Calendars at one company; or, without a `start`, wherever each account's owner typed in."""

    can = Can(write=True, make_calendar=True, series=True)

    def __init__(
        self,
        name: str,
        title: str,
        company: str,
        password: Callable[[int], Secret],
        public: Public,
        *,
        start: str = "",
        domain: str = "",
    ) -> None:
        self.name = name
        self.title = title
        self.company = company
        self.password = password
        self.public = public
        self.start = start
        self.domain = domain
        self._found: dict[tuple[int, str, str], Found] = {}

    def allowed(self, account: LinkedAccount) -> bool:
        return True

    def plans(self, account: LinkedAccount) -> bool:
        return True

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> CalDavCalendars:
        sign_in = SignIn(
            self.start or account.servers.get("calendars", ""),
            account.servers.get("name") or account.address,
            self.password(account.id),
            self.domain,
        )
        key = (account.id, sign_in.start, sign_in.name)

        def learned(found: Found) -> None:
            self._found[key] = found

        return CalDavCalendars(Client(self.public, sign_in), tz, self._found.get(key), learned)

    async def try_password(
        self, address: str, password: Secret, start: str = "", name: str = ""
    ) -> None:
        """Finds the calendars. Raises a `CalendarError`."""
        sign_in = SignIn(start or self.start, name or address, password, self.domain)
        theirs = CalDavCalendars(Client(self.public, sign_in), ZoneInfo("UTC"))
        if not await theirs.calendars():
            raise NoCalendars("there are no calendars at that address")
