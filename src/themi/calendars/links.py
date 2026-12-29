"""A calendar by its link, read only (IN10a; the Themi Calendar Plan, "Calendar links in"):
a school's, a team's or a work calendar published as a file.

Whoever adds one says whether it's their own plans or just to see, and Themi has no guess of
its own: a work calendar and a school's need opposite answers. Only their own plans are busy
time, and only those get Themi's own heads-ups. One about a child of theirs says the child's
name before each event.

The link is often the only secret there is, so it's kept encrypted and never logged, and
`themi.public` won't follow it into the home. The file is read every 3 hours, or as often as it
says, and never more than once an hour. What it holds for a year each side of today is
worked out then, and kept while Themi runs; when a try fails, what was there last time stays.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from themi import clock
from themi.accounts import AccountStore, LinkedAccount, Member
from themi.calendars import ics
from themi.calendars.event import Change, Draft, Event
from themi.calendars.reader import CalendarReader
from themi.calendars.service import Calendar, CalendarError, Can, EventNotFound, NotAnswering
from themi.channels.outbox import Outbox, Priority
from themi.localtime import to_utc_iso
from themi.public import Answered, NotPublic, Public, Refused, TooBig, resolve
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

NAME = "calendar_link"  # the accounts' provider
KIND = "calendar_link"  # the outbox kind
MOST = 5 * 1024 * 1024
USUAL, SOONEST = timedelta(hours=3), timedelta(hours=1)
SLOWEST = timedelta(days=1)  # a file that asks for longer is read daily all the same
YEAR = timedelta(days=365)
TELL_AFTER = timedelta(days=1)  # a link can be down for an hour without anyone hearing of it

WHY = {  # `problem`: said when it's added, and on Accounts
    "address": "That isn't a link Themi can use. It starts with https:// or webcal://.",
    "home": "That link leads to something on your home network, so Themi won't read it.",
    "big": "That calendar is bigger than Themi reads (5 MB).",
    "gone": "There's nothing at that link now. The calendar may have a new one.",
    "refused": "The site won't let Themi read that link. The calendar may have a new one.",
    "no_calendar": "What's at that link isn't a calendar.",
    "not_answering": "That link didn't answer.",
}
CUT = "cut"
CUT_TEXT = (
    "{name} has more in it than Themi reads, or events that repeat too often, so some of it "
    "won't show."
)
FAILING_TEXT = (
    "{name}: Themi hasn't been able to read this calendar since yesterday, so what it shows may "
    "be old. {why} It can be added again on Accounts."
)


class LinkProblem(Exception):
    """`str()` is a key of `WHY`."""


@dataclass(frozen=True)
class Link:
    account: LinkedAccount
    name: str
    plans: bool
    about: int | None
    read_at: datetime | None
    problem: str

    @property
    def why(self) -> str:
        return CUT_TEXT.format(name=self.name) if self.problem == CUT else WHY.get(self.problem, "")


@dataclass(frozen=True)
class Held:
    """What a link's file held when it was last read, and when to ask again."""

    events: tuple[Event, ...] | None
    again: datetime


