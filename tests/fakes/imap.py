"""A mail service with IMAP and SMTP (IN8a), on two local ports: the inbox, folders, numbering,
flags, and sending. Both sides are used by the real clients (IMAPClient, smtplib), unencrypted.

    fake = FakeMailServer(); fake.start()
    fake.accounts["erin@icloud.example"] = Account("app-password")
    number = fake.account(ADDRESS).deliver(raw)

It can be a poorer server than most: no MOVE, no UIDPLUS, no archive marked or none at all. Its
moods: `limit_next`, `down`, and `refusing`.
"""

from __future__ import annotations

import base64
import contextlib
import re
import shlex
import smtplib
import socketserver
import ssl
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import message_from_bytes, policy
from pathlib import Path
from typing import Any

from imapclient import IMAPClient

from themi import clock
from themi.mail.imap import Servers


@dataclass
class Kept:
    raw: bytes
    flags: set[str]
    at: datetime


@dataclass
class Folder:
    numbering: int
    marks: str = "\\HasNoChildren"
    next: int = 1
    messages: dict[int, Kept] = field(default_factory=dict[int, Kept])

    def add(self, raw: bytes, flags: set[str], at: datetime) -> int:
        number, self.next = self.next, self.next + 1
        self.messages[number] = Kept(raw, set(flags), at)
        return number


class Account:
    def __init__(self, password: str, name: str = "") -> None:
        self.password = password
        self.name = name  # what it signs in as, when it isn't the address
        self.folders = {
            "INBOX": Folder(1001),
            "Archive": Folder(1002, "\\HasNoChildren \\Archive"),
            "Sent Messages": Folder(1003, "\\HasNoChildren \\Sent"),
            "Work": Folder(1004),
        }

    @property
    def inbox(self) -> Folder:
        return self.folders["INBOX"]

    def deliver(self, raw: bytes, *, at: datetime | None = None, folder: str = "INBOX") -> int:
        return self.folders[folder].add(raw, set(), at or clock.now())

    def renumber(self, folder: str = "INBOX") -> None:
        """The server gives every message another number."""
        old = self.folders[folder]
        new = self.folders[folder] = Folder(old.numbering + 5000, old.marks, old.next + 40)
        for kept in old.messages.values():
            new.add(kept.raw, kept.flags, kept.at)

    def moved(self, number: int, to: str) -> int:
        kept = self.inbox.messages.pop(number)
        return self.folders[to].add(kept.raw, kept.flags, kept.at)


class FakeMailServer:
    def __init__(self) -> None:
        self.accounts: dict[str, Account] = {}
        self.abilities = {"IMAP4rev1", "MOVE", "UIDPLUS", "NAMESPACE"}
        self.says_new_number = False  # after a move; the client must manage without
        self.files_sent = False  # whether it puts what's sent in Sent itself
        self.sent: list[bytes] = []
        self.commands: list[str] = []
        self.sign_ins: list[str] = []
        self.down = False
        self.refusing = False
        self.limit_next = False
        self.before: dict[str, Any] = {}  # a command's name -> done just before it, once
        self.open: set[Any] = set()
        self.lock = threading.RLock()
        self._servers: list[socketserver.ThreadingTCPServer] = []

    def account(self, address: str) -> Account:
        return self.accounts[address]

    # ----- how Themi reaches it: `themi.mail.imap.Wire` -----

    def imap(self, servers: Servers) -> IMAPClient:
        port = self._servers[0].server_address[1]
        return IMAPClient("127.0.0.1", port, ssl=False, timeout=5)

    def smtp(self, servers: Servers) -> smtplib.SMTP:
        return smtplib.SMTP("127.0.0.1", self._servers[1].server_address[1], timeout=5)

    def start(self) -> None:
        for handler in (_Imap, _Smtp):
            server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
            server.daemon_threads = True
            server.fake = self  # type: ignore[attr-defined]
            threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
            self._servers.append(server)

    @property
    def ports(self) -> tuple[int, int]:
        imap, smtp = (int(s.server_address[1]) for s in self._servers)
        return imap, smtp

    def encrypt(self, pem: Path) -> None:
        """From now on, with this key and certificate."""
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(pem)
        for server in self._servers:
            server.socket = context.wrap_socket(
                server.socket, server_side=True, do_handshake_on_connect=False
            )

    def stop(self) -> None:
        self.hang_up()
        for server in self._servers:
            server.shutdown()
            server.server_close()

    def hang_up(self) -> None:
        for handler in list(self.open):
            handler.gone = True
            with contextlib.suppress(OSError):
                handler.request.shutdown(2)

    def signed_in(self, name: str, password: str) -> Account | None:
        for address, account in self.accounts.items():
            if name == (account.name or address) and password == account.password:
                return account
        return None


