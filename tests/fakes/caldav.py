"""A CalDAV server (IN9a) on the public internet, as an httpx transport: finding a person's
calendars, reading, and files that only change when the version matches.

    fake = FakeCalDav()
    fake.accounts["erin@fastmail.example"] = "app-password"
    path = fake.calendar("Home")
    fake.public()                     # a `themi.public.Public` on it

Its moods: `down`, `refusing`, `lose` (does what it's asked and never answers), and `rewrites`
(keeps a file in its own way, without what it doesn't know).
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

import httpx

from themi.public import Public

PUBLIC = "93.184.216.34"
HOST = "caldav.fastmail.com"
PERSON = "/dav/principals/user/erin/"
HOME = "/dav/calendars/user/erin/"
INBOX = f"{HOME}Inbox/"
CONTACTS = "/dav/addressbooks/user/erin/"  # IN13


@dataclass
class Kept:
    name: str
    files: dict[str, tuple[int, str]] = field(default_factory=dict[str, tuple[int, str]])
    writable: bool = True
    holds: str = "VEVENT"


class FakeCalDav:
    def __init__(self, host: str = HOST) -> None:
        self.host = host
        self.accounts: dict[str, str] = {}
        self.address = "erin@fastmail.example"
        self.calendars: dict[str, Kept] = {}
        self.main = self.calendar("Home")
        self.books: dict[str, list[str]] = {}  # address books; none: no CardDAV
        self.searched: list[str] = []
        self.places: dict[str, list[str]] = {}  # what DNS says; public unless it's here
        self.redirects: dict[str, str] = {
            "/.well-known/caldav": "/dav/",
            "/.well-known/carddav": "/dav/",
        }
        self.person = PERSON
        self.asked: list[tuple[str, str, str]] = []  # (method, host, path)
        self.passwords: list[tuple[str, str]] = []  # (host, the password it was sent)
        self.down = False
        self.refusing = False
        self.lose = ""  # the next of this method
        self.failing: dict[str, int] = {}  # how many more of each method fail
        self.rewrites = False
        self.makes_calendars = True
        self._version = 0

    # ----- the person's side -----

    def calendar(self, name: str, *, writable: bool = True, holds: str = "VEVENT") -> str:
        path = f"{HOME}{name.lower()}/"
        self.calendars[path] = Kept(name, writable=writable, holds=holds)
        return path

    def put(self, name: str, text: str, calendar: str = "") -> str:
        self._version += 1
        self.calendars[calendar or self.main].files[name] = (self._version, text)
        return name

    def card(self, *lines: str, book: str = "Personal") -> None:
        text = "\r\n".join(["BEGIN:VCARD", "VERSION:3.0", *lines, "END:VCARD", ""])
        self.books.setdefault(f"{CONTACTS}{book.lower()}/", []).append(text)

    def text(self, name: str, calendar: str = "") -> str:
        return self.calendars[calendar or self.main].files[name][1]

    # ----- how Themi reaches it -----

    async def _resolve(self, host: str) -> list[str]:
        return self.places.get(host, [PUBLIC])

    def public(self) -> Public:
        return Public(self._resolve, httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        said = self._said(request)
        return httpx.Response(
            said.status_code, headers=said.headers, stream=httpx.ByteStream(said.content)
        )

    def _said(self, request: httpx.Request) -> httpx.Response:
        host, method = request.headers["host"], request.method
        path = request.url.raw_path.decode().split("?")[0]
        name, _, password = (
            base64.b64decode(request.headers["authorization"].split()[1]).decode().partition(":")
        )
        self.asked.append((method, host, path))
        self.passwords.append((host, password))
        if self.down:
            raise httpx.ConnectError("refused")
        if self.refusing or self.accounts.get(name) != password:
            return httpx.Response(401)
        if path in self.redirects:
            return httpx.Response(301, headers={"location": self.redirects[path]})
        if self.failing.get(method, 0):
            self.failing[method] -= 1
            return httpx.Response(503)
        answer = self._answer(method, path, request)
        if self.lose == method:
            self.lose = ""
            raise httpx.ReadTimeout("nothing came back")
        return answer

    def _answer(self, method: str, path: str, request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        if method == "PROPFIND":
            return self._propfind(path, request.headers["depth"])
        if method == "REPORT":
            return self._report(path, body)
        if method == "MKCALENDAR":
            if not self.makes_calendars:
                return httpx.Response(403)
            if path in self.calendars:
                return httpx.Response(405)
            named = re.search(r"<D:displayname>(.*?)</D:displayname>", body)
            self.calendars[path] = Kept(named[1] if named else path)
            return httpx.Response(201)
        folder, _, file = path.rpartition("/")
        calendar = self.calendars.get(f"{folder}/")
        if calendar is None:
            return httpx.Response(404 if method in ("GET", "DELETE") else 409)
        there = calendar.files.get(file)
        version = f'"{there[0]}"' if there else ""
        if method == "GET":
            if there is None:
                return httpx.Response(404)
            return httpx.Response(200, headers={"etag": version}, text=there[1])
        if not calendar.writable:
            return httpx.Response(403)
        if request.headers.get("if-none-match") == "*" and there:
            return httpx.Response(412)
        wanted = request.headers.get("if-match")
        if wanted and (not there or wanted not in ("*", version)):
            return httpx.Response(412 if there or method == "PUT" else 404)
        if method == "DELETE":
            if there is None:
                return httpx.Response(404)
            del calendar.files[file]
            return httpx.Response(204)
        assert method == "PUT", method
        assert body.count("BEGIN:VCALENDAR") == 1 and "UID:" in body
        if self.rewrites:
            body = re.sub(r"X-THEMI-MARK:.*\r\n", "", body).replace("//Themi//", "//Server//")
        self.put(file, body, f"{folder}/")
        return httpx.Response(204 if there else 201)

    def _propfind(self, path: str, depth: str) -> httpx.Response:
        if path == self.person:
            return _multi({
                path: (
                    f"<K:addressbook-home-set><D:href>{CONTACTS}</D:href></K:addressbook-home-set>"
                    if self.books else ""
                )
                + f"<C:calendar-home-set><D:href>{HOME}</D:href></C:calendar-home-set>"
                "<C:calendar-user-address-set><D:href>/dav/principals/user/erin/</D:href>"
                f"<D:href>mailto:{self.address}</D:href></C:calendar-user-address-set>"
                f"<C:schedule-inbox-URL><D:href>{INBOX}</D:href></C:schedule-inbox-URL>"
            })  # fmt: skip
        if path == INBOX:
            return _multi({
                path: "<C:schedule-default-calendar-URL>"
                f"<D:href>{self.main}</D:href></C:schedule-default-calendar-URL>"
            })  # fmt: skip
        if path == HOME and depth == "1":
            found = {
                HOME: "<D:resourcetype><D:collection/></D:resourcetype>",
                INBOX: "<D:resourcetype><D:collection/><C:schedule-inbox/></D:resourcetype>",
            }
            for at, kept in self.calendars.items():
                may = "<D:privilege><D:read/></D:privilege>"
                if kept.writable:
                    may += "<D:privilege><D:write/></D:privilege>"
                owner = self.person if kept.writable else "/dav/principals/user/school/"
                found[at] = (
                    "<D:resourcetype><D:collection/><C:calendar/></D:resourcetype>"
                    f"<D:displayname>{escape(kept.name)}</D:displayname>"
                    f"<D:owner><D:href>{owner}</D:href></D:owner>"
                    f"<D:current-user-privilege-set>{may}</D:current-user-privilege-set>"
                    "<C:supported-calendar-component-set>"
                    f'<C:comp name="{kept.holds}"/></C:supported-calendar-component-set>'
                )
            return _multi(found)
        if path == CONTACTS and depth == "1":
            kind = "<D:resourcetype><D:collection/>{}</D:resourcetype>"
            return _multi({CONTACTS: kind.format("")}
                          | {at: kind.format("<K:addressbook/>") for at in self.books})  # fmt: skip
        if path in ("/", "/dav/"):
            return _multi({
                path: "<D:current-user-principal>"
                f"<D:href>{self.person}</D:href></D:current-user-principal>"
            })  # fmt: skip
        return httpx.Response(404)

    def _report(self, path: str, body: str) -> httpx.Response:
        if "addressbook-query" in body:
            words = re.findall(r"<K:text-match[^>]*>(.*?)</K:text-match>", body)
            self.searched.append(" ".join(words))
            return _multi({
                f"{path}{n}.vcf": f"<K:address-data>{escape(card)}</K:address-data>"
                for n, card in enumerate(self.books[path])
                if all(w.lower() in card.lower() for w in words)
            })  # fmt: skip
        assert "time-range" in body and "calendar-data" in body
        calendar = self.calendars.get(path)
        if calendar is None:
            return httpx.Response(404)
        # More than was asked for, as some servers do: Themi keeps to its own times
        return _multi({
            f"{path}{name}": f'<D:getetag>"{version}"</D:getetag>'
            f"<C:calendar-data>{escape(text)}</C:calendar-data>"
            for name, (version, text) in calendar.files.items()
        })  # fmt: skip


def _multi(found: dict[str, str]) -> httpx.Response:
    responses = "".join(
        f"<D:response><D:href>{at}</D:href><D:propstat><D:prop>{props}</D:prop>"
        "<D:status>HTTP/1.1 200 OK</D:status></D:propstat><D:propstat><D:prop><D:quota/></D:prop>"
        "<D:status>HTTP/1.1 404 Not Found</D:status></D:propstat></D:response>"
        for at, props in found.items()
    )
    text = (
        '<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:" '
        f'xmlns:C="urn:ietf:params:xml:ns:caldav" '
        f'xmlns:K="urn:ietf:params:xml:ns:carddav">{responses}</D:multistatus>'
    )
    return httpx.Response(207, text=text)