class CalendarLinks:
    """The links as a calendar service, and adding and removing them."""

    name = NAME
    title = "Calendar links"
    company = "the site it's on"
    can = Can()

    def __init__(self, store: AccountStore, outbox: Outbox, public: Public | None = None) -> None:
        self.store = store
        self.db = store.db
        self.outbox = outbox
        self.public = public or Public(resolve)
        self._held: dict[int, Held] = {}

    # ----- the service ------------------------------------------------------------------

    def allowed(self, account: LinkedAccount) -> bool:
        return True

    def plans(self, account: LinkedAccount) -> bool:
        return bool(self.db.scalar("SELECT plans FROM calendar_links WHERE account_id = ?",
                                   (account.id,)))  # fmt: skip

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> LinkCalendar:
        return LinkCalendar(self, account, tz)

    # ----- adding and removing ----------------------------------------------------------

    async def add(
        self,
        member: Member,
        url: str,
        name: str,
        *,
        plans: bool,
        about: int | None,
        reader: CalendarReader,
    ) -> Link:
        """Read once before it's kept, so a wrong link is said at once. Raises `LinkProblem`."""
        if about is not None and about not in {c.id for c in self.store.children_of(member.id)}:
            raise ValueError("that child isn't one of theirs")
        url = usable(url)
        for link in self.links(member):
            if self.store.refresh_token(link.account.id).reveal() == url:
                raise ValueError(f"{link.name} has that link already")
        read = await self._read(url, reader.hub.tz())
        name = " ".join((name or read.name).split())[:60] or str(urlsplit(url).hostname)
        with self.db.transaction():
            # Nobody sees the address: the links tell apart two people's of the same school
            account = self.store.add_linked_account(
                member, member.id, NAME, f"link-{secrets.token_hex(6)}", Secret(url),
                uses=("calendar",), kind="link",
            )  # fmt: skip
            self.db.execute(
                "INSERT INTO calendar_links (account_id, name, plans, about) VALUES (?, ?, ?, ?)",
                (account.id, name, int(plans), about),
            )
            reader.choose(account.id, [(calendar_id(account), name)])
        self._took(account.id, read)
        await reader.refresh(member)
        return self.link(account)

    async def change(self, member: Member, account_id: int, *, plans: bool) -> Link | None:
        link = self._theirs(member, account_id)
        if link is None:
            return None
        self.db.execute(
            "UPDATE calendar_links SET plans = ? WHERE account_id = ?", (int(plans), account_id)
        )
        return self.link(link.account)

    def remove(self, member: Member, account_id: int) -> Link | None:
        """Forgotten, with its events; the calendar itself isn't touched."""
        link = self._theirs(member, account_id)
        if link is not None:
            self.store.remove_linked_account(member, account_id)
            self._held.pop(account_id, None)
        return link

    def links(self, member: Member) -> list[Link]:
        accounts = self.store.linked_accounts(member.id)
        return [self.link(a) for a in accounts if a.provider == NAME]

    def link(self, account: LinkedAccount) -> Link:
        row = self.db.one("SELECT * FROM calendar_links WHERE account_id = ?", (account.id,))
        assert row is not None
        read_at = datetime.fromisoformat(row["read_at"]) if row["read_at"] else None
        return Link(account, row["name"], bool(row["plans"]), row["about"], read_at, row["problem"])

    def _theirs(self, member: Member, account_id: int) -> Link | None:
        return next((x for x in self.links(member) if x.account.id == account_id), None)

    # ----- reading ----------------------------------------------------------------------

    async def events(self, account: LinkedAccount, tz: ZoneInfo) -> tuple[Event, ...]:
        """Its events, from the last read when that's recent enough. Raises `NotAnswering`
        with none to give."""
        now, held = clock.now(), self._held.get(account.id)
        if held is None or now >= held.again:
            try:
                read = await self._read(self.store.refresh_token(account.id).reveal(), tz)
            except LinkProblem as exc:
                held = Held(held.events if held is not None else None, now + SOONEST)
                self._held[account.id] = held
                await self._failed(account, str(exc))
            else:
                held = self._took(account.id, read)
                await self._read_well(account, read)
        if held.events is None:
            raise NotAnswering("the link didn't give a calendar")
        about = self.link(account).about
        child = next((c for c in self.store.children_of(account.member_id) if c.id == about), None)
        if child is None:
            return held.events
        return tuple(replace(e, title=f"{child.name}: {e.title}") for e in held.events)

    def _took(self, account_id: int, read: ics.Read) -> Held:
        every = min(max(read.every or USUAL, SOONEST), SLOWEST)
        held = self._held[account_id] = Held(read.events, clock.now() + every)
        self.db.execute(
            "UPDATE calendar_links SET read_at = ?, problem = ?, failing_since = NULL, "
            "told_at = CASE WHEN problem = ? THEN told_at END WHERE account_id = ?",
            (to_utc_iso(clock.now()), CUT if read.cut else "", CUT, account_id),
        )
        return held

    async def _read(self, url: str, tz: ZoneInfo) -> ics.Read:
        now = clock.now()
        try:
            data = await self.public.get(url, most=MOST)
            return await ics.read_apart(data, now - YEAR, now + YEAR, tz)
        except NotPublic:
            raise LinkProblem("home") from None
        except TooBig:
            raise LinkProblem("big") from None
        except Answered as exc:
            gone, refused = (404, 410), (401, 403)
            raise LinkProblem(
                "gone" if exc.status in gone
                else "refused" if exc.status in refused
                else "not_answering"
            ) from None  # fmt: skip
        except ics.NotACalendar:
            raise LinkProblem("no_calendar") from None
        except (Refused, httpx.HTTPError) as exc:
            log.info("A calendar link didn't answer (%s)", type(exc).__name__)
            raise LinkProblem("not_answering") from None

    # ----- telling its owner ------------------------------------------------------------

    async def _read_well(self, account: LinkedAccount, read: ics.Read) -> None:
        if read.cut:
            await self._tell(account, CUT_TEXT.format(name=self.link(account).name))

    async def _failed(self, account: LinkedAccount, problem: str) -> None:
        now = clock.now()
        self.db.execute(
            "UPDATE calendar_links SET problem = ?, failing_since = COALESCE(failing_since, ?), "
            "told_at = CASE WHEN failing_since IS NOT NULL THEN told_at END WHERE account_id = ?",
            (problem, to_utc_iso(now), account.id),
        )
        since = self.db.scalar(
            "SELECT failing_since FROM calendar_links WHERE account_id = ?", (account.id,)
        )
        if now - datetime.fromisoformat(str(since)) >= TELL_AFTER:
            link = self.link(account)
            await self._tell(account, FAILING_TEXT.format(name=link.name, why=link.why))

    async def _tell(self, account: LinkedAccount, text: str) -> None:
        """Once, until it's read well again."""
        told = self.db.scalar(
            "SELECT told_at FROM calendar_links WHERE account_id = ?", (account.id,)
        )
        if told:
            return
        await self.outbox.send(
            self.store.get_member(account.member_id), text, priority=Priority.LOW, kind=KIND
        )
        self.db.execute(
            "UPDATE calendar_links SET told_at = ? WHERE account_id = ?",
            (to_utc_iso(clock.now()), account.id),
        )


