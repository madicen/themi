"""Mail at any service with IMAP and SMTP (IN8a, IN8b; the Themi Mail Plan, "IMAP and SMTP").

- Only the inbox is read. New mail is any number above the last one seen. The place to carry
  on from also holds the recent messages that were in the inbox, and which were unread, so
  what the person has read or put away since is told by looking at those again. A message
  that's gone was archived or deleted: IMAP can't say which, and it counts as archived.
- A message's id is its folder's numbering, its number and its folder. Moving it changes that,
  and when a server renumbers a folder the old ones mean nothing (`PlaceGone`); the hub then
  finds what it has by Message-ID.
- Archiving moves to the folder the server marks as its archive, else one called Archive, else
  a new one. A server that can't move one message without touching others isn't asked to.
- Sending goes over SMTP, and a copy goes in Sent if the service hasn't put one there.
- Servers someone typed in (IN8c) can be anywhere, so each is looked up first (`Reach`), and the
  connection goes to the address that was checked. One at home needs an admin to have allowed it.

IMAPClient waits for its answers, so each call runs in a worker thread, one at a time for
each account. The connection stays open between the calls of one poll; `rest` closes it.
"""

from __future__ import annotations

import asyncio
import imaplib
import json
import logging
import re
import smtplib
import socket
import ssl
import threading
from collections.abc import Callable, Collection, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.utils import getaddresses
from typing import Any, NamedTuple, Protocol, cast

from imapclient import IMAPClient, SocketTimeout
from imapclient.exceptions import IMAPClientAbortError, LoginError
from imapclient.imap4 import IMAP4WithTimeout
from imapclient.tls import IMAP4_TLS

from themi import clock
from themi.accounts import InvalidValue, LinkedAccount
from themi.http import tls
from themi.mail.message import Message
from themi.mail.raw import read_raw
from themi.mail.service import (
    AccessLost,
    Can,
    Changes,
    MailError,
    NotAnswering,
    PlaceGone,
    SlowDown,
    Started,
)
from themi.public import are_public
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)
# At debug the library logs what goes over the wire: people's mail
logging.getLogger("imapclient").setLevel(logging.INFO)

TIMEOUT: Any = SocketTimeout(connect=15, read=60)  # the library's types say only one number
INBOX = "INBOX"
FIRST_DAYS = timedelta(days=7)
FIRST_LIMIT = 200
WATCHED = 500  # how many of the inbox's newest are looked at again each time
WHOLE = 30 * 1024 * 1024  # a bigger message is read only this far
SEEN, DELETED = b"\\Seen", b"\\Deleted"
ARCHIVE, SENT = b"\\Archive", b"\\Sent"
SENT_NAMES = ("sent", "sent messages", "sent items", "sent mail")
# A refusal with one of these isn't about the password (RFC 5530)
NOT_THE_PASSWORD = ("[UNAVAILABLE]", "[INUSE]", "[SERVERBUG]", "[CONTACTADMIN]")
TOO_MUCH = ("[LIMIT]", "[OVERQUOTA]", "RATE LIMIT", "TOO MANY")


@dataclass(frozen=True)
class Servers:
    """Where one service's mail is read and sent. Always encrypted."""

    imap: str
    smtp: str
    imap_port: int = 993  # 143 turns encryption on after connecting (STARTTLS)
    smtp_port: int = 465  # and so does any other than this
    at: str = ""  # the address to connect to, once it's been checked

    @classmethod
    def read(cls, typed: Mapping[str, str]) -> Servers:
        """As someone typed them. Raises `InvalidValue`, in words for them."""
        names = [typed.get(key, "").strip().lower().rstrip(".") for key in ("imap", "smtp")]
        if not all(HOST.fullmatch(name) for name in names):
            raise InvalidValue("A server is a name such as imap.example.org, without https://.")
        ports = [typed.get(key, "").strip() for key in ("imap_port", "smtp_port")]
        if not all(p.isdecimal() and p.isascii() and 0 < int(p[:6]) < 65536 for p in ports):
            raise InvalidValue("A port is a number, usually 993 for reading and 465 for sending.")
        return cls(names[0], names[1], int(ports[0]), int(ports[1]))


# Letters and digits in parts joined by dots, or an IPv4 address
HOST = re.compile(
    r"(?=.{1,253}$)[a-z0-9_]([a-z0-9_-]*[a-z0-9])?(\.[a-z0-9_]([a-z0-9_-]*[a-z0-9])?)*"
)


