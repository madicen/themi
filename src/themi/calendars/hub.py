"""The calendar hub (IN5): the services there are, and one person's calendars through whichever
one their account is at. `reader.py` reads through it; nothing outside a service's own code
asks a service directly.

Several places know an event by its id alone, so ids stay unique: an id that could be another
account's too is kept with its account's number in front (`kept_id`), and taken off again
before the service sees it.

The same meeting can be on a person's calendars at two services. `seconds` says which of the
copies Themi leaves out: the ones at a service other than the best copy's, when their shared
UID and their date are the same. Two calendars at one service are left as they are: the "same
event on two of my calendars" setting decides about those.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from themi.accounts import AccountStore, LinkedAccount
from themi.calendars.event import Event
from themi.calendars.service import CalendarError, Calendars, CalendarService


class CalendarHub:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.services: dict[str, CalendarService] = {}

    def register(self, service: CalendarService) -> None:
        self.services[service.name] = service

    def service_of(self, account: LinkedAccount) -> CalendarService:
        service = self.services.get(account.provider)
        if service is None:
            raise CalendarError(f"{account.provider} calendars aren't on in this Themi")
        return service

    def open(self, account: LinkedAccount) -> Calendars:
        return self.service_of(account).open(account, self.tz())

    def reads(self, account: LinkedAccount) -> bool:
        """Whether Themi reads this account's calendars now."""
        return account.used_for("calendar") and account.provider in self.services

    def main_of(self, account_id: int) -> str:
        """The calendar read for an account that has chosen none."""
        account = self.store.get_linked_account(account_id)
        service = self.services.get(account.provider)
        return service.main if service is not None else "primary"

    def writes(self, account_id: int) -> bool:
        """Whether an account's service lets Themi write at all."""
        service = self.services.get(self.store.get_linked_account(account_id).provider)
        return service is None or service.can.write

    def kept_id(self, account: LinkedAccount, event_id: str) -> str:
        """An event's id as Themi keeps it."""
        if self.service_of(account).can.unique_ids:
            return event_id
        return f"{account.id}:{event_id}"

    def id_there(self, account: LinkedAccount, kept: str) -> str:
        """An event's id as its service knows it."""
        if self.service_of(account).can.unique_ids:
            return kept
        return kept.removeprefix(f"{account.id}:")

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


@dataclass(frozen=True)
class Copy:
    """One of the events a person has, for `seconds`."""

    key: Hashable  # whatever tells it apart for the caller
    uid: str
    occurs: str
    service: str
    writable: bool
    main: bool  # on the calendar their new events go to
    account_id: int


def seconds(copies: Iterable[Copy]) -> set[Hashable]:
    """The keys of those left out, as the same event at another service is shown: the one Themi
    can write to, then the one on the calendar their new events go to, then the account linked
    first."""
    same: dict[tuple[str, str], list[Copy]] = {}
    for copy in copies:
        if copy.uid:
            same.setdefault((copy.uid, copy.occurs), []).append(copy)
    out: set[Hashable] = set()
    for group in same.values():
        best = min(group, key=lambda c: (not c.writable, not c.main, c.account_id))
        out |= {c.key for c in group if c.service != best.service}
    return out


def on_calendar(event: Event) -> bool:
    """Whether it's something the person has on: not one they declined, nor one with no
    length."""
    return not event.declined and event.ends > event.starts
