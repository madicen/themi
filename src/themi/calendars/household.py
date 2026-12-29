"""The household's calendar (26): the one Themi puts tasks, upkeep and copies on, for everyone.

It's a calendar called "Themi" (an admin can say another name) on an admin's account at any
service Themi can write to: the account chosen on the Accounts page, else the first one that
allows it. It's found by its name, or made where the service lets Themi make one, and
remembered in `calendars`.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass

from themi.accounts import AccountStore, LinkedAccount, Role
from themi.calendars.hub import CalendarHub
from themi.calendars.service import CalendarError, CalendarService

log = logging.getLogger(__name__)

DEFAULT_NAME = "Themi"


class CalendarSetupError(CalendarError):
    """No account can hold the household's calendar yet; something to tell an admin."""


@dataclass(frozen=True)
class CalendarTarget:
    account: LinkedAccount
    calendar_id: str


def event_id(source: str, source_id: int, family_seed: str) -> str:
    """Themi's key for an event, and its id where Themi can choose one. Google takes lowercase
    base32hex characters (0-9, a-v), so that's all there is in it.

    The family seed keeps two installs that share a calendar from colliding.
    """
    salt = hashlib.sha256(family_seed.encode()).hexdigest()[:10]
    return f"themi{salt}{source[0]}{source_id}"


class HouseholdCalendar:
    def __init__(self, store: AccountStore, hub: CalendarHub) -> None:
        self.store = store
        self.db = store.db
        self.hub = hub

    def services(self) -> list[CalendarService]:
        """The services that could hold it."""
        return [s for s in self.hub.services.values() if s.can.write]

    # ----- settings -----------------------------------------------------------

    def settings(self) -> tuple[int | None, str]:
        row = self.db.one("SELECT calendar_account_id, calendar_name FROM family WHERE id = 1")
        if row is None:
            return None, DEFAULT_NAME
        return row["calendar_account_id"], row["calendar_name"] or DEFAULT_NAME

    def eligible_accounts(self) -> list[LinkedAccount]:
        """Admins' linked accounts, in order; the ones allowed to hold the calendar."""
        able = {s.name for s in self.services()}
        admins = [m for m in self.store.list_members() if m.role is Role.ADMIN]
        return [
            a
            for m in admins
            for a in self.store.linked_accounts(m.id)
            if not a.retired and a.provider in able
        ]

    def account(self) -> LinkedAccount | None:
        """The account events go to, if one can take them."""
        chosen, _ = self.settings()
        accounts = [a for a in self.eligible_accounts() if chosen is None or a.id == chosen]
        ready = (
            a for a in accounts if a.used_for("calendar") and self.hub.service_of(a).allowed(a)
        )
        return next(ready, None)

    def problem(self) -> str | None:
        """Why events can't be written right now, in words for an admin."""
        if self.account() is not None:
            return None
        chosen, _ = self.settings()
        accounts = [a for a in self.eligible_accounts() if chosen is None or a.id == chosen]
        if not accounts:
            able = self.services()
            which = f"a {able[0].company} account" if len(able) == 1 else "an account"
            return f"No admin has linked {which} yet, so there's no calendar to write to."
        first = accounts[0]
        service = self.hub.service_of(first)
        if not any(a.enabled for a in accounts):
            return (
                f"{service.company} stopped accepting {first.address}; linking it again fixes it."
            )
        if service.allowed(first):
            return f"Themi isn't using {first.address} for calendars. My accounts turns that on."
        return (
            f"{first.address} was linked before Themi asked for calendar access. "
            "Linking it again (My accounts) adds it."
        )

    def known_at(self, account_id: int) -> str | None:
        """Its id on an account it has been written to."""
        found = self.db.scalar(
            "SELECT calendar_id FROM calendars WHERE account_id = ? AND name = ?",
            (account_id, self.settings()[1]),
        )
        return str(found) if found else None

    def leave(self, account_id: int) -> None:
        """It isn't there any more (IN15): it was moved to another account."""
        there = self.account()
        if there is None or there.id != account_id:
            self.db.execute("DELETE FROM calendars WHERE account_id = ?", (account_id,))

    def choose(self, account_id: int | None, name: str) -> None:
        name = " ".join(name.split())[:100] or DEFAULT_NAME
        if account_id is not None and account_id not in {a.id for a in self.eligible_accounts()}:
            raise ValueError("the calendar can only live on an admin's linked account")
        self.store.set_family_calendar(account_id, name)

    # ----- the calendar -------------------------------------------------------

    async def target(self) -> CalendarTarget:
        account = self.account()
        if account is None:
            raise CalendarSetupError(self.problem() or "no calendar account")
        _, name = self.settings()
        known = self.db.one(
            "SELECT calendar_id FROM calendars WHERE account_id = ? AND name = ?",
            (account.id, name),
        )
        if known:
            return CalendarTarget(account, known["calendar_id"])
        theirs = self.hub.open(account)
        found = next(
            (
                c.id
                for c in await theirs.calendars()
                if c.name.strip().lower() == name.lower() and c.writable
            ),
            None,
        )
        created = found is None
        if found is None:
            service = self.hub.service_of(account)
            if not service.can.make_calendar:
                raise CalendarSetupError(
                    f"{service.title} doesn't let Themi make a calendar. Once {account.address} "
                    f'has one called "{name}", Themi writes to it.'
                )
            found = await theirs.make_calendar(name)
            log.info("Made the %r calendar on linked account %s", name, account.id)
        self.db.execute(
            "INSERT OR REPLACE INTO calendars (account_id, name, calendar_id, created_by_themi) "
            "VALUES (?, ?, ?, ?)",
            (account.id, name, found, int(created)),
        )
        return CalendarTarget(account, found)
