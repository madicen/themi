"""The household's calendar as a private link (IN10b; the Themi Calendar Plan, "Themi's
calendar out"): a file any calendar app can subscribe to.

Whoever has the link can read it, with no sign-in. So an admin makes it, and can replace it or
turn it off; every event says "Busy" until an admin chooses titles; and an event's place and
notes are never in it. These are left out altogether, and when in doubt an event is:

- one marked private at its service, or a copy of one,
- one about medicine or health, by its words or by what a feature knows (`leave_out`),
- a copy whose own event Themi can't look at any more.

The secret end of the link is kept encrypted and stays out of the logs (`themi.logs`).

Its events have ids of their own (`CalendarHub.out_uid`), so when someone here subscribes to it
from another calendar, Themi knows them and doesn't read them back in.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import icalendar

from themi import clock
from themi.accounts import AccountStore, Member, Role
from themi.calendars.event import Event, edges
from themi.calendars.household import HouseholdCalendar
from themi.calendars.hub import CalendarHub, on_calendar
from themi.localtime import to_utc_iso
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

PATH = "/calendar-link"
BUSY = "Busy"
BACK, AHEAD = timedelta(days=7), timedelta(days=365)
KEEP = timedelta(minutes=15)  # however often apps ask, the service is asked this often
COPY = "copy:"  # what a copy of someone's own event is for, in `calendar_written`

HEALTH = re.compile(
    r"\b(?:doctors?|physicians?|dentists?|dental|orthodont\w*|clinics?|hospitals?|surger\w*|"
    r"surgeons?|therap\w*|psych\w*|counsel\w*|physio\w*|chiro\w*|dermatolog\w*|cardiolog\w*|"
    r"neurolog\w*|oncolog\w*|gyn\w*|obstetric\w*|ob-?gyn|midwi\w*|prenatal|ultrasounds?|"
    r"p(?:a)?ediatric\w*|optometr\w*|ophthalm\w*|eye exam|check-?ups?|physical exam|telehealth|"
    r"patients?|medical|health\w*|biops\w*|mri|x-?rays?|blood (?:test|work|draw)s?|lab work|"
    r"vaccin\w*|immuni[sz]ation\w*|flu shots?|shots|chemo\w*|dialysis|rehab\w*|ivf|"
    r"pills?|meds?|medicines?|medications?|wegovy|ozempic|insulin|inhalers?|tablets?|capsules?|"
    r"prescriptions?|pharmac\w*|refills?|doses?|infusions?|injections?)\b",
    re.IGNORECASE,
)
# In a title only: in an address "Dr" is a street
IN_TITLE = re.compile(r"\b(?:dr|md|nd|appts?|appointments?)\b", re.IGNORECASE)


@dataclass(frozen=True)
class OutLink:
    url: str
    titles: bool


class CalendarOut:
    def __init__(
        self,
        store: AccountStore,
        hub: CalendarHub,
        calendar: HouseholdCalendar,
        site_url: Callable[[], str],
    ) -> None:
        self.store = store
        self.db = store.db
        self.hub = hub
        self.calendar = calendar
        self.site_url = site_url
        # A feature's own word on an event it made ("task:12"): True leaves it out
        self.leave_out: list[Callable[[str], bool]] = []
        self._held: tuple[datetime, tuple[int, str], list[Event]] | None = None
        self._reading = asyncio.Lock()

    # ----- the link ---------------------------------------------------------------------

    def link(self) -> OutLink | None:
        row = self.db.one("SELECT token, titles FROM calendar_out WHERE id = 1")
        if row is None:
            return None
        token = self.store.cipher.decrypt(row["token"]).reveal()
        return OutLink(f"{self.site_url().rstrip('/')}{PATH}/{token}.ics", bool(row["titles"]))

    def make(self, actor: Member) -> None:
        """A new link. The one before stops working; what it shows stays as it was chosen."""
        _admin(actor)
        self.db.execute(
            "INSERT INTO calendar_out (id, token, made_by, made_at) VALUES (1, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET token = excluded.token, made_by = excluded.made_by, "
            "made_at = excluded.made_at",
            (
                self.store.cipher.encrypt(Secret(secrets.token_urlsafe(32))),
                actor.id,
                to_utc_iso(clock.now()),
            ),
        )
        log.info("Member %s made a new link to the household calendar", actor.id)

    def show(self, actor: Member, *, titles: bool) -> None:
        _admin(actor)
        self.db.execute("UPDATE calendar_out SET titles = ? WHERE id = 1", (int(titles),))

    def stop(self, actor: Member) -> None:
        """No link any more. One made later starts at "Busy" again."""
        _admin(actor)
        self.db.execute("DELETE FROM calendar_out")

    def opens(self, token: str) -> bool:
        row = self.db.one("SELECT token FROM calendar_out WHERE id = 1")
        if row is None:
            return False
        real = self.store.cipher.decrypt(row["token"]).reveal()
        return secrets.compare_digest(real.encode(), token.encode())

    # ----- what's at it -----------------------------------------------------------------

    async def file(self) -> bytes:
        """The calendar file. Raises `CalendarError` with nothing to show."""
        events = await self._events()
        link, tz = self.link(), self.hub.tz()
        titles = link is not None and link.titles
        out = icalendar.Calendar()
        out.add("prodid", "-//Themi//Household calendar//EN")
        out.add("version", "2.0")
        out.add("method", "PUBLISH")
        out.add("x-wr-calname", "Themi")
        out.add("x-published-ttl", "PT1H")
        stamp = clock.now()
        for event in events:
            starts, ends = edges(event.starts, event.ends, event.all_day, tz)
            one = icalendar.Event()
            one.add("uid", self.hub.out_uid(event.id))
            one.add("dtstamp", stamp)
            one.add("dtstart", starts if event.all_day else event.starts)
            one.add("dtend", ends if event.all_day else event.ends)
            one.add("summary", event.title if titles else BUSY)
            one.add("transp", "TRANSPARENT" if event.free or event.all_day else "OPAQUE")
            out.add_component(one)
        return out.to_ical()

    async def _events(self) -> list[Event]:
        """What may go out, from the last read when that's recent enough, or when the service
        doesn't answer now."""
        async with self._reading:
            target = await self.calendar.target()
            at, now = (target.account.id, target.calendar_id), clock.now()
            held = self._held if self._held is not None and self._held[1] == at else None
            if held is None or now - held[0] >= KEEP:
                today = now.astimezone(self.hub.tz()).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                try:
                    found = await self.hub.open(target.account).read(
                        target.calendar_id, today - BACK, now + AHEAD
                    )
                except Exception as exc:
                    if held is None:
                        raise
                    log.warning("The calendar link shows its last read (%s)", type(exc).__name__)
                else:
                    held = (now, at, found)
                    self._held = held
            # Asked each time, as an event can turn out to be about health after it was read
            return [
                e
                for e in held[2]
                if on_calendar(e)
                and not self._stays_home(e, self.hub.kept_id(target.account, e.id))
            ]

    def _stays_home(self, event: Event, kept: str) -> bool:
        if event.private or about_health(event.title, event.place, event.notes):
            return True
        what_for = self.hub.what_for(kept) or event.mark or ""
        if what_for.startswith(COPY):
            return self._copy_stays_home(what_for.removeprefix(COPY))
        return bool(what_for) and any(ask(what_for) for ask in self.leave_out)

    def _copy_stays_home(self, source: str) -> bool:
        """The copy may only say "Busy", so it's the event it was made from that's asked."""
        rows = self.db.query(
            "SELECT title, location, notes, private FROM calendar_entries WHERE event_id = ?",
            (source,),
        )
        return not rows or any(
            r["private"] or about_health(r["title"], r["location"], r["notes"]) for r in rows
        )


def about_health(title: str, place: str = "", notes: str = "") -> bool:
    return bool(IN_TITLE.search(title)) or any(HEALTH.search(w) for w in (title, place, notes))


def _admin(actor: Member) -> None:
    if actor.role is not Role.ADMIN:
        raise PermissionError("only an admin makes or changes the calendar's link")