class AtHome(NotAnswering):
    """The server is on the home network, and no admin has allowed it."""


class NotTrusted(NotAnswering):
    """It couldn't show that it's the server it was asked for."""


def look_up(host: str) -> list[str]:
    return [str(f[4][0]) for f in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]


class Reach:
    """Where a typed-in server is. A name can lead anywhere, and to another place the next
    time, so it's looked up and checked before every connection."""

    def __init__(
        self,
        allowed: Callable[[], Collection[str]],
        lookup: Callable[[str], list[str]] = look_up,
    ) -> None:
        self.allowed = allowed  # the servers at home an admin said yes to
        self.lookup = lookup

    def at(self, host: str) -> str:
        addresses = self.lookup(host)
        if not addresses:
            raise NotAnswering("its name leads nowhere")
        if not are_public(addresses) and host not in self.allowed():
            raise AtHome("the server is on the home network")
        return addresses[0]


class Wire(Protocol):
    """How the servers are reached: the tests have their own."""

    def imap(self, servers: Servers) -> IMAPClient: ...

    def smtp(self, servers: Servers) -> smtplib.SMTP: ...


def _connected(at: str, host: str, port: int, timeout: float | None) -> socket.socket:
    return socket.create_connection((at or host, port), timeout=timeout)


class _Tls(IMAP4_TLS):
    def __init__(self, servers: Servers) -> None:
        self.at = servers.at
        super().__init__(servers.imap, servers.imap_port, tls(), TIMEOUT.connect)

    def _create_socket(self, timeout: float | None = None) -> socket.socket:
        sock = _connected(self.at, self.host, self.port, timeout or TIMEOUT.connect)
        return tls().wrap_socket(sock, server_hostname=self.host)  # the certificate is the name's


class _Plain(IMAP4WithTimeout):
    """Only until `starttls`, before anything's said."""

    def __init__(self, servers: Servers) -> None:
        self.at = servers.at
        super().__init__(servers.imap, servers.imap_port, TIMEOUT.connect)

    def _create_socket(self, timeout: float | None = None) -> socket.socket:
        return _connected(self.at, self.host, self.port, timeout or TIMEOUT.connect)


class _Client(IMAPClient):
    def __init__(self, servers: Servers) -> None:
        self.servers = servers
        super().__init__(
            servers.imap, servers.imap_port, ssl=servers.imap_port != 143, timeout=TIMEOUT
        )

    def _create_IMAP4(self) -> Any:
        return _Tls(self.servers) if self.ssl else _Plain(self.servers)


class _Smtp(smtplib.SMTP):
    at = ""

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return _connected(self.at, host, port, timeout)


class _SmtpTls(_Smtp):
    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return tls().wrap_socket(super()._get_socket(host, port, timeout), server_hostname=host)


class Encrypted:
    def imap(self, servers: Servers) -> IMAPClient:
        client = _Client(servers)
        if not client.ssl:
            try:
                client.starttls(tls())  # raises when it can't: nothing goes unencrypted
            except BaseException:
                client.shutdown()
                raise
        return client

    def smtp(self, servers: Servers) -> smtplib.SMTP:
        smtp = (_SmtpTls if servers.smtp_port == 465 else _Smtp)(timeout=60)
        smtp.at = servers.at
        code, _ = smtp.connect(servers.smtp, servers.smtp_port)
        if code != 220:
            smtp.close()
            raise NotAnswering("the service isn't taking mail")
        if servers.smtp_port == 465:
            return smtp
        try:
            smtp.starttls(context=tls())  # raises when it can't: nothing goes unencrypted
        except BaseException:
            smtp.close()
            raise
        return smtp


class Where(NamedTuple):
    """A message's id, taken apart."""

    numbering: int
    number: int
    folder: str

    @classmethod
    def read(cls, message_id: str) -> Where:
        numbering, number, folder = message_id.split(":", 2)
        return cls(int(numbering), int(number), folder)

    def __str__(self) -> str:
        return f"{self.numbering}:{self.number}:{self.folder}"


@dataclass
class Place:
    numbering: int
    last: int
    inbox: dict[int, bool]  # the recent ones that were there: unread or not

    @classmethod
    def read(cls, place: str) -> Place:
        try:
            kept = json.loads(place)
            inbox = {int(n): True for n in kept["unread"]} | {int(n): False for n in kept["read"]}
            return cls(int(kept["numbering"]), int(kept["last"]), inbox)
        except (ValueError, KeyError, TypeError) as exc:
            raise PlaceGone("the place isn't one of this service's") from exc

    def __str__(self) -> str:
        return json.dumps(
            {
                "numbering": self.numbering,
                "last": self.last,
                "unread": sorted(n for n, unread in self.inbox.items() if unread),
                "read": sorted(n for n, unread in self.inbox.items() if not unread),
            }
        )


