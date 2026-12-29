"""CR10b1: a calendar as everyone sees it, apart from where it comes from: an event's shape,
its one-line form, and each person's calendar preferences. The calendar module (Google,
the Google pack) fills these in; the day summary, travel and feedback read them without
importing the calendar's code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, ClassVar
from zoneinfo import ZoneInfo

from pydantic import field_validator

from themi import region
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.core.wording import untitled

if TYPE_CHECKING:
    from themi.accounts import AccountStore, Member

COPY = "copy:"  # F34f: the source of a copy Themi keeps of an event on another calendar
MAX_WORDS = 60


@dataclass(frozen=True)
class Entry:
    member_id: int
    title: str
    location: str
    starts_at: datetime
    ends_at: datetime
    all_day: bool
    video: bool
    source: str | None  # set for Themi's own events ("task:12")
    calendar_id: str = ""
    event_id: str = ""  # with calendar_id: the same event, read through two accounts
    notes: str = ""  # WL7: its description as plain text, for the wall; the model sees it only
    # in a delimited data block, when a place is started from the event (F71e)
    words: str = ""  # what its owner calls that calendar's events that have no title
    on_wall: bool = True  # HH18: False for one the wall, which anyone at home sees, leaves out
    plans: bool = True  # IN10a: False for one its owner said is just to see: no heads-ups

    @property
    def shown(self) -> str:
        """Its title as people see it. `title` stays what the calendar gave, so an event
        with none is still told apart from the others (`untitled`)."""
        return self.words if self.words and untitled(self.title) else self.title

    @property
    def copy_of(self) -> str:
        """The event this is Themi's copy of (F34f), or ""."""
        source = str(self.source or "")
        return source.removeprefix(COPY) if source.startswith(COPY) else ""


def _clock(moment: datetime) -> str:
    return region.clock(moment)


def event_line(entry: Entry, tz: ZoneInfo) -> str:
    begins = entry.starts_at.astimezone(tz)
    if entry.all_day:
        when = f"{begins:%a %d %b}, all day"
    else:
        ends = entry.ends_at.astimezone(tz)
        first = _clock(begins)
        if first[-2:] == _clock(ends)[-2:]:  # "10-11 am", not "10 am-11 am"
            first = first[:-3]
        when = f"{begins:%a %d %b}, {first}-{_clock(ends)}"
    text = f"{when}: {entry.shown}"
    if entry.video:
        text += " (video call)"
    elif entry.location:
        text += f" (at {entry.location})"
    return text


def sees_details(store: AccountStore, viewer: Member, owner: Member) -> bool:
    """HH4: whether `viewer` may see what's on `owner`'s calendars. Everything that shows one
    person another's events asks this; the wall, which anyone at home sees, asks its own
    switch (`wall_details`)."""
    if viewer.id == owner.id:
        return True
    chosen = store.preferences(owner.id, CalendarPreferences).calendar_details
    if chosen == "partner":
        people = store.ties.partners(owner)
    elif chosen == "people":
        people = store.ties.viewers(owner)
    else:
        return False
    return any(p.id == viewer.id for p in people)


CALENDARS_INTRO = (
    "Themi reads the calendars you choose on Accounts: titles, places and times, never "
    "descriptions or who's invited. Whoever sees them, Themi waits while you're busy."
)


class CalendarPreferences(Preferences):
    """CR7b1: the calendar module's settings for each person."""

    module: ClassVar[str] = "calendar"
    row: ClassVar[str] = "calendars"
    row_title: ClassVar[str] = "My calendars"
    row_intro: ClassVar[str] = CALENDARS_INTRO
    row_order: ClassVar[int] = 10
    # who sees their events' details (K1)
    calendar_details: str = setting(
        "me",
        "Who sees what's on my calendars",
        'Partners, and the people you pick, are on "Your people".',
        choices={"me": "Just me", "partner": "My partners", "people": "People I pick"},
    )
    wall_details: bool = setting(  # HH4
        False, "Show what's on them on the wall too, where anyone at home can see it"
    )
    private_as: str = setting(
        "Busy",
        "Show my private events on the wall as",
        "Used while the wall doesn't show what's on your calendars. Empty goes back to Busy.",
    )
    no_title: tuple[str, ...] = setting(  # "calendar id | words"
        (),
        "Names for events with no title",
        "For a calendar that hides its titles from Themi. Open an account, then Calendars "
        "Themi reads.",
        edited_on="/accounts#google",
    )
    calendar_twins: str = setting(  # F34e
        "ask",
        "The same event on two of my calendars",
        choices={
            "ask": "Ask me which to keep",
            "guess": "Merge it where Themi thinks best (with an undo)",
            "keep": "Keep both",
        },
    )
    setup_note: bool = setting(  # F29a
        True,
        "When Themi starts an event earlier to give me set-up time, note the real start in "
        "its description",
    )

    def seen_by(self) -> str:
        """For the feedback report."""
        who = {
            "me": "them only",
            "partner": "them and their partners",
            "people": "them and people they picked",
        }[self.calendar_details]
        return who + (", and on the wall" if self.wall_details else "")

    def said(self) -> str:
        said = {
            "me": "Only I see what's on them",
            "partner": "My partners see them too",
            "people": "People I picked see them too",
        }[self.calendar_details]
        return f"{said}, and the wall shows them" if self.wall_details else said

    def untitled_words(self) -> dict[str, str]:
        """What to call the events with no title, by calendar."""
        pairs = (line.rpartition(" | ") for line in self.no_title)
        return {calendar: words for calendar, _, words in pairs if calendar and words}

    @field_validator("private_as")
    @classmethod
    def _private_as(cls, value: str) -> str:
        return " ".join(value.split())[:MAX_WORDS].strip() or "Busy"

    @field_validator("calendar_details")
    @classmethod
    def _calendar_details(cls, value: str) -> str:
        if value not in ("me", "partner", "people"):
            raise ValueError("calendar details are for 'me', 'partner' or 'people'")
        return value

    @field_validator("calendar_twins")
    @classmethod
    def _calendar_twins(cls, value: str) -> str:
        if value not in ("ask", "guess", "keep"):
            raise ValueError("the same event on two calendars is ask, guess or keep")
        return value
