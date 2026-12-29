"""An event as Themi reads it, whichever service it's from (IN5).

A service hands `make` what its own format says, and gets back an `Event` with the same rules
for every service: what counts as a video call, as all day and as busy, and how long its words
may be.

Never who's invited, only how many. The description is kept as plain text cut to `MAX_NOTES`,
for the wall's Event view (WL7); it never reaches the model, since what others write into an
invitation is the riskiest text there is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from html import unescape
from typing import Any
from zoneinfo import ZoneInfo

from themi.core.wording import NO_TITLE
from themi.localtime import to_utc_iso

# F103c: a "place" that only says the event is a call.
CALL_NAME = re.compile(
    r"(?:(?:on|via)\s+)?(?:zoom|google\s+meet|(?:microsoft|ms)\s+teams|teams|skype|webex|"
    r"facetime|online|virtual)(?:\s+(?:meeting|call|video\s+call))?\W*",
    re.I,
)
TASK_BLOCK = "task-block:"  # K5: time Themi blocked for a task; never busy
MAX_TEXT = 200
MAX_NOTES = 600  # WL7: an event's notes, kept for the wall (which shortens them again)
BREAK = re.compile(r"<br\s*/?>|</p>|</div>|</li>", re.I)
TAG = re.compile(r"<[^>]+>")
VIDEO = re.compile(r"https?://\S*(?:zoom\.us|meet\.google\.com|teams\.microsoft\.com)", re.I)

When = datetime | date  # a date is an all-day event's


@dataclass(frozen=True)
class Event:
    id: str  # at its service: one date of a repeating event has its own
    title: str
    starts: datetime
    ends: datetime
    uid: str = ""  # shared by every copy of it, at any service
    occurs: str = ""  # which date of a repeating event it is, as `occurrence` writes it
    place: str = ""
    notes: str = ""
    all_day: bool = False
    call: bool = False
    busy: bool = True
    free: bool = False  # they marked it as time they're free
    guests: int = 0  # F34e: other people on it (a meeting)
    organizes: bool = True  # it's this person's own event, not an invitation
    repeats: bool = False
    mark: str | None = None  # Themi's own ("task:12"), when Themi made it
    declined: bool = False
    cancelled: bool = False  # deleted there, by a service that keeps those
    private: bool = False  # its owner marked it so, at its service
    fixed: bool = False  # one its service keeps by itself (a birthday): it can't be moved
    version: str = ""  # what it's at now, to tell whether someone changed it since
    # For changing it, never kept: its whole description, and the service's own form of it
    description: str = field(default="", repr=False)
    original: Any = field(default=None, repr=False, compare=False)


def make(
    id: str,
    title: str,
    starts: When,
    ends: When,
    tz: ZoneInfo,
    *,
    uid: str = "",
    occurs: When | None = None,
    place: str = "",
    notes: str = "",
    call_link: bool = False,
    free: bool = False,
    guests: int = 0,
    organizes: bool = True,
    repeats: bool = False,
    mark: str | None = None,
    declined: bool = False,
    cancelled: bool = False,
    private: bool = False,
    fixed: bool = False,
    version: str = "",
    description: str = "",
    original: Any = None,
) -> Event:
    begins, finishes = _moment(starts, tz), _moment(ends, tz)
    all_day = not isinstance(starts, datetime) or _whole_days(begins, finishes, tz)
    where = " ".join(place.split())[:MAX_TEXT]
    return Event(
        id=id,
        title=" ".join((title or NO_TITLE).split())[:MAX_TEXT],
        starts=begins,
        ends=finishes,
        uid=uid,
        occurs=occurrence(occurs) if occurs is not None else "",
        place=where,
        notes=_lines(notes),
        all_day=all_day,
        call=_is_call(where, call_link),
        busy=not all_day and not free and not str(mark or "").startswith(TASK_BLOCK),
        free=free,
        guests=guests,
        organizes=organizes,
        repeats=repeats,
        mark=mark or None,
        declined=declined,
        cancelled=cancelled,
        private=private,
        fixed=fixed,
        version=version,
        description=description,
        original=original,
    )


@dataclass(frozen=True)
class Draft:
    """An event for Themi to put on a calendar, whole."""

    title: str
    starts: When
    ends: When
    place: str = ""
    notes: str = ""
    free: bool = False  # a reminder, not a busy block
    mark: str = ""  # what it's for ("task:12"), kept on the event where the service can
    private: bool = False


@dataclass(frozen=True)
class Change:
    """What to change of an event: None leaves it as it is."""

    title: str | None = None
    place: str | None = None
    times: tuple[When, When] | None = None
    notes: str | None = None  # its whole description


def edges(starts: datetime, ends: datetime, all_day: bool, tz: ZoneInfo) -> tuple[When, When]:
    """An event's times to write: dates for one that's all day."""
    if all_day:
        return starts.astimezone(tz).date(), ends.astimezone(tz).date()
    return starts.astimezone(tz), ends.astimezone(tz)


def occurrence(when: When) -> str:
    """Which date of a repeating event: when it was first meant to start, however a service
    writes it."""
    return to_utc_iso(when.astimezone(UTC)) if isinstance(when, datetime) else when.isoformat()


def from_html(text: str) -> str:
    """A description some services keep as light HTML: links keep their words, tags go, and
    the lines stay lines."""
    return unescape(TAG.sub("", BREAK.sub("\n", text)))


def _moment(when: When, tz: ZoneInfo) -> datetime:
    if isinstance(when, datetime):
        return when if when.tzinfo is not None else when.replace(tzinfo=tz)
    return datetime(when.year, when.month, when.day, tzinfo=tz)


def _whole_days(begins: datetime, ends: datetime, tz: ZoneInfo) -> bool:
    """F42a (bug #201): a timed event from one local midnight to a later one covers whole
    days, as a holiday or a day off written with times does. It's an all-day event: not busy
    time, and said as all day."""
    first, last = begins.astimezone(tz), ends.astimezone(tz)
    return first.time() == last.time() == time(0) and last.date() > first.date()


def _is_call(place: str, link: bool) -> bool:
    """Whether it's a video call. F103c (bug #359): Google adds a Meet link by itself to an
    event with guests, so one with a real place is somewhere to go, link or not."""
    if VIDEO.search(place) or CALL_NAME.fullmatch(place):
        return True
    return not place and link


def _lines(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)[:MAX_NOTES]