def _refused(said: str) -> MailError:
    """What a refused sign-in means. Most say it's the password; a busy server says so, and
    then nobody should be asked for a new one."""
    upper = said.upper()
    if any(code in upper for code in TOO_MUCH):
        return SlowDown("the service says it's too much at once")
    if any(code in upper for code in NOT_THE_PASSWORD):
        return NotAnswering("the service couldn't sign anyone in")
    return AccessLost("the service refused the sign-in")


@contextmanager
def _said_plainly() -> Generator[None]:
    """The errors never carry what the server said: it can quote an address or a subject."""
    try:
        yield
    except MailError:
        raise
    except LoginError as exc:
        raise _refused(str(exc)) from None
    except smtplib.SMTPAuthenticationError as exc:
        if 400 <= exc.smtp_code < 500:
            raise NotAnswering("the service couldn't sign anyone in just now") from None
        raise AccessLost("the service refused the sign-in") from None
    except imaplib.IMAP4.error as exc:
        if any(code in str(exc).upper() for code in TOO_MUCH):
            raise SlowDown("the service says it's too much at once") from None
        raise NotAnswering(f"the service said no ({type(exc).__name__})") from None
    except ssl.SSLCertVerificationError:
        raise NotTrusted("its certificate isn't one Themi trusts") from None
    except (OSError, smtplib.SMTPException, EOFError) as exc:
        raise NotAnswering(f"the service didn't answer ({type(exc).__name__})") from None


def _names(address: str) -> tuple[str, str]:
    """What to sign in as, where the service has `short_name`. Apple's mail usually wants the
    part before the @; its own page says to try the whole address when that's refused."""
    return (address.split("@")[0], address)


class Session:
    """One account's connection, used by one thread at a time."""

    def __init__(
        self, wire: Wire, servers: Servers, address: str, password: Callable[[], Secret],
        short_name: bool, reach: Reach | None = None,
    ) -> None:  # fmt: skip
        self.wire = wire
        self.reach = reach
        self.servers = servers
        self.address = address
        self.password = password
        self.names = _names(address) if short_name else (address,)
        self._lock = threading.Lock()
        self._client: IMAPClient | None = None

    def _found(self, host: str) -> Servers:
        return replace(self.servers, at=self.reach.at(host)) if self.reach else self.servers

    def smtp(self) -> smtplib.SMTP:
        """A connection for sending, signed in."""
        smtp = self.wire.smtp(self._found(self.servers.smtp))
        try:
            smtp.login(self.address, self.password().reveal())
        except BaseException:
            smtp.close()
            raise
        return smtp

    def _signed_in(self) -> IMAPClient:
        client = self.wire.imap(self._found(self.servers.imap))
        client.normalise_times = False  # its dates keep their time zones
        try:
            for name in self.names:
                try:
                    client.login(name, self.password().reveal())
                except LoginError as exc:
                    if name == self.names[-1] or not isinstance(_refused(str(exc)), AccessLost):
                        raise
                else:
                    self.names = (name,)  # the one that works, from now on
                    break
        except BaseException:
            _closed(client)
            raise
        return client

    def do[T](self, what: Callable[[IMAPClient], T]) -> T:
        """`what`, on the open connection. One the service has hung up on since the last call
        is opened again, once."""
        with self._lock, _said_plainly():
            kept, self._client = self._client, None
            if kept is not None:
                try:
                    kept.noop()
                except (IMAPClientAbortError, OSError):
                    _closed(kept)
                    kept = None
            client = kept or self._signed_in()
            try:
                found = what(client)
            except BaseException:
                _closed(client)  # what it was in the middle of isn't known
                raise
            self._client = client
            return found

    def rest(self) -> None:
        if not self._lock.acquire(blocking=False):
            return  # in use
        try:
            client, self._client = self._client, None
            if client is not None:
                _closed(client)
        finally:
            self._lock.release()


def _closed(client: IMAPClient) -> None:
    try:
        client.logout()
    except Exception:
        try:
            client.shutdown()
        except Exception:
            log.debug("A mail connection was closed already")


def _hung_up(smtp: smtplib.SMTP) -> None:
    try:
        smtp.quit()
    except (OSError, smtplib.SMTPException):
        smtp.close()