class _Handler(socketserver.StreamRequestHandler):
    gone = False

    @property
    def fake(self) -> FakeMailServer:
        return self.server.fake  # type: ignore[attr-defined, no-any-return]

    def say(self, line: str | bytes) -> None:
        self.wfile.write((line.encode() if isinstance(line, str) else line) + b"\r\n")

    def setup(self) -> None:
        super().setup()
        self.fake.open.add(self)

    def finish(self) -> None:
        self.fake.open.discard(self)
        with contextlib.suppress(OSError):
            super().finish()

    def handle(self) -> None:
        if self.fake.down:
            return
        with contextlib.suppress(OSError):
            self.talk()

    def talk(self) -> None:
        raise NotImplementedError


class _Imap(_Handler):
    account: Account | None = None
    folder: str = ""

    def talk(self) -> None:
        self.say("* OK ready")
        while not self.gone:
            line = self.rfile.readline()
            if not line:
                return
            line = line.rstrip(b"\r\n")
            literal = b""
            while (found := re.search(rb"\{(\d+)(\+?)\}$", line)) is not None:
                if not found[2]:
                    self.say("+ go on")
                literal = self.rfile.read(int(found[1]))
                line = line[: found.start()] + self.rfile.readline().rstrip(b"\r\n")
            tag, _, rest = line.decode().partition(" ")
            name, _, args = rest.partition(" ")
            if name.upper() == "UID":
                name, _, args = args.partition(" ")
            name = name.upper()
            with self.fake.lock:
                self.fake.commands.append(name)
                before = self.fake.before.pop(name, None)
                if before is not None:
                    before()
                if self.fake.limit_next and name in ("SELECT", "EXAMINE"):
                    self.fake.limit_next = False
                    self.say(f"{tag} NO [LIMIT] slow down")
                    continue
                answer = getattr(self, f"on_{name.lower()}")(args, literal)
            self.say(f"{tag} {answer or 'OK done'}")
            if name == "LOGOUT":
                return

    @property
    def here(self) -> Folder:
        assert self.account is not None
        return self.account.folders[self.folder]

    def numbers(self, asked: str) -> list[int]:
        found: list[int] = []
        have = sorted(self.here.messages)
        for part in asked.split(","):
            low, _, high = part.partition(":")
            first = int(low)
            last = (have[-1] if have else 0) if high == "*" else int(high or low)
            first, last = min(first, last), max(first, last)
            found += [n for n in have if first <= n <= last]
        return found

    def on_capability(self, args: str, literal: bytes) -> str:
        self.say(f"* CAPABILITY {' '.join(sorted(self.fake.abilities))}")
        return ""

    def on_noop(self, args: str, literal: bytes) -> str:
        return ""

    def on_logout(self, args: str, literal: bytes) -> str:
        self.say("* BYE bye")
        return ""

    def on_login(self, args: str, literal: bytes) -> str:
        name, password = shlex.split(args)
        self.fake.sign_ins.append(name)
        self.account = self.fake.signed_in(name, password)
        if self.fake.refusing or self.account is None:
            return "NO [AUTHENTICATIONFAILED] Authentication failed"
        return ""

    def on_namespace(self, args: str, literal: bytes) -> str:
        self.say('* NAMESPACE (("" "/")) NIL NIL')
        return ""

    def on_list(self, args: str, literal: bytes) -> str:
        assert self.account is not None
        for name, folder in self.account.folders.items():
            self.say(f'* LIST ({folder.marks}) "/" "{name}"')
        return ""

    def on_create(self, args: str, literal: bytes) -> str:
        assert self.account is not None
        (name,) = shlex.split(args)
        self.account.folders[name] = Folder(2000 + len(self.account.folders))
        return ""

    def on_subscribe(self, args: str, literal: bytes) -> str:
        return ""

    def on_select(self, args: str, literal: bytes) -> str:
        assert self.account is not None
        (self.folder,) = shlex.split(args)
        self.say(f"* {len(self.here.messages)} EXISTS")
        self.say("* 0 RECENT")
        self.say("* FLAGS (\\Seen \\Deleted)")
        self.say(f"* OK [UIDVALIDITY {self.here.numbering}] numbering")
        self.say(f"* OK [UIDNEXT {self.here.next}] next")
        return "OK [READ-WRITE] done"

    def on_examine(self, args: str, literal: bytes) -> str:
        self.on_select(args, literal)
        return "OK [READ-ONLY] done"

    def on_search(self, args: str, literal: bytes) -> str:
        words = shlex.split(args)
        found = {n: k for n, k in self.here.messages.items()}
        while words:
            word = words.pop(0).upper()
            if word == "UNDELETED":
                found = {n: k for n, k in found.items() if "\\Deleted" not in k.flags}
            elif word == "SINCE":
                day = datetime.strptime(words.pop(0) + " +0000", "%d-%b-%Y %z").date()
                found = {n: k for n, k in found.items() if k.at.date() >= day}
            elif word == "UID":
                wanted = set(self.numbers(words.pop(0)))
                found = {n: k for n, k in found.items() if n in wanted}
            elif word == "HEADER":
                name, value = words.pop(0), words.pop(0)
                found = {
                    n: k for n, k in found.items()
                    if value in str(message_from_bytes(k.raw, policy=policy.default)[name])
                }  # fmt: skip
            else:
                assert word == "ALL", word
        self.say(" ".join(["* SEARCH", *map(str, sorted(found))]))
        return ""

    def on_fetch(self, args: str, literal: bytes) -> str:
        asked, _, items = args.partition(" ")
        for at, number in enumerate(self.numbers(asked), start=1):
            kept = self.here.messages[number]
            out = [f"UID {number}".encode()]
            if "FLAGS" in items:
                out.append(f"FLAGS ({' '.join(sorted(kept.flags))})".encode())
            if "INTERNALDATE" in items:
                date = kept.at.astimezone(UTC).strftime("%d-%b-%Y %H:%M:%S +0000")
                out.append(f'INTERNALDATE "{date}"'.encode())
            if "RFC822.SIZE" in items:
                out.append(f"RFC822.SIZE {len(kept.raw)}".encode())
            if "HEADER.FIELDS" in items:
                wanted = message_from_bytes(kept.raw, policy=policy.default)["Message-ID"]
                head = f"Message-ID: {wanted}\r\n\r\n".encode() if wanted else b"\r\n"
                key = b"BODY[HEADER.FIELDS (MESSAGE-ID)]"
                out.append(key + f" {{{len(head)}}}\r\n".encode() + head)
            elif "BODY" in items:
                assert "PEEK" in items, "this would mark it read"
                part = re.search(r"<0\.(\d+)>", items)
                body = kept.raw[: int(part[1])] if part else kept.raw
                key = b"BODY[]<0>" if part else b"BODY[]"
                out.append(key + f" {{{len(body)}}}\r\n".encode() + body)
            self.say(f"* {at} FETCH (".encode() + b" ".join(out) + b")")
        return ""

    def on_store(self, args: str, literal: bytes) -> str:
        asked, _, rest = args.partition(" ")
        what, _, flags = rest.partition(" ")
        assert what.startswith("+FLAGS")
        for number in self.numbers(asked):
            self.here.messages[number].flags |= set(flags.strip("()").split())
        return ""

    def on_copy(self, args: str, literal: bytes, *, remove: bool = False) -> str:
        assert self.account is not None
        asked, _, rest = args.partition(" ")
        (to,) = shlex.split(rest)
        for number in self.numbers(asked):
            kept = self.here.messages[number]
            self.account.folders[to].add(kept.raw, kept.flags, kept.at)
            if remove:
                del self.here.messages[number]
        return ""

    def on_move(self, args: str, literal: bytes) -> str:
        assert "MOVE" in self.fake.abilities
        return self.on_copy(args, literal, remove=True)

    def on_expunge(self, args: str, literal: bytes) -> str:
        assert args, "this would clear out other messages too"
        for number in self.numbers(args):
            if "\\Deleted" in self.here.messages[number].flags:
                del self.here.messages[number]
        return ""

    def on_append(self, args: str, literal: bytes) -> str:
        assert self.account is not None
        name = shlex.split(args)[0]
        flags = re.search(r"\(([^)]*)\)", args)
        self.account.folders[name].add(literal, set(flags[1].split()) if flags else set(),
                                       clock.now())  # fmt: skip
        return ""


class _Smtp(_Handler):
    def talk(self) -> None:
        self.say("220 ready")
        account: Account | None = None
        while not self.gone:
            line = self.rfile.readline().decode().strip()
            if not line:
                return
            word = line.split()[0].upper()
            if word == "EHLO":
                self.say("250-fake")
                self.say("250 AUTH PLAIN")
            elif word == "AUTH":
                _, name, password = base64.b64decode(line.split()[2]).decode().split("\0")
                accounts = self.fake.accounts  # sending always wants the whole address
                right = name in accounts and accounts[name].password == password
                account = accounts[name] if right and not self.fake.refusing else None
                self.say("235 in" if account else "535 5.7.8 no")
            elif word == "DATA":
                self.say("354 go on")
                raw = b""
                while (got := self.rfile.readline()) != b".\r\n":
                    raw += got[1:] if got.startswith(b"..") else got
                with self.fake.lock:
                    self.fake.sent.append(raw)
                    if self.fake.files_sent and account is not None:
                        account.folders["Sent Messages"].add(raw, {"\\Seen"}, clock.now())
                self.say("250 sent")
            elif word == "QUIT":
                self.say("221 bye")
                return
            else:
                self.say("250 ok")
