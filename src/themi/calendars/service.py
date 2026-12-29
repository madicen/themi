"""What a calendar service provides (IN5; the Themi Calendar Plan, "What a service provides").

A `CalendarService` is one kind of account (Google); its `open(account, tz)` is one person's
calendars. What it hands back is an `Event` or a `Calendar`, never the service's own JSON, and
what goes wrong is one of the errors here. What a service can't do is in `Can`: the hub and the
features ask that, never the service's name.

`tests/integration/test_calendar_services.py` checks all of this on every service.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from themi.accounts import LinkedAccount
from themi.calendars.event import Event


class CalendarError(Exception):
    """A calendar couldn't do what was asked."""


class AccessLost(CalendarError):
    """The sign-in is refused: the account has to be linked again."""


class NotAnswering(CalendarError):
    """It couldn't be reached, or failed."""


CAN_WRITE = ("owner", "writer")  # MV1: an `access` that lets Themi write to a calendar


@dataclass(frozen=True)
class Calendar:
    id: str
    name: str
    access: str  # "owner" | "writer" | "reader", or less
    main: bool = False  # the person's own, which `main` on its service also names

    @property
    def writable(self) -> bool:
        return self.access in CAN_WRITE


@dataclass(frozen=True)
class Can:
    write: bool = False
    move: bool = False  # an event moves to another calendar in one step
    make_calendar: bool = False
    quiet: bool = False  # an event with guests changes without telling them
    unique_ids: bool = False  # an event's id is no other account's, at any service


class Calendars(Protocol):
    """One person's calendars at a service."""

    async def calendars(self) -> list[Calendar]: ...

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        """Every event overlapping [starts, ends), each date of a repeating one apart. One
        the person declined is among them, and says so; a cancelled one isn't."""
        ...

    async def get(self, calendar_id: str, event_id: str) -> Event | None:
        """One event as it is now; None if it's gone."""
        ...


class CalendarService(Protocol):
    @property
    def name(self) -> str:
        """The `provider` of its linked accounts."""
        ...

    @property
    def title(self) -> str:
        """What people call it: "Google Calendar"."""
        ...

    @property
    def can(self) -> Can: ...

    @property
    def main(self) -> str:
        """The calendar read for an account when none is chosen."""
        ...

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> Calendars:
        """`tz` is the household's, for all-day events and times without a zone."""
        ...