# ----- what's asked of an open connection ----------------------------------------------------


def _open(client: IMAPClient, folder: str, *, readonly: bool = True) -> dict[bytes, Any]:
    return client.select_folder(folder, readonly=readonly)


def _fetch(client: IMAPClient, numbers: list[int], items: list[str]) -> dict[int, dict[bytes, Any]]:
    """What the library calls any of a dozen types is what each item says it is."""
    return cast(dict[int, dict[bytes, Any]], client.fetch(numbers, items)) if numbers else {}


def _search(client: IMAPClient, wanted: list[Any]) -> list[int]:
    return list(client.search(cast(Any, wanted)))  # its types say only a string


def _flags(client: IMAPClient, numbers: Iterable[int]) -> dict[int, set[bytes]]:
    """The flags of those still there, by number."""
    wanted = sorted(numbers)
    if not wanted:
        return {}
    found = _fetch(client, wanted, ["FLAGS"])
    flags = {n: {bytes(f) for f in got.get(b"FLAGS", ())} for n, got in found.items()}
    return {n: f for n, f in flags.items() if DELETED not in f}  # deleted, not yet cleared out


def _after(client: IMAPClient, last: int) -> list[int]:
    """The numbers above `last`. "To the end" always gives the newest, even one below it."""
    return sorted(n for n in _search(client, ["UID", f"{last + 1}:*", "UNDELETED"]) if n > last)


def _watch(inbox: dict[int, bool]) -> dict[int, bool]:
    return dict(sorted(inbox.items())[-WATCHED:])


def _message_id(client: IMAPClient, number: int) -> str:
    key = "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]"
    got = _fetch(client, [number], [key]).get(number, {})
    raw = next((v for k, v in got.items() if k.startswith(b"BODY[")), b"") or b""
    return " ".join(raw.decode("ascii", "replace").partition(":")[2].split())


def _find(client: IMAPClient, message_id: str) -> int | None:
    """The newest message with this Message-ID in the open folder."""
    if not message_id or not message_id.isascii():
        return None
    return max(_search(client, ["UNDELETED", "HEADER", "Message-ID", message_id]), default=None)


def _special(client: IMAPClient, flag: bytes, names: tuple[str, ...]) -> str | None:
    """The folder the server marks as `flag`, else one by its usual name, at the top or
    inside the inbox, where some servers keep them all."""
    folders = client.list_folders()
    for flags, _, name in folders:
        if flag in flags:
            return str(name)
    by_name = {
        str(name).lower().removeprefix(f"inbox{(sep or b'/').decode()}"): str(name)
        for flags, sep, name in folders
        if b"\\Noselect" not in flags
    }
    return next((by_name[n] for n in names if n in by_name), None)


def _archive_folder(client: IMAPClient) -> str:
    found = _special(client, ARCHIVE, ("archive",))
    if found is not None:
        return found
    # Some servers take new folders only inside the inbox
    spaces = client.namespace().personal if client.has_capability("NAMESPACE") else None
    name = f"{spaces[0][0] if spaces else ''}Archive"
    client.create_folder(name)
    client.subscribe_folder(name)
    return name


def _moves_one(client: IMAPClient) -> bool:
    """Whether one message can be moved without clearing out others."""
    return client.has_capability("MOVE") or client.has_capability("UIDPLUS")


def _move(client: IMAPClient, where: Where, to: str) -> str:
    """The message's id in the folder `to`."""
    opened = _open(client, where.folder, readonly=False)
    if opened.get(b"UIDVALIDITY") != where.numbering:
        raise NotAnswering("the service has renumbered that folder")  # the next read sorts it out
    if where.number not in _flags(client, [where.number]):
        return ""  # another app has moved it, or it's gone
    if where.folder == to:
        return str(where)
    message_id = _message_id(client, where.number)
    if client.has_capability("MOVE"):
        client.move([where.number], to)
    elif client.has_capability("UIDPLUS"):  # the same three steps, for this message alone
        client.copy([where.number], to)
        client.add_flags([where.number], [DELETED], silent=True)
        client.uid_expunge([where.number])
    else:
        raise NotAnswering("the service can't move one message without touching others")
    there = _open(client, to)
    number = _find(client, message_id)
    if number is None and not message_id:  # nothing to know it by: it's the last one there
        number = max(_search(client, ["ALL"]), default=None)
    return str(Where(int(there[b"UIDVALIDITY"]), number, to)) if number is not None else ""


