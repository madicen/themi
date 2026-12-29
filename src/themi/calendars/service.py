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
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo

from themi.accounts import LinkedAccount
from themi.calendars.event import Change, Draft, Event

if TYPE_CHECKING:
    from themi.calendars.series import Series


class CalendarError(Exception):
    """A calendar couldn't do what was asked."""


class AccessLost(CalendarError):
    """The sign-in is refused: the account has to be linked again."""


class NotAnswering(CalendarError):
    """It couldn't be reached, or failed."""


class EventNotFound(CalendarError):
    """There's no such event there, or its calendar isn't seen any more."""


class ChangedMeanwhile(CalendarError):
    """Someone else changed the event since it was read: read it again."""


# The person's own calendar, by the name every service answers to; it's the one read for an
# account when none is chosen, and where their new events go. It can be listed by an id too.
MAIN = "primary"
CAN_WRITE = ("owner", "writer")  # MV1: an `access` that lets Themi write to a calendar


@dataclass(frozen=True)
class Calendar:
    id: str
    name: str
    access: str  # "owner" | "writer" | "reader", or less
    main: bool = False  # the person's own: `MAIN`

    @property
    def writable(self) -> bool:
        return self.access in CAN_WRITE


@dataclass(frozen=True)
class Can:
    write: bool = False
    move: bool = False  # an event moves to another calendar in one step
    make_calendar: bool = False
    quiet: bool = False  # an event with guests changes without telling them
    series: bool = False  # a repeating event is read and made whole
    unique_ids: bool = False  # an event's id is no other account's, at any service


class Calendars(Protocol):
    """One person's calendars at a service."""

    async def calendars(self) -> list[Calendar]: ...

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        """Every event overlapping [starts, ends), each date of a repeating one apart. One
        the person declined is among them, and says so; a cancelled one isn't."""
        ...

    async def get(self, calendar_id: str, event_id: str) -> Event:
        """One event as it is now, with all of its description. One that was deleted is
        `EventNotFound`, or `cancelled` where the service keeps those."""
        ...

    # ----- for `Can.write` -----

    async def add(
        self, calendar_id: str, key: str, event: Draft, known_id: str = ""
    ) -> tuple[str, str]:
        """The event Themi has under `key`, as `event` says: made, or if it's there already
        (`known_id`, when an answer came before) written whole. The same key never makes a
        second one. Returns its id and its UID."""
        ...

    async def change(self, calendar_id: str, event: Event, change: Change) -> None:
        """`event` is as `get` gave it; what `change` doesn't name stays as it is.
        `ChangedMeanwhile` when it's another version by now."""
        ...

    async def remove(self, calendar_id: str, event_id: str) -> None:
        """Gone already counts as done."""
        ...

    async def move(self, calendar_id: str, event_id: str, to: str) -> str:
        """To another calendar of the same account, for `Can.move`. Its id there."""
        ...

    async def make_calendar(self, name: str) -> str:
        """For `Can.make_calendar`. Its id."""
        ...


class SeriesCalendars(Calendars, Protocol):
    """What `Can.series` promises besides (IN9d)."""

    async def series(self, calendar_id: str, event_id: str) -> Series:
        """All of a repeating event, by its own id or any date's. A `CalendarError` when it has
        something Themi couldn't carry somewhere else."""
        ...

    async def add_series(self, calendar_id: str, key: str, series: Series) -> str:
        """As `add`, for all of it: the same key never makes a second one, and one that was made
        in part is written whole. Its id."""
        ...

    def date_id(self, series_id: str, occurs: str) -> str:
        """The id of one date of it, from `Event.occurs`."""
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
    def company(self) -> str:
        """Whose accounts they are: "Google"."""
        ...

    @property
    def can(self) -> Can: ...

    def allowed(self, account: LinkedAccount) -> bool:
        """Whether the account's owner let Themi do all of `can`, when it was linked."""
        ...

    def plans(self, account: LinkedAccount) -> bool:
        """Whether what's on it is the person's own plans: False for one that's just to see,
        which is never busy time and gets none of Themi's own heads-ups."""
        ...

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> Calendars:
        """`tz` is the household's, for all-day events and times without a zone."""
        ...