class LinkCalendar:
    """One link, as a person's calendars (`themi.calendars.service.Calendars`)."""

    def __init__(self, links: CalendarLinks, account: LinkedAccount, tz: ZoneInfo) -> None:
        self.links = links
        self.account = account
        self.tz = tz

    async def calendars(self) -> list[Calendar]:
        return [Calendar(calendar_id(self.account), self.links.link(self.account).name, "reader")]

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        found = await self.links.events(self.account, self.tz)
        return [e for e in found if e.starts < ends and e.ends > starts]

    async def get(self, calendar_id: str, event_id: str) -> Event:
        for event in await self.links.events(self.account, self.tz):
            if event.id == event_id:
                return event
        raise EventNotFound("it isn't in the file")

    async def add(
        self, calendar_id: str, key: str, event: Draft, known_id: str = ""
    ) -> tuple[str, str]:
        raise CalendarError(READ_ONLY)

    async def change(self, calendar_id: str, event: Event, change: Change) -> None:
        raise CalendarError(READ_ONLY)

    async def remove(self, calendar_id: str, event_id: str) -> None:
        raise CalendarError(READ_ONLY)

    async def move(self, calendar_id: str, event_id: str, to: str) -> str:
        raise CalendarError(READ_ONLY)

    async def make_calendar(self, name: str) -> str:
        raise CalendarError(READ_ONLY)


READ_ONLY = "a calendar link is only read"


def calendar_id(account: LinkedAccount) -> str:
    """Not `MAIN`: the wall and others tell calendars apart by this alone."""
    return f"link-{account.id}"


def usable(url: str) -> str:
    """A pasted link as it's fetched: `webcal://` is how a page says "open this in a calendar
    app"."""
    url = url.strip()
    if url.lower().startswith(("webcal://", "webcals://")):
        url = "https://" + url.split("://", 1)[1]
    try:
        parts = urlsplit(url)
        fine = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        fine = False
    if not fine or len(url) > 2000 or any(c.isspace() for c in url):
        raise LinkProblem("address")
    return url