class ImapBox:
    """One person's mailbox (`themi.mail.service.Mailbox`)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    async def _do[T](self, what: Callable[[IMAPClient], T]) -> T:
        return await asyncio.to_thread(self.session.do, what)

    async def start(self) -> Started:
        since = clock.now() - FIRST_DAYS

        def ask(client: IMAPClient) -> Started:
            opened = _open(client, INBOX)
            # A day early: the server compares days, in a time zone of its own
            day = (since - timedelta(days=1)).date()
            recent = _search(client, ["SINCE", day, "UNDELETED"])
            numbers = sorted(recent)[-WATCHED:]
            found = _fetch(client, numbers, ["FLAGS", "INTERNALDATE"]) if numbers else {}
            newest = max([*recent, int(opened.get(b"UIDNEXT", 1)) - 1])
            fresh = [n for n in sorted(found) if _utc(found[n].get(b"INTERNALDATE")) >= since]
            inbox = {n: SEEN not in found[n].get(b"FLAGS", ()) for n in found}
            numbering = int(opened[b"UIDVALIDITY"])
            return Started(
                [str(Where(numbering, n, INBOX)) for n in fresh[-FIRST_LIMIT:]],
                str(Place(numbering, newest, _watch(inbox))),
            )

        return await self._do(ask)

    async def changes(self, place: str) -> Changes:
        left_off = Place.read(place)

        def ask(client: IMAPClient) -> Changes:
            opened = _open(client, INBOX)
            if opened.get(b"UIDVALIDITY") != left_off.numbering:
                raise PlaceGone("the service has renumbered the inbox")
            new = _after(client, left_off.last)
            now = _flags(client, [*left_off.inbox, *new])
            handled: list[tuple[str, str]] = []
            for number, unread in sorted(left_off.inbox.items()):
                message_id = str(Where(left_off.numbering, number, INBOX))
                if number not in now:
                    handled.append((message_id, "archived"))
                elif unread and SEEN in now[number]:
                    handled.append((message_id, "read"))
            inbox = {n: SEEN not in flags for n, flags in now.items()}
            last = max([left_off.last, *new])
            return Changes(
                [str(Where(left_off.numbering, n, INBOX)) for n in new if n in now],
                handled,
                str(Place(left_off.numbering, last, _watch(inbox))),
            )

        return await self._do(ask)

    async def _read(self, message_id: str) -> tuple[bytes, dict[bytes, Any]] | None:
        where = Where.read(message_id)

        def ask(client: IMAPClient) -> tuple[bytes, dict[bytes, Any]] | None:
            opened = _open(client, where.folder)
            if opened.get(b"UIDVALIDITY") != where.numbering:
                raise NotAnswering("the service has renumbered that folder")
            if where.number not in _flags(client, [where.number]):
                return None
            about = _fetch(client, [where.number], ["FLAGS", "INTERNALDATE", "RFC822.SIZE"])
            size = int(about.get(where.number, {}).get(b"RFC822.SIZE", 0))
            part = f"BODY.PEEK[]<0.{WHOLE}>" if size > WHOLE else "BODY.PEEK[]"
            got = _fetch(client, [where.number], [part]).get(where.number)
            raw = next((v for k, v in (got or {}).items() if k.startswith(b"BODY[")), None)
            return (raw, about[where.number]) if raw is not None else None

        return await self._do(ask)

    async def fetch(self, message_id: str) -> Message | None:
        found = await self._read(message_id)
        if found is None:
            return None
        raw, about = found
        return read_raw(
            raw,
            id=message_id,
            received_at=_utc(about.get(b"INTERNALDATE")),
            in_inbox=Where.read(message_id).folder == INBOX,
            unread=SEEN not in about.get(b"FLAGS", ()),
        )

    async def original(self, message_id: str) -> bytes | None:
        found = await self._read(message_id)
        return found[0] if found is not None else None

    async def mark_read(self, message_id: str) -> None:
        where = Where.read(message_id)

        def ask(client: IMAPClient) -> None:
            opened = _open(client, where.folder, readonly=False)
            if opened.get(b"UIDVALIDITY") != where.numbering:
                raise NotAnswering("the service has renumbered that folder")
            client.add_flags([where.number], [SEEN], silent=True)

        await self._do(ask)

    async def archive(self, message_id: str) -> str:
        where = Where.read(message_id)
        if where.folder != INBOX:
            return message_id
        # Not there: another app was first, and out of the inbox is what was asked for
        moved = await self._do(lambda c: _move(c, where, _archive_folder(c)))
        return moved or message_id

    async def put_back(self, message_id: str) -> str:
        moved = await self._do(lambda c: _move(c, Where.read(message_id), INBOX))
        if not moved:
            raise NotAnswering("the message isn't where it was put")
        return moved

    async def send(self, message: EmailMessage, thread_id: str | None = None) -> str:
        await asyncio.to_thread(self._sent, message)
        message_id = str(message["Message-ID"] or "")

        def file(client: IMAPClient) -> str:
            folder = _special(client, SENT, SENT_NAMES)
            if folder is None:
                return ""
            opened = _open(client, folder)
            number = _find(client, message_id)
            if number is None:
                client.append(folder, message.as_bytes(), [SEEN], clock.now())
                opened = _open(client, folder)
                number = _find(client, message_id)
            return str(Where(int(opened[b"UIDVALIDITY"]), number, folder)) if number else ""

        try:
            return await self._do(file)
        except MailError as exc:  # it has gone, which is what matters
            log.warning("A sent message's copy couldn't be put in Sent: %s", exc)
            return ""

    def _sent(self, message: EmailMessage) -> None:
        with _said_plainly():
            smtp = self.session.smtp()
            try:
                to = [a for _, a in getaddresses(message.get_all("To", []))]
                smtp.sendmail(self.session.address, to, message.as_bytes(policy=policy.SMTP))
            finally:
                _hung_up(smtp)

    async def has_sent(self, message_id_header: str) -> bool:
        def ask(client: IMAPClient) -> bool:
            folder = _special(client, SENT, SENT_NAMES)
            if folder is None:
                return False
            _open(client, folder)
            return _find(client, message_id_header) is not None

        return await self._do(ask)

    def link(self, message_id: str) -> str | None:
        return None

    async def label(self, message_id: str, name: str) -> None:
        raise NotAnswering("this service has no labels")

    async def tabs_shown(self, tabs: frozenset[str]) -> dict[str, bool]:
        return {}


def _utc(moment: datetime | None) -> datetime:
    return moment.astimezone(UTC) if moment is not None else clock.now()


class ImapService:
    """Mail at one company, by its servers; or, without `servers`, wherever each account's owner
    typed in (IN8c), looked up through `reach`."""

    can = Can(finds_sent=True)

    def __init__(
        self,
        name: str,
        title: str,
        link_again: str,
        servers: Servers | None,
        password: Callable[[int], Secret],
        *,
        short_name: bool = False,
        wire: Wire | None = None,
        reach: Reach | None = None,
    ) -> None:
        self.reach = reach
        self.name = name
        self.title = title
        self.link_again = link_again
        self.servers = servers
        self.password = password
        self.short_name = short_name
        self.wire = wire or Encrypted()
        self._sessions: dict[int, Session] = {}

    def can_archive(self, account: LinkedAccount) -> bool:
        return account.servers.get("archives") != "no"

    def mailbox(self, account: LinkedAccount) -> ImapBox:
        servers = self.servers or Servers.read(account.servers)
        session = self._sessions.get(account.id)
        if session is None or (session.address, session.servers) != (account.address, servers):
            session = self._sessions[account.id] = self._session(
                servers, account.address, lambda: self.password(account.id)
            )
        return ImapBox(session)

    def _session(self, servers: Servers, address: str, password: Callable[[], Secret]) -> Session:
        return Session(self.wire, servers, address, password, self.short_name, self.reach)

    async def rest(self) -> None:
        """Close the connections the last poll left open."""
        for session in list(self._sessions.values()):
            await asyncio.to_thread(session.rest)

    async def try_password(
        self, address: str, password: Secret, servers: Servers | None = None
    ) -> bool:
        """Signs in and out again. Raises a `MailError`; gives back whether archiving works."""
        session = self._session(self._where(servers), address, lambda: password)

        def ask(client: IMAPClient) -> bool:
            _open(client, INBOX)
            return _moves_one(client)

        archives = await asyncio.to_thread(session.do, ask)
        await asyncio.to_thread(session.rest)
        return archives

    async def try_sending(self, address: str, password: Secret, servers: Servers) -> None:
        """The same for the server mail goes out by, with nothing sent."""
        session = self._session(servers, address, lambda: password)

        def ask() -> None:
            with _said_plainly():
                _hung_up(session.smtp())

        await asyncio.to_thread(ask)

    def _where(self, servers: Servers | None) -> Servers:
        where = servers or self.servers
        assert where is not None, "typed-in servers have to be given"
        return where
