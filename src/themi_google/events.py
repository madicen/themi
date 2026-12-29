"""Calendar events made and changed from chat, and suggested by booking emails (K3).

The family chose (2026-10-26), as groceries work (F5):
- asked for in their own words ("put the dentist on my calendar Tuesday at 3"): made at
  once, read back from what was stored;
- mentioned but not asked ("the plumber's coming Thursday morning"): a card;
- suggested by an email (triage finds the booking in a confirmation): a card, and after
  several approved in a row, Themi offers to make these automatic (their own rule: it covers
  only their calendar, F16a); made automatically, a message always says so;
- an event Themi made is changed or deleted at once; any other event only after a card
  (`calendar_event_change` is capped).

Dates and times come as fields (YYYY-MM-DD, HH:MM) and are checked here, not trusted: a
date that has passed, an end before the start or a time that isn't one is refused with an
example. Events go on the person's own calendar (their linked account's primary one) or on
the family "Themi" calendar for the wall (prompt 26's, under `calendar_write`).

Events Themi makes carry a private extended property ("event:<id>") and are recorded in
`themi_events`, so they're known before the next read of the calendar (K1) and show in
the context at once.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi import clock, region
from themi.accounts import LinkedAccount, Member
from themi.accounts.at_home import at_home
from themi.autonomy import Action, ExecutionContext
from themi.calendars import (
    LOOK_AHEAD,
    LOOK_BACK,
    MAIN,
    TASK_BLOCK,
    CalendarError,
    CalendarHub,
    CalendarRead,
    Change,
    Draft,
    Event,
    EventNotFound,
    edges,
    event_id,
)
from themi.calendars.entries import KeptEntries
from themi.channels.outbox import Priority
from themi.connectors.airports import is_airport_name
from themi.core.calendar_view import CalendarPreferences, Entry, event_line
from themi.core.rules import RuleError
from themi.core.tools import (
    PICTURE_LOG,
    Done,
    Proposal,
    ToolAsks,
    ToolContext,
    ToolDeclined,
    ToolFailed,
    answers_picture_question,
    staged_tool,
    tool,
)
from themi.core.wording import (  # CR10b1: the matching helpers live there
    FILLER,
    STOPWORDS,
    name_key,
    same_word,
    title_matches,
    untitled,
    words_in_common,
)
from themi.localtime import to_utc_iso
from themi.standard.places import Places, day_label, span_words
from themi_google import before_which, event_guests, keys, said_dates
from themi_google.route_stops import is_generic
from themi_google.said_dates import YEAR_AFTER

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi_google.travel import Stop
    from themi_google.triage import Verdict

log = logging.getLogger(__name__)

OWN, CHANGE, FROM_EMAIL, FAMILY = (
    "calendar_event",
    "calendar_event_change",
    "calendar_from_email",
    "calendar_write",
)
ADD, MOVE, DELETE = "calendar.add_event", "calendar.move_event", "calendar.delete_event"
MERGE = "calendar.merge_events"  # F34d
OFFER_AFTER = 3  # email events approved in a row before offering to make them automatic
EXAMPLE = "Try a date like 2026-11-03 and times like 15:00 (empty for an all-day event)."
MAX_TITLE = 120
INTENT = re.compile(r"\b(?:calendars?|schedule|book|booked)\b")
# A meal with no time is at its usual one, not all day (bug #35); the card reads it back.
MEALS = {"breakfast": "08:00", "brunch": "10:30", "lunch": "12:00", "dinner": "18:00",
         "supper": "18:00"}  # fmt: skip
# Time asked for to do something: with open tasks named, it's a block for them (K5, #131).
MAKE_TIME = re.compile(
    r"\b(?:block|time for|set aside|(?:make|find)(?: me| us)?(?: some| a little)? time)\b"
)
MEAL = re.compile(rf"\b({'|'.join(MEALS)})\b")
REPLACED_TEXT = "Replaced by the newer card."
EITHER_WEEK_TEXT = "If you meant the week of {day}, say so and I'll change it."  # F114f
CORRECTION_WINDOW = timedelta(minutes=10)  # a new card this soon after, overlapping, corrects it
ALREADY_TEXT = "Already on your calendar{why}. Nothing new was added."
# F29b (bug #159): a Google Calendar invitation carries an .ics part.
ICS_TYPES = {"text/calendar", "application/ics"}
INVITED = re.compile(r"\(([^()\s]+@[^()\s]+)\)\s*$")
CARD = "card:"  # F109a: an Entry read off a card that waits for a yes
TIMED_FROM_OLD_TEXT = (
    'With the old card gone, "{title}" is off too: its time came from it. Say so if you still '
    "want it."
)
MOVED_SINCE_TEXT = "Not needed now: that event has been changed since."
# F109c: "I deleted it by accident, can you put it back?"
PUT_BACK = re.compile(
    r"\b(?:(?:put|bring|add|get)\b[^.?!]{0,60}\bback\b(?! (?:to|by|at|from|home)\b)|"
    r"restore|undelete|re-?add)\b",
    re.I,
)
JUST_WRITTEN = timedelta(minutes=2)  # F109c: an event this new may not be on Google yet
ON_CALENDAR_TEXT = "Already on your calendar."  # F37b: a waiting card whose event came in
MAX_NOTES = 500
EVENING = 18  # F111b: an event starting from this hour can end after midnight
# F29a (idea #150): an event started earlier for set-up time says when it really starts.
SETUP_LINE = re.compile(r"^Starts at ([^.\n]+)\. The time before it is set-up time\.$", re.M)
# "...plenty of time before tutoring": an event named as the time to fit around (bug #73).
ANCHOR = re.compile(r"\b(?:before|after|until|till|ahead of|around|than)\s+(?:the\s+|my\s+)?$")


@dataclass(frozen=True)
class When:
    starts: datetime
    ends: datetime
    all_day: bool


def parse_when(day: str, start: str, end: str, today: date, tz: ZoneInfo) -> When:
    """Checked fields: a date that hasn't passed, and times (or none, for all day)."""
    try:
        on = date.fromisoformat(day.strip())
    except ValueError as exc:
        raise ToolFailed(f"'{day}' isn't a date. {EXAMPLE}") from exc
    if on < today:
        raise ToolFailed(f"{on:%a %d %b} has already gone by. {EXAMPLE}")
    if not start.strip():
        begins = datetime(on.year, on.month, on.day, tzinfo=tz)
        return When(begins, begins + timedelta(days=1), True)
    begins = _at(on, _time(start), tz)
    ends = _at(on, _time(end), tz) if end.strip() else begins + timedelta(hours=1)
    if ends < begins and _overnight(begins, ends):  # F111b (reply 810): 11:30 pm to 12:30 am
        ends = _at(on + timedelta(days=1), _time(end), tz)
    if ends <= begins:
        raise ToolFailed(f"The end ({end}) comes before the start ({start}). {EXAMPLE}")
    return When(begins, ends, False)


def _overnight(begins: datetime, ends: datetime) -> bool:
    """An evening start with an end earlier in the day, by noon and at most 12 hours on, ends
    the next day. 3 pm to 2 pm is still a mistake."""
    start, end = (m.hour * 60 + m.minute for m in (begins, ends))
    return start >= EVENING * 60 and end <= 12 * 60 and end + 24 * 60 - start <= 12 * 60


def _clock(moment: datetime) -> str:
    """ "4:00 pm": the set-up line's start, read back by _time."""
    return region.clock(moment, minutes=True)


def _at(day: date, at: time, tz: ZoneInfo) -> datetime:
    return datetime(day.year, day.month, day.day, at.hour, at.minute, tzinfo=tz)


def _time(text: str) -> time:
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*", text.lower())
    if not m:
        raise ToolFailed(f"'{text}' isn't a time. {EXAMPLE}")
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3):
        if not 1 <= hour <= 12:
            raise ToolFailed(f"'{text}' isn't a time. {EXAMPLE}")
        hour = hour % 12 + (12 if m.group(3) == "pm" else 0)
    if hour > 23 or minute > 59:
        raise ToolFailed(f"'{text}' isn't a time. {EXAMPLE}")
    return time(hour, minute)


def named_as_anchor(title: str, request_text: str) -> bool:
    """The title's words come up in what they said only as the time to fit around ("move
    that up so there's time before tutoring"): that event isn't the one to move (bug #73)."""
    said = name_key(request_text).split()
    words = [w for w in name_key(title).split() if w not in FILLER]
    hits = [i for i, w in enumerate(said) if any(same_word(w, t) for t in words)]
    return bool(hits) and all(ANCHOR.search(" ".join(said[max(0, i - 3) : i]) + " ") for i in hits)


# F80e (bug #324): words that tie an errand to another event ("before that", "right before
# we pick up Allie", "on the way to"), and how long they said it takes ("about 15 minutes").
BEFORE_CUE = re.compile(
    r"\b(before (that|then|it|we|i|you|the|my|our|his|her|their|going|heading)|right before|"
    r"just before|on (the|our|my) way( to| there)?|beforehand|ahead of)\b",
    re.I,
)
# What ties this errand to the event just after it ("before that"); "on the way" and
# "before we go" can be about another stop or plan, so a time the model sends then is kept.
JUST_BEFORE = re.compile(
    r"\b(?:before (?:that|then|it)|right before|just before|beforehand)\b", re.I
)
STAY = re.compile(
    r"\b(?:takes?|take|taking|for|spend|need|needs)\s+(?:about\s+|around\s+|roughly\s+|"
    r"maybe\s+)?(\d{1,3})\s*(?:min|mins|minutes)\b",
    re.I,
)


# F80f (bug #324): "pick up Allie at 2" is when it starts. One clock time said with "at",
# and nothing that makes it a range or a deadline ("from 1 to 2", "until 2", "by 2").
AT_TIME = re.compile(r"\bat (\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|o'?clock)?(?![\d:])", re.I)
RANGE = re.compile(
    r"\b(from|between|until|till|til|by|to|through|thru|ends?|ending|finish(es)?)\s+\d|"
    r"\d\s*(-|\u2013|to)\s*\d",
    re.I,
)


def said_start(text: str) -> tuple[time, ...]:
    """The times one "at <time>" can mean (2 → 2 am or 2 pm), when it's the only clock time
    they said and not a range or deadline; () otherwise."""
    if RANGE.search(text or ""):
        return ()
    found = AT_TIME.findall(text or "")
    if len(found) != 1:
        return ()
    hour, minute, part = int(found[0][0]), int(found[0][1] or 0), found[0][2].lower()
    if hour > 23 or minute > 59:
        return ()
    if part.startswith("a"):
        return (time(hour % 12, minute),)
    if part.startswith("p"):
        return (time(hour % 12 + 12, minute),)
    if hour > 12:
        return (time(hour, minute),)
    return (time(hour % 12, minute), time(hour % 12 + 12, minute))


CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?![\d:])", re.I)


def time_said(texts: list[str], start: str) -> bool:
    """Is this HH:MM a time in their words ("at 1:15", "1:15pm", "2 pm"; 2 can be 2 or 14)?
    A number with no colon or am/pm counts only after "at"."""
    try:
        wanted = _time(start)
    except ToolFailed:
        return True  # not a time: the other checks say so
    for text in texts:
        for found in CLOCK.finditer(text or ""):
            hour, minute, part = int(found[1]), int(found[2] or 0), (found[3] or "").lower()
            if found[2] is None and not part and not AT_TIME.match(text, max(found.start() - 3, 0)):
                continue
            if hour > 23 or minute > 59:
                continue
            hours = (
                {hour % 12} if part.startswith("a")
                else {hour % 12 + 12} if part.startswith("p")
                else {hour} if hour > 12 else {hour % 12, hour % 12 + 12}
            )  # fmt: skip
            if wanted.minute == minute and wanted.hour in hours:
                return True
    return False


def start_is_said(text: str, start: str, end: str) -> None:
    """Refuse a call that made the time they said "at" its end, not its start."""
    meant = said_start(text)
    if not meant or not end.strip():
        return
    try:
        begins = _time(start) if start.strip() else None
        ends = _time(end)
    except ToolFailed:
        return
    if ends in meant and begins not in meant:
        raise ToolFailed(
            f"They said at {region.clock(ends)}: that's when it starts. Send start {ends:%H:%M} "
            "(and end '' or later). Nothing was changed."
        )


# F81f: a note that's really an errand: an errand's verb, or a street address.
ERRAND = re.compile(
    r"\b(?:pick(?:s|ing|ed)? up|get(?:ting)?|grab(?:bing)?|drop(?:s|ping)? off|buy(?:ing)?|"
    r"fill(?:ing)? up|gas|groceries|errand)\b|\b\d{1,6}\s+\w+(?:\s+\w+)?\s+(?:st|street|ave|"
    r"avenue|rd|road|blvd|dr|drive|way|ln|lane|ct|pl)\b",
    re.I,
)
NOTE_ASKED = re.compile(
    r"\b(?:notes?|description|details?|remind(?:er)? (?:me|us) to bring)\b", re.I
)


def errand_as_note(request_text: str, notes: str) -> bool:
    """F81f: they asked for an errand on their calendar, on the way to an event, and the
    note would stand in for that errand's own event. A note they asked for in those words
    ("add a note to soccer practice: bring snacks") isn't one."""
    said = request_text or ""
    return (
        bool(notes)
        and bool(INTENT.search(name_key(said)))
        and bool(BEFORE_CUE.search(said))
        and not NOTE_ASKED.search(said)
        and bool(ERRAND.search(notes))
    )


def said_stay(*texts: str) -> timedelta | None:
    """How long they said the errand takes ("should take about 15 minutes"), or None."""
    for text in texts:
        m = STAY.search(text or "")
        if m and 0 < int(m.group(1)) <= 180:
            return timedelta(minutes=int(m.group(1)))
    return None


def _title_words(text: str) -> set[str]:
    return {w for w in name_key(text).split() if len(w) > 2 and w not in FILLER}


def tied_event(texts: list[str], title: str, timed: list[str]) -> str | None:
    """The other event an untimed errand comes before, when their words tie it to one:
    a cue ("before that") and that event's title words, or the day's only timed event."""
    if not any(BEFORE_CUE.search(t or "") for t in texts):
        return None
    own = _title_words(title)
    said = _title_words(" ".join(texts)) - own
    others = [t for t in dict.fromkeys(timed) if name_key(t) != name_key(title)]
    named = [t for t in others if (_title_words(t) - own) & said]
    if named:
        return named[0]
    return others[0] if len(others) == 1 else None


def asked_for(title: str, request_text: str) -> bool:
    """They asked for this event in their own words: the calendar (or booking) is
    mentioned, and so is every word of the title that matters."""
    said = name_key(request_text)
    if not INTENT.search(said):
        return False
    words = [w for w in name_key(title).split() if len(w) > 2 and w not in STOPWORDS]
    return bool(words) and all(re.search(rf"\b{re.escape(w)}", said) for w in words)


FROM_PICTURE = "From your picture: "  # F34n: a card for an event read off a picture
UNREAD_TEXT = (
    "The picture doesn't show {what}. Ask them in one line, saying what it does show (\"It "
    'says Saturday the 14th. Is that this month?"), rather than guessing.'
)


def from_picture(ctx: ToolContext) -> bool:
    """F34n: this event was read off their picture: one sent with this message, or the
    one their yes to Themi's question was about."""
    return ctx.picture or ctx.previous_text.startswith(PICTURE_LOG)


def answers_event_question(ctx: ToolContext, title: str, when: When, tz: ZoneInfo) -> bool:
    """F34n: a yes to Themi's question after a picture ("Jazz in the Park, Sat 14 Nov, 3 pm.
    Put it on your calendar?") asks for the event, when the question named its title and
    its day and asked about the calendar. They've seen what was read, so no card."""
    words = [w for w in name_key(title).split() if len(w) > 2 and w not in STOPWORDS]
    asked = name_key(ctx.said_before)
    if not answers_picture_question(ctx, words) or not INTENT.search(asked):
        return False
    day = when.starts.astimezone(tz)
    named = (day.strftime("%A").lower(), day.strftime("%a").lower(), rf"{day.day}(?:st|nd|rd|th)?")
    return any(re.search(rf"\b{n}\b", asked) for n in named)


def when_words(when: When, tz: ZoneInfo) -> str:
    """ "Tue 03 Nov, 3-4 pm", or "Sat 24 Oct, all day"."""
    entry = Entry(0, "", "", when.starts, when.ends, when.all_day, False, None)
    return event_line(entry, tz).split(": ", 1)[0]


def describe(title: str, when: When, location: str, tz: ZoneInfo) -> str:
    """ "Dentist, Tue 03 Nov, 3-4 pm (at Smile Dental)": the read-back, from what's stored.
    A day more than a year off, or in an earlier year, says its year ("Mon 16 Nov 2054":
    16 Nov 2054 is a Monday too, so without it the card looked like next week, F37c)."""
    entry = Entry(0, title, location, when.starts, when.ends, when.all_day, False, None)
    on, rest = event_line(entry, tz).split(": ", 1)
    day, today = when.starts.astimezone(tz).date(), clock.now().astimezone(tz).date()
    if day > today + YEAR_AFTER or day.year < today.year:
        dated = f"{day:%d %b}"  # as event_line says it: "16 Nov"
        on = on.replace(dated, f"{dated} {day.year}", 1)
    return f"{rest.split(' (at ')[0]}, {on}" + (f" (at {location})" if location else "")


@dataclass(frozen=True)
class Found:
    """An event of theirs that a tool named."""

    account_id: int
    calendar_id: str
    event_id: str
    title: str
    location: str
    when: When
    themi_id: int | None  # in themi_events: Themi made it


class Events:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db

    def install(self) -> None:
        s = self.services
        s.provide(keys.events, self)
        self.hub().followers.append(self._followed)  # IN15
        s.autonomy.executors.register(ADD)(self._execute_add)
        for name, executor in ((MOVE, self._execute_move), (DELETE, self._execute_delete),
                               (MERGE, self._execute_merge)):  # fmt: skip
            s.autonomy.executors.register(name)(event_guests.said_plainly(executor))
        s.button_handlers[before_which.KIND] = lambda event: before_which.on_button(s, event)
        s.choice_cards.add(before_which.KIND)  # F103d, F103g
        s.autonomy.dropped_listeners.append(self.on_dropped)  # F109a
        for t in (add_calendar_event, change_calendar_event, delete_calendar_event,
                  merge_calendar_events, unskip_email_sender):  # fmt: skip
            s.tools.register(t)
        if s.maybe(keys.triage) is not None:
            s.get(keys.triage).verdict_listeners.append(self.on_email)

    # ----- where events go ----------------------------------------------------------------

    def own_account(self, member: Member) -> LinkedAccount:
        store, moves = self.services.store, self.services.get(keys.account_moves)
        for account in store.linked_accounts(member.id):
            if self.hub().reads(account) and self.hub().writes(account.id):
                now = store.get_linked_account(moves.now_at(account.id, "calendar"))  # IN15
                return now if self.hub().reads(now) else account
        if self.services.maybe(keys.calendar) is None:  # IN9c: a household without Google
            raise ToolFailed(
                "They haven't added an account with a calendar Themi can write to (My accounts "
                "on the website)."
            )
        raise ToolFailed(
            "They haven't linked a Google account with calendar access (My accounts on the "
            "website)."
        )

    async def _target(self, member: Member, calendar: str) -> tuple[int, str]:
        if calendar == "family":
            shared = self.services.maybe(keys.household_calendar)
            if shared is None:
                raise ToolFailed(at_home(self.services.store, "The family calendar isn't set up."))
            target = await shared.target()
            return target.account.id, target.calendar_id
        return self.own_account(member).id, MAIN

    # ----- finding their events -----------------------------------------------------------

    def find(self, member: Member, words: str, on: str, calendar: str = "") -> list[Found]:
        """The event of theirs they mean, by its title's words (and day, and calendar, if
        given). The same event on their calendar and the family's (one copied from the
        other: same title and times) comes back as both copies, to change together (F29a,
        bug #154: every change failed with "more than one matches")."""
        tz = self.tz()
        day = date.fromisoformat(on) if on.strip() else None
        start = _at(day or self.today(), time(0), tz)
        end = start + (timedelta(days=1) if day else timedelta(days=60))
        found: dict[str, Found] = {}
        for row in self.db.query(
            "SELECT * FROM themi_events WHERE member_id = ? AND deleted_at IS NULL "
            "AND ends_at > ? AND starts_at < ?",
            (member.id, to_utc_iso(start), to_utc_iso(end)),
        ):
            found[row["event_id"]] = self.found_of(row, row["id"])
        for row in self.db.query(
            "SELECT * FROM calendar_entries WHERE member_id = ? AND ends_at > ? AND starts_at < ? "
            "AND second = 0",
            (member.id, to_utc_iso(start), to_utc_iso(end)),
        ):
            if row["event_id"] not in found:
                found[row["event_id"]] = self.found_of(row, None)
        matches = [f for f in found.values() if title_matches(words, f.title)]
        if calendar in ("mine", "family"):
            # F34d, bug #174: "mine" for their only match, on the shared family calendar,
            # found nothing. The calendar only picks between copies.
            picked = [f for f in matches if self.on_family(f) == (calendar == "family")]
            matches = picked or matches
        if len(matches) == 1 or (matches and self._copies(matches)):
            return matches
        listed = "; ".join(
            f"{f.title} ({when_words(f.when, tz)}, {self.calendar_words(f)})" for f in matches[:6]
        )
        if matches:
            raise ToolFailed(
                f'More than one event matches "{words}": {listed}. Ask which, or give its date.'
            )
        raise ToolFailed(
            f'No event of theirs matches "{words}"{f" on {day:%a %d %b}" if day else ""}.'
        )

    async def event_like(self, member: Member, words: str, on: str) -> Entry:
        """F71b (bug #311): another of their events, by its title's words and day, past days too
        ("the same place as my intake on Tuesday"), read from what the calendar read keeps or,
        further back, from Google (`entries_between`); F71e starts a place from one. Fails
        with what's on that day when nothing or more than one matches, so the model can pick
        or ask; never a guess."""
        busy = self.services.maybe(keys.calendars)
        if busy is None:
            raise ToolFailed("Themi can't read their calendar. Ask them for the address.")
        tz = self.tz()
        try:
            day = date.fromisoformat(on.strip()) if on.strip() else None
        except ValueError:
            raise ToolFailed(
                f"'{on}' isn't a date: give YYYY-MM-DD, or ''. Nothing changed."
            ) from None
        if day is not None:
            start = _at(day, time(0), tz)
            rows = await busy.entries_between(member, start, start + timedelta(days=1))
            where = f"on {day:%a %d %b}"
        else:
            today = _at(self.today(), time(0), tz)
            rows = busy.entries(member, today - LOOK_BACK, today + LOOK_AHEAD)
            where = "in the last week or the next two"
        seen: dict[tuple[str, datetime], Entry] = {}
        for row in rows:  # one event read through two accounts, or on two calendars
            seen.setdefault((name_key(row.title), row.starts_at), row)
        distinct = list(seen.values())
        matches = [e for e in distinct if title_matches(words, e.title)]

        def listed(entries: list[Entry]) -> str:
            return "; ".join(
                f"{e.title} ({when_words(When(e.starts_at, e.ends_at, e.all_day), tz)}, "
                f"{e.location or 'no location'})"
                for e in entries[:5]
            )

        if len(matches) == 1:
            found = matches[0]
            if not found.location.strip():
                at = when_words(When(found.starts_at, found.ends_at, found.all_day), tz)
                raise ToolFailed(
                    f"{found.title} ({at}) has no location on the calendar. Ask them for the "
                    "address. Nothing changed."
                )
            return found
        if matches:
            raise ToolFailed(
                f'More than one event {where} matches "{words}": {listed(matches)}. Ask which. '
                "Nothing changed."
            )
        if not distinct:
            raise ToolFailed(
                f"Themi sees nothing on their calendar {where}. Ask them for the address; don't "
                "guess one. Nothing changed."
            )
        raise ToolFailed(
            f'Nothing called "{words}" {where}. That has: {listed(distinct)}. Pick the one they '
            "meant, or ask. Nothing changed."
        )

    def family_calendars(self) -> set[str]:
        """The family calendar's ids: the one Themi writes to for the wall (prompt 26)."""
        rows = self.db.query(
            "SELECT calendar_id FROM calendars UNION "
            "SELECT calendar_id FROM themi_events WHERE calendar_id != 'primary'"
        )
        return {r["calendar_id"] for r in rows}

    async def is_gone(self, found: Found) -> bool:
        """F109c: whether Google no longer has this event where Themi knows it (deleted there;
        it keeps those as cancelled). Not found at all counts only for Themi's own: for another
        it can be a calendar they no longer see. Raises when Google can't be asked."""
        try:
            event = await self.hub().get(found.account_id, found.calendar_id, found.event_id)
        except EventNotFound:
            return found.themi_id is not None
        return event.cancelled

    async def mark_gone(self, found: Found) -> None:
        """F109c: deleted by someone in Google: it's off everywhere Themi keeps it."""
        if found.themi_id is not None:
            self.db.execute(
                "UPDATE themi_events SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                (to_utc_iso(clock.now()), found.themi_id),
            )
        self.hub().gone(found.event_id)
        KeptEntries(self.db).remove(found.event_id)
        await self.withdraw_changes(found.event_id)
        self.forget_ranges()

    async def still_there(self, copies: list[Found]) -> list[Found]:
        """F109c: the copies to change or delete that Google still has. With none left, says
        so. When Google can't be asked, they're taken to be there: the change itself fails."""
        kept = []
        for each in copies:
            try:
                gone = await self.is_gone(each)
            except Exception as exc:
                log.info("Couldn't check an event before changing it (%s)", type(exc).__name__)
                gone = False
            if gone:
                await self.mark_gone(each)
            else:
                kept.append(each)
        if not kept:
            first = copies[0]
            raise ToolFailed(
                f"{describe(first.title, first.when, first.location, self.tz())} was deleted in "
                f"{self.service_name(first.account_id)}, so there's nothing to change. Say so, "
                "and offer to put it back "
                "(add_calendar_event with its title, once they say so)."
            )
        return kept

    async def notice_gone(self, read: CalendarRead) -> None:
        """F109c: after an account's calendars are read, Themi's own events that should be
        among them and aren't: one deleted in Google is marked so; one only moved isn't.
        Time blocked for a task is left to `blocks.tick`."""
        rows = self.db.query(
            "SELECT * FROM themi_events WHERE account_id = ? AND deleted_at IS NULL "
            "AND event_id != '' AND source NOT LIKE ? AND starts_at >= ? AND ends_at <= ? "
            "AND created_at < ?",
            (read.account_id, f"{TASK_BLOCK}%", to_utc_iso(read.since), to_utc_iso(read.until),
             to_utc_iso(clock.now() - JUST_WRITTEN)),
        )  # fmt: skip
        anywhere = set().union(*read.ids.values()) if read.ids else set()
        for row in rows:
            if row["calendar_id"] not in read.ids or row["event_id"] in anywhere:
                continue
            found = self.found_of(row, row["id"])
            try:
                gone = await self.is_gone(found)
            except Exception as exc:
                log.info("Couldn't check an event that wasn't read (%s)", type(exc).__name__)
                continue
            if gone:
                await self.mark_gone(found)

    async def put_back(self, member: Member, title: str) -> Found | None:
        """F109c: the event Themi made that they want back: still to end, with this title, and
        deleted (here, or in Google since the last read). None when it's still there, or
        there's none. Raises when Google can't be asked."""
        rows = self.db.query(
            "SELECT * FROM themi_events WHERE member_id = ? AND source NOT LIKE ? "
            "AND event_id != '' AND ends_at > ? ORDER BY deleted_at IS NOT NULL, "
            "deleted_at DESC, id DESC",
            (member.id, f"{TASK_BLOCK}%", to_utc_iso(clock.now())),
        )
        for row in rows:
            if not (title_matches(title, row["title"]) or title_matches(row["title"], title)):
                continue
            found = self.found_of(row, row["id"])
            if row["deleted_at"] is None:
                if not await self.is_gone(found):
                    return None
                await self.mark_gone(found)
            return found
        return None

    def on_family(self, found: Found) -> bool:
        return found.calendar_id in self.family_calendars()

    def where_words(self, calendar: str) -> str:
        """For the person: "family" or "mine", as an event was asked for."""
        family = calendar == "family"
        return at_home(self.services.store, "the family calendar") if family else "your calendar"

    def calendar_words(self, found: Found, *, to_them: bool = False) -> str:
        """For the model ("their calendar"), or `to_them`, for the person ("your calendar")."""
        if self.on_family(found):
            return at_home(self.services.store, "the family calendar")
        return "your calendar" if to_them else "their calendar"

    def _copies(self, matches: list[Found]) -> bool:
        """One event on two calendars: the same title and times, one copy per calendar."""
        first = matches[0]
        return (
            len({f.calendar_id for f in matches}) == len(matches)
            and all(
                name_key(f.title) == name_key(first.title) and f.when == first.when for f in matches
            )
            and any(self.on_family(f) for f in matches)
        )

    @staticmethod
    def found_of(row: dict[str, Any], themi_id: int | None) -> Found:
        when = When(
            datetime.fromisoformat(row["starts_at"]),
            datetime.fromisoformat(row["ends_at"]),
            bool(row["all_day"]),
        )
        return Found(
            row["account_id"], row["calendar_id"], row["event_id"], row["title"],
            row["location"], when, themi_id,
        )  # fmt: skip

    def made_that_day(self, member: Member, calendar: str, title: str, when: When) -> Found | None:
        """An event Themi made on that calendar with this title on the same day (bug #35:
        the lunch went on three times)."""
        tz = self.tz()
        start = _at(when.starts.astimezone(tz).date(), time(0), tz)
        whose = (
            "calendar_id != 'primary'"
            if calendar == "family"
            else ("calendar_id = 'primary' AND member_id = ?")
        )
        for row in self.db.query(
            f"SELECT * FROM themi_events WHERE {whose} AND deleted_at IS NULL "
            "AND source NOT LIKE ? AND starts_at >= ? AND starts_at < ?",
            (
                *(() if calendar == "family" else (member.id,)),
                f"{TASK_BLOCK}%", to_utc_iso(start), to_utc_iso(start + timedelta(days=1)),
            ),
        ):  # fmt: skip
            if name_key(row["title"]) == name_key(title):
                return self.found_of(row, row["id"])
        return None

    def waiting(self, member: Member) -> list[Entry]:
        """F109a: the events they asked for in chat whose cards wait for a yes, still to
        start: "the clinic at 11:30, and before then drop the kid off" times the errand from
        the clinic's card. Their `event_id` is the card (`card_of`)."""
        rows = self.db.query(
            "SELECT id, payload FROM pending_actions WHERE member_id = ? AND executor = ? "
            "AND status IN ('pending', 'snoozed') ORDER BY id",
            (member.id, ADD),
        )
        found = []
        for row in rows:
            payload = json.loads(row["payload"])
            when = _payload_when(payload)
            if payload.get("source") != "chat" or when.all_day or when.starts <= clock.now():
                continue
            found.append(
                Entry(member.id, str(payload["title"]), str(payload.get("location") or ""),
                      when.starts, when.ends, False, False, None,
                      event_id=f"{CARD}{row['id']}")
            )  # fmt: skip
        return found

    def timed_from(self, card: int) -> list[tuple[int, str]]:
        """F109a: the errands (card and title) waiting that were timed from that card."""
        rows = self.db.query(
            "SELECT id, payload FROM pending_actions WHERE executor = ? "
            "AND status IN ('pending', 'snoozed') ORDER BY id",
            (ADD,),
        )
        found = [(row["id"], json.loads(row["payload"])) for row in rows]
        return [(i, str(p["title"])) for i, p in found if p.get("after_card") == card]

    async def on_dropped(self, action: Action, by_them: bool) -> None:
        """F109a: an errand timed from an event that isn't going on goes with it."""
        if action.executor != ADD:
            return
        why = "isn't going on the calendar" if by_them else "has changed"
        for card, _ in self.timed_from(action.id):
            await self.services.autonomy.withdraw(
                card, f"Taken back: it was timed from {action.payload['title']}, which {why}."
            )

    async def replace_waiting(self, member: Member, payload: dict[str, Any]) -> tuple[str, ...]:
        """A card still waiting for the same event (title, day and calendar) gives way to the
        new one; the very same event is already waiting, so nothing new (bug #35). A card
        asked for from chat in the last few minutes, the same day and overlapping times, is
        one this corrects, even with another title or length (F29d, bug #157). Returns what to
        say of errands that were timed from the old card, and went with it (F109a)."""
        lines: list[str] = []
        tz = self.tz()
        starts = datetime.fromisoformat(payload["starts"])
        ends = datetime.fromisoformat(payload["ends"])
        day = starts.astimezone(tz).date()
        recent = clock.now() - CORRECTION_WINDOW
        for row in self.db.query(
            "SELECT id, payload, created_at FROM pending_actions WHERE member_id = ? "
            "AND executor = ? AND status IN ('pending', 'snoozed') ORDER BY id",
            (member.id, ADD),
        ):
            old = json.loads(row["payload"])
            old_starts = datetime.fromisoformat(old["starts"])
            old_ends = datetime.fromisoformat(old["ends"])
            if (  # F114f: "I meant the week after": the card that asked which week gives way
                old.get("either_week")
                and old.get("calendar") == payload["calendar"]
                and old_starts.astimezone(tz).date() != day
                and datetime.fromisoformat(row["created_at"]) >= recent
                and name_key(str(old.get("title", ""))) == name_key(payload["title"])
            ):
                await self.services.autonomy.withdraw(row["id"], REPLACED_TEXT)
                continue
            if (
                old.get("calendar") != payload["calendar"]
                or old_starts.astimezone(tz).date() != day
            ):
                continue
            same_title = name_key(str(old.get("title", ""))) == name_key(payload["title"])
            correcting = (
                old.get("source") == "chat" == payload.get("source")
                and datetime.fromisoformat(row["created_at"]) >= recent
                and old_starts < ends
                and starts < old_ends
            )
            if not (same_title or correcting):
                continue
            if same_title and (old["starts"], old["ends"]) == (payload["starts"], payload["ends"]):
                raise ToolDeclined("That's already waiting for a yes on its card.")
            lines += [TIMED_FROM_OLD_TEXT.format(title=t) for _, t in self.timed_from(row["id"])]
            await self.services.autonomy.withdraw(row["id"], REPLACED_TEXT)
        return tuple(lines)

    async def withdraw_changes(self, event_id: str, keep: int | None = None) -> None:
        """Cards still waiting to move or delete this event give way: a newer change was
        asked for or made (bug #81: a declined move came back after another was approved)."""
        for row in self.db.query(
            "SELECT id, executor, payload FROM pending_actions WHERE executor IN (?, ?) "
            "AND status IN ('pending', 'snoozed') ORDER BY id",
            (MOVE, DELETE),
        ):
            if row["id"] != keep and json.loads(row["payload"]).get("event_id") == event_id:
                await self.services.autonomy.withdraw(row["id"], MOVED_SINCE_TEXT)

    # ----- doing it -----------------------------------------------------------------------

    async def _execute_add(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        from_email = str(payload["source"]).startswith("email:")
        if (
            from_email
            and payload["calendar"] == "mine"
            and await self._there_now(ctx.member, payload)
        ):
            # Bug #159: the card waited three hours, and the invitation was on his calendar
            # by then (accepted in Gmail, or Google's own invitations setting).
            why = ", from the invitation" if payload.get("invitation") else ""
            return ALREADY_TEXT.format(why=why)
        _, text = await self.make(ctx.member, payload, ctx.idempotency_key)
        more = [
            When(datetime.fromisoformat(a), datetime.fromisoformat(b), bool(payload["all_day"]))
            for a, b in payload.get("more", ())
        ]
        for when in more:  # F114f: each with a key of its own, so a retry makes none twice
            each = {**payload, "starts": when.starts.isoformat(), "ends": when.ends.isoformat()}
            day = when.starts.astimezone(self.tz()).date()
            await self.make(ctx.member, each, f"{ctx.idempotency_key}-{day}")
        if more:
            text = f"{text.removesuffix('.')}{_more_words(more, self.tz())}."
        if from_email:
            await self._after_email_event(ctx, text)
        return text

    async def _there_now(self, member: Member, payload: dict[str, Any]) -> bool:
        """Is this booking on their calendar now, read from Google rather than the last
        calendar read (F29b), judged as `same_booking` does (F37b)?"""
        tz = self.tz()
        when = _payload_when(payload)
        day = when.starts.astimezone(tz).date()
        try:
            account = self.own_account(member)
            theirs = (
                await self.hub()
                .open(account)
                .read(
                    MAIN,
                    datetime.combine(day, time(), tz),
                    datetime.combine(day + timedelta(days=1), time(), tz),
                )
            )
        except (ToolFailed, CalendarError) as exc:
            log.info("Couldn't check the calendar before adding an email's event: %s", exc)
            return False
        title, location = str(payload["title"]), str(payload.get("location") or "")
        for each in theirs:
            if each.mark:
                continue  # Themi's own: made_that_day and the card's own key cover those
            if same_booking(title, location, when, self._read_found(account.id, each), tz):
                return True
        return False

    def _read_found(self, account_id: int, event: Event) -> Found:
        return Found(
            account_id, MAIN, event.id, event.title, event.place,
            When(event.starts, event.ends, event.all_day), None,
        )  # fmt: skip

    async def make(self, member: Member, payload: dict[str, Any], key: str) -> tuple[int, str]:
        """Put an event on the calendar from an add payload; returns its `themi_events` id
        and the read-back. `key` (the action's) keeps a retry from making it twice."""
        tz = self.tz()
        when = When(
            datetime.fromisoformat(payload["starts"]),
            datetime.fromisoformat(payload["ends"]),
            bool(payload["all_day"]),
        )
        title, location = str(payload["title"]), str(payload.get("location") or "")
        account_id, calendar_id = await self._target(member, str(payload["calendar"]))
        made = self.db.one("SELECT * FROM themi_events WHERE action_key = ?", (key,))
        if made is None:  # idempotent: a retry doesn't make it twice
            themi_id = self.db.execute(
                "INSERT INTO themi_events (member_id, account_id, calendar_id, event_id, title, "
                "location, starts_at, ends_at, all_day, source, action_key, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    member.id, account_id, calendar_id, f"waiting:{key}", title, location,
                    to_utc_iso(when.starts), to_utc_iso(when.ends), int(when.all_day),
                    payload["source"], key, to_utc_iso(clock.now()),
                ),
            )  # fmt: skip
            # Until its service answers, the row holds Themi's own key for the event
            eid = event_id("event", themi_id, self._seed())
            self.db.execute("UPDATE themi_events SET event_id = ? WHERE id = ?", (eid, themi_id))
        else:
            themi_id, eid = made["id"], made["event_id"]
        eid = await self._write(
            account_id, calendar_id, eid, title, location, when, themi_id,
            description=str(payload.get("details") or ""),
        )  # fmt: skip
        # F65e (bug #277): the family calendar's too, for everyone who reads it; before, it
        # waited for the next calendar read.
        if made is not None:  # F109c: a retry's: it's on now, whatever a read made of it
            self.db.execute("UPDATE themi_events SET deleted_at = NULL WHERE id = ?", (themi_id,))
        self._show(member, account_id, calendar_id, eid, title, location, when, themi_id,
                   only_readers=payload["calendar"] == "family")  # fmt: skip
        self.forget_ranges()
        where = self.where_words(payload["calendar"])
        return themi_id, f"On {where}: {describe(title, when, location, tz)}."

    async def _execute_move(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """A change to one event, on each copy of it (F29a): its times, and any new title,
        location or notes the payload carries (a payload from before F29a has only times)."""
        when = When(
            datetime.fromisoformat(payload["starts"]),
            datetime.fromisoformat(payload["ends"]),
            bool(payload["all_day"]),
        )
        title, location = payload.get("new_title"), payload.get("new_location")
        copies = [payload, *payload.get("also", [])]
        for each in copies:
            found = self.payload_found(each)
            await self.change_event(found, when, title, location, payload)
            await self.withdraw_changes(found.event_id, keep=ctx.action_id)
        first = self.payload_found(payload)
        shown = describe(title or first.title, when,
                         first.location if location is None else location, self.tz())  # fmt: skip
        both = " (on both calendars)" if len(copies) > 1 else ""
        only_times = title is None and location is None and not payload.get("notes")
        return f"{'Moved' if only_times else 'Changed'}: {shown}{both}."

    async def change_event(
        self, found: Found, when: When, title: str | None, location: str | None,
        payload: dict[str, Any],
    ) -> None:  # fmt: skip
        """Only what was asked for changes; everything else on the event stays as it is there
        (a description is read only here, to add to it, and never kept: the plan's privacy)."""

        def edit(event: Event) -> Change:
            before = event.description
            after = self._notes(before, found, when, payload)
            return Change(
                title=title,
                place=location,
                times=edges(when.starts, when.ends, when.all_day, self.tz())
                if when != found.when
                else None,
                notes=after if after != before else None,
            )

        try:
            now = await self.hub().change(
                found.account_id, found.calendar_id, found.event_id, edit,
                guests_ok=bool(payload.get("guests_ok")),
            )  # fmt: skip
            event_id, new_title, new_location = found.event_id, now.title, now.place
        except EventNotFound:  # F109c: deleted there, or not there at all
            if found.themi_id is None:
                raise
            # Themi's own, gone from its calendar: written again whole
            new_title = found.title if title is None else title
            new_location = found.location if location is None else location
            event_id = await self._write(
                found.account_id, found.calendar_id, found.event_id, new_title, new_location,
                when, found.themi_id,
            )  # fmt: skip
        if found.themi_id is not None:
            self.db.execute(
                "UPDATE themi_events SET event_id = ?, title = ?, location = ?, starts_at = ?, "
                "ends_at = ?, all_day = ? WHERE id = ?",
                (event_id, new_title, new_location, to_utc_iso(when.starts), to_utc_iso(when.ends),
                 int(when.all_day), found.themi_id),
            )  # fmt: skip
        KeptEntries(self.db).change(
            found.event_id, new_title, new_location, when.starts, when.ends, all_day=when.all_day
        )
        self.forget_ranges()  # F65e

    def _notes(self, description: str, found: Found, when: When, payload: dict[str, Any]) -> str:
        notes = payload.get("notes") or {}
        text = str(notes.get("text") or "").strip()
        if text:
            description = (
                text
                if notes.get("mode") == "replace"
                else (f"{description.rstrip()}\n{text}" if description.strip() else text)
            )
        if not payload.get("setup_note") or when.all_day:
            return description
        tz = self.tz()
        line = SETUP_LINE.search(description)
        if line is not None:  # moved before: its real start is the one already noted
            try:
                real = _at(when.starts.astimezone(tz).date(), _time(line.group(1)), tz)
            except ToolFailed:
                return description
        elif payload.get("earlier"):  # started earlier, the same end: set-up time
            real = found.when.starts.astimezone(tz)
        else:
            return description
        description = SETUP_LINE.sub("", description).strip()
        if when.starts < real < when.ends:
            setup = f"Starts at {_clock(real)}. The time before it is set-up time."
            description = f"{setup}\n{description}".strip()
        return description

    async def _execute_delete(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        copies = [payload, *payload.get("also", [])]
        for each in copies:
            found = self.payload_found(each)
            await self.hub().remove(
                found.account_id, found.calendar_id, found.event_id,
                guests_ok=bool(payload.get("guests_ok")),
            )  # fmt: skip
            if found.themi_id is not None:
                self.db.execute(
                    "UPDATE themi_events SET deleted_at = ? WHERE id = ?",
                    (to_utc_iso(clock.now()), found.themi_id),
                )
            KeptEntries(self.db).remove(found.event_id)
            await self.withdraw_changes(found.event_id, keep=ctx.action_id)
        self.forget_ranges()  # F65e
        found = self.payload_found(payload)
        both = " (both calendars)" if len(copies) > 1 else ""
        shown = describe(found.title, found.when, "", self.tz())
        return f"Deleted from the calendar{both}: {shown}."

    async def _execute_merge(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """F34d: the kept event takes the detailed one's title, place and times and both sets
        of notes; the other goes (or, kept on both, gets the same)."""
        keep, other = self.payload_found(payload["keep"]), self.payload_found(payload["other"])
        when = When(
            datetime.fromisoformat(payload["starts"]),
            datetime.fromisoformat(payload["ends"]),
            bool(payload["all_day"]),
        )
        title, location = str(payload["title"]), str(payload["location"])
        notes = [await self._description(keep), await self._description(other)]
        merged = "\n".join(dict.fromkeys(n.strip() for n in notes if n.strip()))
        each: dict[str, Any] = {"guests_ok": payload.get("guests_ok")}
        if merged:
            each["notes"] = {"text": merged, "mode": "replace"}
        await self.change_event(keep, when, title, location, each)
        await self.withdraw_changes(keep.event_id, keep=ctx.action_id)
        if payload.get("both"):
            await self.change_event(other, when, title, location, each)
        else:
            await self._execute_delete(
                {**payload["other"], "guests_ok": payload.get("guests_ok")}, ctx
            )
        await self.withdraw_changes(other.event_id, keep=ctx.action_id)
        shown = describe(title, when, location, self.tz())
        where = "both calendars" if payload.get("both") else self.calendar_words(keep, to_them=True)
        return f"Merged into one event on {where}: {shown}."

    def merge_payload(self, a: Found, b: Found, keep_on: str) -> tuple[dict[str, Any], str]:
        """A merge of two events (F34d, and F34e's twins): the fuller one's title, place and
        times; kept on the fuller one's calendar unless `keep_on` says 'mine', 'family' or
        'both'. Returns the payload and the card's summary."""
        detailed, placeholder = _fuller(a, b)
        keep, other = detailed, placeholder
        if keep_on in ("mine", "family") and self.on_family(a) != self.on_family(b):
            wanted = keep_on == "family"
            keep, other = (a, b) if self.on_family(a) == wanted else (b, a)
        when = detailed.when
        location = detailed.location or placeholder.location
        payload = {
            "keep": _found_payload(keep),
            "other": _found_payload(other),
            "title": detailed.title,
            "location": location,
            "starts": when.starts.isoformat(),
            "ends": when.ends.isoformat(),
            "all_day": when.all_day,
            "both": keep_on == "both",
        }
        where = "both calendars" if keep_on == "both" else self.calendar_words(keep, to_them=True)
        summary = (
            f"Merging {placeholder.title} into {detailed.title}, {when_words(when, self.tz())}"
            f"{f', at {location}' if location else ''}: one event on {where}"
        )
        return payload, summary

    async def _description(self, found: Found) -> str:
        """An event's description, read to merge it and never kept (the plan's privacy)."""
        try:
            event = await self.hub().get(found.account_id, found.calendar_id, found.event_id)
        except EventNotFound:
            return ""
        return event.description

    async def _write(
        self, account_id: int, calendar_id: str, eid: str, title: str, location: str,
        when: When, themi_id: int, *, description: str = "",
    ) -> str:  # fmt: skip
        """One of Themi's own, made or written whole. Its id from here on, kept in its row."""
        mark = self._marker(themi_id)
        starts, ends = edges(when.starts, when.ends, when.all_day, self.tz())
        # F34n: a description is a ticket's booking number
        event = Draft(title, starts, ends, location, description, mark=mark)
        key = self.hub().key_of(eid)
        made = await self.hub().write(mark, key, account_id, calendar_id, event)
        if made != eid:
            self.db.execute("UPDATE themi_events SET event_id = ? WHERE id = ?", (made, themi_id))
        return made

    def moved(
        self, event_id: str, account_id: int, calendar_id: str, new_event_id: str
    ) -> int | None:
        """MV1: an event Themi made, moved to another calendar: its record follows. Returns
        its id in `themi_events`, or None when Themi didn't make it."""
        themi_id = self.db.scalar(
            "SELECT id FROM themi_events WHERE event_id = ? AND deleted_at IS NULL", (event_id,)
        )
        if themi_id is None:
            return None
        self.db.execute(
            "UPDATE themi_events SET account_id = ?, calendar_id = ?, event_id = ? WHERE id = ?",
            (account_id, calendar_id, new_event_id, themi_id),
        )
        self.hub().moved(event_id, account_id, calendar_id, new_event_id)
        self.forget_ranges()
        return int(themi_id)

    def _followed(self, event_id: str, account_id: int, calendar_id: str, new: str) -> None:
        self.db.execute(
            "UPDATE themi_events SET account_id = ?, calendar_id = ?, event_id = ? "
            "WHERE event_id = ? AND deleted_at IS NULL",
            (account_id, calendar_id, new, event_id),
        )
        self.forget_ranges()

    def _marker(self, themi_id: int) -> str:
        """What the event carries: "task-block:<task>" for time blocked for a task (K5: never
        busy time), else "event:<id>"."""
        source = self.db.scalar("SELECT source FROM themi_events WHERE id = ?", (themi_id,))
        return source if str(source or "").startswith(TASK_BLOCK) else f"event:{themi_id}"

    def forget_ranges(self) -> None:
        """F65e (bug #277): the wall's ranges read straight from Google (F59f's month) are
        read again, so a change Themi just made shows."""
        reader = self.services.maybe(keys.calendars)
        if reader is not None and hasattr(reader, "forget_ranges"):
            reader.forget_ranges()

    def _show(
        self, member: Member, account_id: int, calendar_id: str, eid: str, title: str,
        location: str, when: When, themi_id: int, *, only_readers: bool = False,
    ) -> None:  # fmt: skip
        """Into the calendar read (K1) now, rather than at the next refresh: for everyone
        whose account reads that calendar (F65e: the family calendar is on both), else for
        `member` (`only_readers`: nobody, when nobody reads it)."""
        readers = [
            (r["member_id"], r["account_id"])
            for r in self.db.query(
                "SELECT a.member_id, a.id AS account_id FROM member_calendars c "
                "JOIN linked_accounts a ON a.id = c.account_id WHERE c.calendar_id = ? "
                "ORDER BY a.id",
                (calendar_id,),
            )
        ]
        if not readers and not only_readers:
            readers = [(member.id, account_id)]
        marker = self._marker(themi_id)
        KeptEntries(self.db).add(
            readers, calendar_id, eid, title, location, when.starts, when.ends,
            all_day=when.all_day, source=marker,
            busy=not when.all_day and not marker.startswith(TASK_BLOCK),
        )  # fmt: skip

    def payload_found(self, payload: dict[str, Any]) -> Found:
        when = When(
            datetime.fromisoformat(payload["was_starts"]),
            datetime.fromisoformat(payload["was_ends"]),
            bool(payload["was_all_day"]),
        )
        return Found(
            int(payload["account_id"]), str(payload["calendar_id"]), str(payload["event_id"]),
            str(payload["title"]), str(payload.get("location") or ""), when,
            payload.get("themi_id"),
        )  # fmt: skip

    # ----- from email ---------------------------------------------------------------------

    async def on_email(
        self, member: Member, account: LinkedAccount, row: dict[str, Any], verdict: Verdict
    ) -> None:
        """Triage's verdict listener: a booking in a new confirmation becomes a card."""
        event = verdict.event
        if event is None or row["initial"]:
            return
        source = f"email:{row['id']}"
        if self.skipped(member, str(row["from_address"])):
            log.info("Email %s's booking: they skip this sender's calendar offers", row["id"])
            return
        if self.db.one(
            "SELECT 1 FROM pending_actions WHERE category = ? AND payload LIKE ?",
            (FROM_EMAIL, f'%"source": "{source}"%'),
        ):
            return
        try:
            when = parse_when(event["date"], event["start"], event["end"], self.today(), self.tz())
        except ToolFailed:
            log.info("Email %s's booking had no usable date or time", row["id"])
            return
        title = event["title"][:MAX_TITLE]
        payload = _add_payload(title, event["location"], when, "mine", source)
        invited = _invitation(row)
        if invited and invited.lower() == account.address.lower():
            # Sent to the account whose calendar Themi reads: Google puts invitations there
            # itself, so adding it would make a second copy (bug #159).
            log.info("Email %s is an invitation to %s, on its calendar already", row["id"], invited)
            return
        if self._already(member, payload):
            log.info("Email %s's booking is on the calendar, or waiting, already", row["id"])
            return
        to = f" (an invitation sent to {invited})" if invited else ""
        payload["invitation"] = invited is not None
        await self.services.autonomy.stage(
            FROM_EMAIL,
            member,
            f"From an email: {describe(title, when, event['location'], self.tz())}, for your "
            f"calendar{to}",
            payload,
            ADD,
            expires=when.ends,  # a card about a delivery that's been and gone: no use (F15b)
        )

    def _already(self, member: Member, payload: dict[str, Any]) -> bool:
        """Something like it is on their calendars that day, or waiting on a card (bug #101:
        the tutoring she'd had added came back as a card, twice, from its emails; bug #187:
        the Meta visit was there as "Samuel | Craig, Gina, and 2 more people", 12-2:30 pm).
        `same_booking` judges it."""
        return self._like_it(member, payload) is not None or any(
            same_booking(
                str(payload["title"]), str(payload.get("location") or ""),
                _payload_when(payload), _payload_as_found(old), self.tz(),
            )
            for row in self.db.query(
                "SELECT payload FROM pending_actions WHERE member_id = ? AND executor = ? "
                "AND status IN ('pending', 'snoozed')",
                (member.id, ADD),
            )
            if (old := json.loads(row["payload"]))
        )  # fmt: skip

    def _like_it(self, member: Member, payload: dict[str, Any]) -> Found | None:
        """An event on their calendars (as last read, and Themi's own) that is this booking."""
        tz = self.tz()
        when = _payload_when(payload)
        day = when.starts.astimezone(tz).date()
        lo = to_utc_iso(datetime.combine(day, time(), tz))
        hi = to_utc_iso(datetime.combine(day + timedelta(days=1), time(), tz))
        rows = self.db.query(
            "SELECT account_id, calendar_id, event_id, title, location, starts_at, ends_at, "
            "all_day FROM calendar_entries WHERE member_id = ? AND starts_at < ? AND ends_at > ? "
            "UNION ALL SELECT account_id, calendar_id, event_id, title, location, starts_at, "
            "ends_at, all_day FROM themi_events WHERE deleted_at IS NULL "
            "AND (member_id = ? OR calendar_id != 'primary') AND starts_at < ? AND ends_at > ?",
            (member.id, hi, lo, member.id, hi, lo),
        )
        title, location = str(payload["title"]), str(payload.get("location") or "")
        return next(
            (
                found
                for row in rows
                if same_booking(title, location, when, found := self.found_of(row, None), tz)
            ),
            None,
        )

    async def settle_waiting(self, member: Member) -> None:
        """A calendar listener (F37b): after their calendars are read, a card from an email
        for something that's on them now is taken back, so they aren't asked about it."""
        for row in self.db.query(
            "SELECT id, payload FROM pending_actions WHERE member_id = ? AND category = ? "
            "AND status IN ('pending', 'snoozed') ORDER BY id",
            (member.id, FROM_EMAIL),
        ):
            payload = json.loads(row["payload"])
            if payload.get("calendar") == "mine" and self._like_it(member, payload) is not None:
                await self.services.autonomy.withdraw(row["id"], ON_CALENDAR_TEXT)

    # ----- senders whose calendar offers they skip (F37c) ----------------------------------

    def sender_of(self, action: Action) -> tuple[str, str] | None:
        """(address, name) of the email a calendar card came from, or None."""
        source = str(action.payload.get("source", ""))
        if not source.startswith("email:"):
            return None
        row = self.db.one(
            "SELECT from_address, from_name FROM emails WHERE id = ?", (int(source[6:]),)
        )
        if row is None or not row["from_address"]:
            return None
        address = str(row["from_address"]).lower()
        return address, str(row["from_name"] or "") or address

    def skip_sender(self, member: Member, address: str, category: str) -> None:
        row = self.db.one("SELECT from_name FROM emails WHERE lower(from_address) = ?", (address,))
        self.db.execute(
            "INSERT OR IGNORE INTO email_sender_skips (member_id, address, name, category, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (member.id, address.lower(), str(row["from_name"] or "") if row else "", category,
             to_utc_iso(clock.now())),
        )  # fmt: skip
        log.info("Member %s skips a sender's %s", member.id, category)

    def skipped(self, member: Member, address: str, category: str = FROM_EMAIL) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM email_sender_skips WHERE member_id = ? AND address = ? "
                "AND category = ?",
                (member.id, address.lower(), category),
            )
        )

    def skips(self, member: Member) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT address, name, category FROM email_sender_skips WHERE member_id = ? "
            "ORDER BY lower(CASE WHEN name != '' THEN name ELSE address END)",
            (member.id,),
        )

    def unskip(self, member: Member, address: str, category: str = FROM_EMAIL) -> None:
        self.db.execute(
            "DELETE FROM email_sender_skips WHERE member_id = ? AND address = ? AND category = ?",
            (member.id, address.lower(), category),
        )

    async def _after_email_event(self, ctx: ExecutionContext, text: str) -> None:
        automatic = self.db.scalar(
            "SELECT automatic FROM pending_actions WHERE id = ?", (ctx.action_id,)
        )
        if automatic:  # made without asking: always said
            await self.services.outbox.send(
                ctx.member,
                f"Added to your calendar from an email: {text.split(': ', 1)[1]}",
                priority=Priority.NORMAL,
                kind="calendar",
            )
            return
        await self._maybe_offer(ctx.member, ctx.action_id)

    async def _maybe_offer(self, member: Member, current: int) -> None:
        """After several email events approved in a row (this one, being made now, and the
        ones before it), offer to make them automatic."""
        rulebook = self.services.rulebook
        if rulebook is None or self.db.one(
            "SELECT 1 FROM rules WHERE category = ? AND affects = ?", (FROM_EMAIL, member.id)
        ):
            return  # offered to them before (whatever came of it), or no rules here
        statuses = [
            r["status"]
            for r in self.db.query(
                "SELECT status FROM pending_actions WHERE category = ? AND member_id = ? "
                "AND id != ? AND automatic = 0 AND status IN ('done', 'declined') "
                "ORDER BY id DESC LIMIT ?",
                (FROM_EMAIL, member.id, current, OFFER_AFTER - 1),
            )
        ]
        if statuses != ["done"] * (OFFER_AFTER - 1):
            return
        try:
            await rulebook.propose(
                member,
                "Add events from my booking emails to my calendar without asking",
                "When a booking confirmation email describes an upcoming event, Themi puts it "
                f"on {member.name}'s calendar without asking first, and always sends a message "
                "saying it did.",
                "autonomy_grant",
                FROM_EMAIL,
            )  # as a reply: it comes straight after their yes
        except RuleError as exc:  # no offer
            log.info("No offer to make email events automatic: %s", exc)

    # ----- small things -------------------------------------------------------------------

    def hub(self) -> CalendarHub:
        return self.services.get(keys.calendar_hub)

    def service_name(self, account_id: int) -> str:
        """Where an event is, as its owner knows it ("Google Calendar")."""
        return self.hub().service_of(self.services.store.get_linked_account(account_id)).title

    def company(self, account_id: int | None = None) -> str:
        """Who keeps an event ("Google"); with no account, whoever does here."""
        if account_id is not None:
            account = self.services.store.get_linked_account(account_id)
            return self.hub().service_of(account).company
        return "Google" if self.services.maybe(keys.calendar) else "their calendar"

    def _seed(self) -> str:
        family = self.services.store.get_family()
        return family.created_at.isoformat() if family else "themi"

    def today(self) -> date:
        return clock.now().astimezone(self.tz()).date()

    def tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


def _same_title(a: str, b: str) -> bool:
    return name_key(a) == name_key(b) or title_matches(a, b) or title_matches(b, a)


# F37b (bug #187): words that say what kind of thing a booking is, not who or what it's
# with: "Meta visit with Samuel Carrijo" and "Samuel | Craig, Gina, and 2 more people" share
# "samuel", not "visit".
PLAIN_WORDS = frozenset(
    "about appointment appt booked booking call check class coffee confirmed confirmation "
    "consult delivery details dinner event follow from from lunch meet meeting more online "
    "order other people pickup reminder reservation return review service session that "
    "their them there this visit visitor video with your zoom".split()
)
STREET_WORDS: dict[str, str] = {"street": "st", "avenue": "ave", "road": "rd", "boulevard": "blvd",
                "drive": "dr", "lane": "ln", "court": "ct", "place": "pl", "suite": "ste",
                "highway": "hwy", "parkway": "pkwy"}  # fmt: skip


def _place_words(location: str) -> list[str]:
    """A place's first part (up to its first comma), its words evened out."""
    words: list[str] = re.findall(r"[a-z0-9]+", location.split(",")[0].lower())
    return [STREET_WORDS.get(w, w) for w in words]


def same_place(a: str, b: str) -> bool:
    """ "1 Hacker Way" and "1 Hacker Way, Building 16, Menlo park": one's first part starts
    the other's. A one-word place with no number ("Online", "Home") says too little."""
    first, second = sorted((_place_words(a), _place_words(b)), key=len)
    if not first or second[: len(first)] != first:
        return False
    return len(first) > 1 or any(w.isdigit() for w in first)


def _names(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", title.lower()) if len(w) >= 4 and w not in PLAIN_WORDS}


def same_booking(title: str, location: str, when: When, other: Found, tz: ZoneInfo) -> bool:
    """Is this event on their calendar the booking an email (or a card) describes (F37b)?
    The very same times, whatever the titles (bug #101: the email's rarely says it the way
    she did); the same title on the same day, whatever the times (an email's are often
    rounded); or the same start with the same place or a name in common. Times that only
    overlap stay two events (a dentist at 12 and a lunch at 12:30)."""
    if when == other.when:
        return True
    day, other_day = when.starts.astimezone(tz).date(), other.when.starts.astimezone(tz).date()
    if (
        day == other_day
        and not (untitled(title) or untitled(other.title))  # F38a: no title, nothing to match
        and _same_title(title, other.title)
    ):
        return True
    if when.starts != other.when.starts or when.all_day != other.when.all_day:
        return False
    return same_place(location, other.location) or bool(_names(title) & _names(other.title))


def _invitation(row: dict[str, Any]) -> str | None:
    """The address a Google Calendar invitation was sent to (its subject ends with it), or
    "" when it's an invitation that doesn't say; None when the email isn't one."""
    try:
        parts = json.loads(row.get("attachments") or "[]")
    except ValueError:
        parts = []
    if not any(str(p.get("mime_type", "")).lower() in ICS_TYPES for p in parts):
        return None
    named = INVITED.search(str(row.get("subject") or ""))
    return named.group(1) if named else ""


def _more_words(more: list[When], tz: ZoneInfo) -> str:
    """F114f: ", and the same on Tue 29 Dec and Wed 30 Dec"."""
    if not more:
        return ""
    days = [w.starts.astimezone(tz).date() for w in more]
    return f", and the same on {said_dates.days_words(days)}"


def _add_payload(
    title: str, location: str, when: When, calendar: str, source: str
) -> dict[str, Any]:
    return {
        "title": title,
        "location": location,
        "starts": when.starts.isoformat(),
        "ends": when.ends.isoformat(),
        "all_day": when.all_day,
        "calendar": calendar,
        "source": source,
    }


def _found_payload(found: Found) -> dict[str, Any]:
    return {
        "account_id": found.account_id,
        "calendar_id": found.calendar_id,
        "event_id": found.event_id,
        "title": found.title,
        "location": found.location,
        "was_starts": found.when.starts.isoformat(),
        "was_ends": found.when.ends.isoformat(),
        "was_all_day": found.when.all_day,
        "themi_id": found.themi_id,
    }


def _payload_when(payload: dict[str, Any]) -> When:
    return When(
        datetime.fromisoformat(str(payload["starts"])),
        datetime.fromisoformat(str(payload["ends"])),
        bool(payload.get("all_day")),
    )


def _payload_as_found(payload: dict[str, Any]) -> Found:
    """A waiting card's event, to judge against another (F37b)."""
    return Found(
        0, "", "", str(payload["title"]), str(payload.get("location") or ""),
        _payload_when(payload), None,
    )  # fmt: skip


async def _located(ctx: ToolContext, location: str, title: str = "") -> str:
    """A place they named that Themi has an address for ("my parent's house") is written
    as that address, so drive times and heads-ups find it (F29e); a shop's or an office's name
    is the nearest one, with its address (F101d). An airport is its arrivals, or its departures
    when `title` drops someone off (F111c). Otherwise as they said."""
    travel = ctx.services.maybe(keys.travel)
    if not location or travel is None:
        return location
    return await travel.written_out(ctx.member, location, title)


def _street_only(ctx: ToolContext, location: str) -> str:
    """F109b: what to ask when the place they named is saved with only a street, or is an
    airport that wasn't found (F111c)."""
    saved = Places(ctx.services.store.db).find(ctx.member, location) if location else None
    if saved is None and is_airport_name(location) and ctx.services.maybe(keys.travel) is not None:
        return f"I couldn't find {location} on the map. What's its address?"
    if saved is None or not saved.only_a_street:
        return ""
    return f"All I have for {saved.name} is a street ({saved.address}). What's its address?"


RENAME = re.compile(r"\b(?:rename|re-?title|title|call (?:it|that|this)|name (?:it|that|this))\b")


def _not_another_events_title(
    ctx: ToolContext, events: Events, title: str, copies: list[Found]
) -> None:
    """F71c (bug #311): "I'm talking about AMAE intake" named the event whose place they
    wanted, and the 9 Dec appointment was renamed to it. A new title that is another of their
    events' title goes through only when they asked for a rename."""
    if RENAME.search(ctx.request_text.lower()):
        return
    own = {each.event_id for each in copies}
    key = name_key(title)
    for row in events.db.query(
        "SELECT event_id, title FROM calendar_entries WHERE member_id = ? UNION ALL "
        "SELECT event_id, title FROM themi_events WHERE member_id = ? AND deleted_at IS NULL",
        (ctx.member.id, ctx.member.id),
    ):
        if row["event_id"] not in own and name_key(row["title"]) == key:
            raise ToolFailed(
                f"{row['title']} is another event's title, so the title stays: they didn't ask "
                "to rename it. If they meant that event's place, use location_from. Nothing "
                "changed."
            )


async def _location_from(ctx: ToolContext, args: dict[str, Any], said: str) -> str:
    """F71b: the location they gave, or the one of the event they named with
    `location_from`, as written there."""
    words = " ".join(str(args.get("location_from") or "").split())
    if not words:
        return said
    if said:
        raise ToolFailed(
            "Give location or location_from, not both: location_from when it's the place of "
            "another event. Nothing changed."
        )
    found = await _events(ctx).event_like(
        ctx.member, words, str(args.get("location_from_on") or "")
    )
    return " ".join(found.location.split())[:200]


def _keep_to_hours(ctx: ToolContext, said: str, location: str, when: When, tz: ZoneInfo) -> None:
    """F58e (bug #251): an event at a saved place with hours keeps to that day's ("I want to
    visit Erin at Stanford tomorrow" on a Sunday took the weekend's 12-8:30 for Monday).
    Arriving early is fine (an `arrive_by` before it opens); the event itself isn't."""
    if when.all_day:
        return
    places = Places(ctx.services.store.db)
    place = places.find(ctx.member, location) if location else None
    if place is None and said:
        place = places.find(ctx.member, said)
    if place is None or not place.hours:
        return
    starts, ends = when.starts.astimezone(tz), when.ends.astimezone(tz)
    day = starts.date()
    span = place.hours.get(day.weekday())
    if span is None:
        raise ToolFailed(
            f"{place.name} is closed on {day_label(day)}, so that time is outside its hours. "
            "Pick another day, or ask the person."
        )
    if starts.time() < span[0] or ends.date() != day or ends.time() > span[1]:
        raise ToolFailed(
            f"{place.name}'s hours on {day_label(day)} are {span_words(span)}, so that time is "
            "outside them. Use those hours, or ask the person."
        )


def _events(ctx: ToolContext) -> Events:
    events = ctx.services.maybe(keys.events)
    if events is None:
        raise ToolFailed("Calendars aren't set up.")
    return events


def _not_for_tasks(ctx: ToolContext) -> None:
    """Time made for open tasks of theirs is a block, so the tasks wait for it; a plain
    event left them on today's list (bug #131)."""
    board = ctx.services.maybe(keys.taskboard)
    said = name_key(ctx.request_text)
    if board is None or not MAKE_TIME.search(said):
        return
    named = [t for t in board.open_for(ctx.member) if words_in_common(said, t.title) >= 2]
    if named:
        listed = "; ".join(f"{t.id}: {t.title}" for t in named)
        raise ToolFailed(
            f"They asked for time for their tasks ({listed}). Use block_time_for_task with "
            f"task_ids {[t.id for t in named]}, so the tasks wait for that time."
        )


@staged_tool(
    "add_calendar_event",
    "Put an event on someone's calendar: their own ('mine') or the family calendar on the "
    "wall ('family'). date: YYYY-MM-DD from the local date in the context; start and end: "
    "HH:MM, 24-hour (end empty for an hour; both empty for all day; a meal with no time "
    "gets its usual one). location: as they said it, or '' (the place of another event is "
    "location_from, never guessed from the context). Asked for in their own words, "
    "it's made at once; otherwise they get a card. A correction to a card still waiting "
    "replaces it; to change an event already made, use change_calendar_event. From a "
    "picture (a flyer, a ticket): unread names what it needs that the picture doesn't show "
    "(the year, the start time), and details keeps a ticket's booking or confirmation "
    "number as written. A stop on the way to another event with no time said ('drop the "
    "kid at my in-laws before the appointment'): before has that event's words and start "
    "and end stay '', so Themi times it from the drives; never make a time up, and never ask "
    "which appointment or when it is: Themi finds it, or asks on a card. Gas or a "
    "kind of stop with no station named isn't an event: that's drive_time stop. An appointment "
    "and an errand before it, said together, are two calls: the appointment with its time and "
    "before '', then the errand with before = the appointment's title. A trip with "
    "no event yet that needs one on the way ('heading to Grandma's, need gas'): this, with "
    "the trip as the event (the start when they want to be there) and stop: 'gas'. An event "
    "that was deleted and they want back ('put it back'): this, with its title; Themi has its "
    "time and place.",
    {
        "title": {"type": "string"},
        "date": {"type": "string"},
        "start": {"type": "string"},
        "end": {"type": "string"},
        "location": {"type": "string"},
        "calendar": {"type": "string", "enum": ["mine", "family"]},
        "unread": {  # F34n
            "type": "string",
            "default": "",
            "description": "From a picture only: what it doesn't show, or ''. Never guessed.",
        },
        "details": {  # F34n
            "type": "string",
            "default": "",
            "description": "A booking or confirmation number, as written, or ''.",
        },
        "before": {  # F41d
            "type": "string",
            "default": "",
            "description": "On an errand only: the event it comes before, its words, or ''.",
        },
        "stop": {  # RS5
            "type": "string",
            "default": "",
            "description": "A stop on the way to this event ('gas'), or ''.",
        },
        "also_on": {  # F114f
            "type": "array",
            "items": {"type": "string"},
            "default": [],
            "description": "The same event on more days ('each weekday next week'): the other "
            "dates, YYYY-MM-DD, in this one call. [] for one day.",
        },
        "location_from": {  # F71b
            "type": "string",
            "default": "",
            "description": "For 'the same place as <another event>': words from that "
            "event's title, and location ''. Never a place guessed from the context. '' if not.",
        },
        "location_from_on": {  # F71b
            "type": "string",
            "default": "",
            "description": "That event's date, YYYY-MM-DD (past days too), or ''.",
        },
        "arrive_by": {  # F55a
            "type": "string",
            "default": "",
            "description": (
                "HH:MM, 24-hour: when they want to be there if earlier than the start "
                "(visiting hours 6:30, there at 6:20: start 18:30, arrive_by 18:20); never "
                "move the start for it. '' if they didn't say."
            ),
        },
    },
)
async def add_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    events = _events(ctx)
    title = _capital(" ".join(str(args["title"]).split())[:MAX_TITLE])  # F81e
    if not title:
        raise ToolFailed("An event needs a title.")
    unread = " ".join(str(args.get("unread") or "").split())
    if unread and from_picture(ctx):  # F34n: asked, not guessed; EV: only with a picture
        raise ToolFailed(UNREAD_TEXT.format(what=unread[:100]))
    if args["calendar"] == "mine":
        events.own_account(ctx.member)  # fails early, with what to do, if there's none
        _not_for_tasks(ctx)
    if PUT_BACK.search(ctx.request_text):  # F109c
        restored = await _put_back(ctx, events, title, args)
        if restored is not None:
            return restored
    start, end = str(args["start"]), str(args["end"])
    start_is_said(ctx.request_text, start, end)  # F80f
    meal = MEAL.search(name_key(title))
    if meal and not start.strip():
        start, end = MEALS[meal.group(1)], ""
    said_location = " ".join(str(args["location"]).split())[:200]
    if str(args.get("location_from") or "").strip():  # F71b: as written on that event
        said_location = location = await _location_from(ctx, args, said_location)
    else:
        location = await _located(ctx, said_location, title)
    before = " ".join(str(args.get("before") or "").split())
    if before and name_key(before) == name_key(title):  # F109a
        raise ToolFailed(_before_itself(title))
    if before and is_generic(f"{said_location} {title}"):  # RS5: "gas before the dentist"
        raise ToolFailed(
            f"A stop with no place named isn't an event. Use drive_time with event "
            f"'{before}' and stop 'gas' (or its kind): Themi finds it along the way. "
            "Nothing was added."
        )
    said_texts = [ctx.request_text, ctx.previous_text]
    if before and made_up_before(ctx, said_texts, str(args["start"])):
        start, end = "", ""  # F110a (reply 801): timed from the drives instead
    if before and not (start.strip() or end.strip()):  # F103d: "before my appointment"
        named = await before_which.which(ctx, args, before, title, events.tz())
        if named is None:
            raise ToolDeclined(
                "Asked them which event it comes before, on a card with buttons; nothing is "
                "added yet."
            )
        before = named
    made_up = (  # EV (Michael, 2026-12-17): a time nobody said, for an errand "before that"
        bool(start.strip())
        and bool(said_location)
        and any(JUST_BEFORE.search(t or "") for t in said_texts)
        and not time_said(said_texts, start)
    )
    if not before and (made_up or not (start.strip() or end.strip())) and not from_picture(ctx):
        tied = tied_event(
            [ctx.request_text, ctx.previous_text], title, _timed_that_day(ctx, events, args)
        )
        if tied:  # F80e (bug #324): "before that" made an all-day errand
            raise ToolFailed(
                f'They said it comes before {tied}: send before = "{tied}" and leave start and '
                "end '', so Themi times it from the drives (never all day, never a made-up "
                "time). Nothing was added."
            )
    stop = None
    given: tuple[When, tuple[str, ...]] | None = None
    if before and not start.strip() and not end.strip():  # F41d: timed from the drives
        stop = await _stop(ctx, before, location, said_location)
        when = When(stop.starts, stop.ends, False)
    else:
        if before:  # F81a: their times, read against the event it comes before
            given = await _given_before(
                ctx, before, location, said_location, args, events.tz(), title
            )
        when = (
            given[0]
            if given is not None
            else parse_when(args["date"], start, end, events.today(), events.tz())
        )
    tz = events.tz()
    first = when.starts.astimezone(tz).date()
    also = said_dates.more_days(first, args.get("also_on") or [])  # F114f
    if also and before:
        raise ToolFailed("also_on is for an event at its own time, not one timed from another.")
    if not from_picture(ctx):  # F114f: a picture's year is asked about (unread)
        for day in (first, *also):
            said_dates.check(day, events.today(), ctx.request_text, ctx.previous_text)
    if not before and not from_picture(ctx):
        _tied_overlap(ctx, events, args, title, when)
    calendar = str(args["calendar"])
    where = events.where_words(calendar)
    _keep_to_hours(ctx, said_location or location, location, when, tz)  # F58e
    same = events.made_that_day(ctx.member, calendar, title, when)
    if same is not None and await _gone_now(events, same):  # F109c
        await events.mark_gone(same)
        same = None
    if same is not None and same.when == when:
        raise ToolDeclined(
            f"Already on {where}: {describe(same.title, same.when, same.location, tz)}. "
            "Nothing new was added."
        )
    if same is not None:
        raise ToolFailed(
            f"{same.title} is already on {where} ({when_words(same.when, tz)}). To change "
            "its time, use change_calendar_event."
        )
    arrive_by = str(args.get("arrive_by") or "").strip()
    travel = ctx.services.maybe(keys.travel)
    if arrive_by and stop is None and not when.all_day and travel is not None:
        travel.keep_arrival(ctx.member, title, when.starts, arrive_by, when.ends)  # F55a, F67d
    on_the_way = " ".join(str(args.get("stop") or "").split())
    said_stop = ""
    if on_the_way and travel is not None and not when.all_day:  # RS5: kept with the trip
        said_stop = await travel.plan_stop_for_new(
            ctx.member, title, location, when.starts, when.ends, on_the_way
        )
    payload = _add_payload(title, location, when, calendar, "chat")
    more = [
        each
        for day in also
        if events.made_that_day(
            ctx.member, calendar, title,
            each := parse_when(day.isoformat(), start, end, events.today(), tz),
        ) is None
    ]  # fmt: skip
    if more:
        payload["more"] = [[w.starts.isoformat(), w.ends.isoformat()] for w in more]
    either = None if before else said_dates.other_week(first, events.today(), ctx.request_text)
    if either is not None:
        payload["either_week"] = True
    details = " ".join(str(args.get("details") or "").split())[:200]
    if details:
        payload["details"] = details
    if stop is not None and stop.card is not None:  # F109a: goes if that card does
        payload["after_card"] = stop.card
    went = await events.replace_waiting(ctx.member, payload)
    read = FROM_PICTURE if from_picture(ctx) else ""
    proposal = Proposal(
        FAMILY if calendar == "family" else OWN,
        f"{read}{describe(title, when, location, tz)}{_more_words(more, tz)}, for {where}",
        ADD,
        payload,
    )
    asked = (
        asked_for(title, ctx.request_text)
        or answers_event_question(ctx, title, when, tz)
        or _correcting(ctx, title)  # F81g
    )
    if stop is not None:
        proposal = replace(proposal, then=stop.lines, then_keys=stop.keys)
    elif given is not None:
        proposal = replace(proposal, then=given[1])
    elif said_stop:
        proposal = replace(proposal, then=(said_stop,))
    if ask := _street_only(ctx, location):
        went = (*went, ask)
    if either is not None:  # F114f: which week isn't clear, so it's a card that says so
        went = (*went, EITHER_WEEK_TEXT.format(day=f"{either:%a %d %b}"))
        asked = False
    if went:
        proposal = replace(proposal, then=(*proposal.then, *went))
    # Over by then, it's no use (bug #90's thread: Tuesday's card still waited on Thursday).
    return replace(proposal, requested=asked, expires=when.ends)


async def _gone_now(events: Events, found: Found) -> bool:
    """F109c: "already on your calendar" is only said of an event Google still has."""
    try:
        return await events.is_gone(found)
    except Exception as exc:
        log.info("Couldn't check whether an event is still there (%s)", type(exc).__name__)
        raise ToolFailed(
            f"Themi has {found.title} down for {when_words(found.when, events.tz())}, but "
            f"couldn't check with {events.company(found.account_id)} whether it's still there. "
            "Say that, never that it's "
            "on. Nothing was added."
        ) from exc


async def _put_back(
    ctx: ToolContext, events: Events, title: str, args: dict[str, Any]
) -> Proposal | None:
    """F109c: the deleted event as it was, made at once (they asked for it). None when there
    isn't one, or they gave it another time: then it's added as any event is."""
    try:
        was = await events.put_back(ctx.member, title)
    except Exception as exc:
        log.info("Couldn't look for a deleted event (%s)", type(exc).__name__)
        raise ToolFailed(
            f"Couldn't check with {events.company()} whether {title} is still there. "
            "Say that, never that "
            "it's on or back. Nothing was added."
        ) from exc
    if was is None:
        return None
    start, tz = str(args.get("start") or "").strip(), events.tz()
    if start and time_said([ctx.request_text], start):
        return None
    calendar = "family" if events.on_family(was) else "mine"
    payload = _add_payload(was.title, was.location, was.when, calendar, "chat")
    await events.replace_waiting(ctx.member, payload)
    where = events.where_words(calendar)
    return Proposal(
        FAMILY if calendar == "family" else OWN,
        f"{describe(was.title, was.when, was.location, tz)}, for {where}",
        ADD, payload, requested=True, expires=was.when.ends,
    )  # fmt: skip


async def _stop(ctx: ToolContext, before: str, address: str, said: str) -> Stop:
    """F41d (bug #199): the stop's time, worked back from the event it comes before."""
    from themi_google.travel import Stop as Planned
    from themi_google.travel import Unplaced

    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed(
            "The stop can't be timed from the drives (no travel times). "
            "Ask them what time, and don't make one up."
        )
    if not address:  # F110a (reply 801): the place is what's missing, not a time
        raise ToolFailed(
            "The stop has no place. Send it again with the place they said as location (their "
            "words, such as 'the in-laws'), and start and end '', so Themi times it from the "
            "drives. Ask them where only if they didn't say; never ask or make up a time."
        )
    stay = said_stay(ctx.request_text, ctx.previous_text)  # F80e: as long as they said
    planned = await (
        travel.stop_before(ctx.member, before, address, said, stay)
        if stay
        else travel.stop_before(ctx.member, before, address, said)
    )
    if isinstance(planned, Unplaced):  # F103d: its address is what's missing, not a time
        raise ToolAsks(
            f"{planned.title} has no place the map knows, so the stop can't be timed from it. "
            f"Ask them where {planned.title} is, not what time; don't make one up.",
            f"Where's {planned.title}? With its address I can time the stop.",
        )
    if not isinstance(planned, Planned):
        raise ToolFailed(f"{planned} Ask them what time, and don't make one up.")
    return planned


def made_up_before(ctx: ToolContext, said: list[str], start: str) -> bool:
    """F110a (reply 801): a start sent with `before` that's in nobody's words (the model's own
    2 pm, for an errand before a 3 pm appointment) is dropped, and the stop timed from the drives,
    so it ends when it's time to leave for the event."""
    return bool(start.strip()) and not from_picture(ctx) and not time_said(said, start)


BARE_HOUR = re.compile(r"\s*(\d{1,2})(?::(\d{2}))?\s*")


def before_hour(text: str, event_start: datetime) -> str:
    """F81a: a time with no am/pm, for an errand before an event, is the one nearest before
    the event's start ("1:35" before a 2 pm event is 13:35, never 1:35 am). Anything else is
    left as given."""
    m = BARE_HOUR.fullmatch(text)
    if not m or not 1 <= int(m.group(1)) <= 12:
        return text
    hour, minute = int(m.group(1)) % 12, int(m.group(2) or 0)
    if minute > 59:
        return text
    starts = event_start.hour * 60 + event_start.minute
    fits = [h for h in (hour, hour + 12) if h * 60 + minute <= starts]
    return f"{max(fits):02d}:{minute:02d}" if fits else text


def before_hours(start: str, end: str, event_start: datetime) -> tuple[str, str]:
    """F109a (reply 797): the two times read together (`before_hour`): an end is never put
    before its start, so 11:30 to 12:30 isn't 11:30 to half past midnight."""
    first, last = before_hour(start, event_start), before_hour(end, event_start)
    begins, m = BARE_HOUR.fullmatch(first), BARE_HOUR.fullmatch(end)
    if not begins or not m or not BARE_HOUR.fullmatch(last):
        return first, last

    def minutes(text: str) -> int:
        hour, _, minute = text.strip().partition(":")
        return int(hour) * 60 + int(minute or 0)

    if minutes(last) > minutes(first):
        return first, last
    for hour in (int(m.group(1)), int(m.group(1)) + 12):
        at = hour * 60 + int(m.group(2) or 0)
        if minutes(first) < at < 24 * 60:
            return first, f"{at // 60:02d}:{at % 60:02d}"
    return first, last


def _before_itself(title: str) -> str:
    """F109a (reply 794): AMAE was moved to before AMAE, for "before that, drop Allie off"."""
    return (
        f"{title} can't come before itself. If they said an errand comes before it, the errand "
        "is its own event: add_calendar_event with the errand as its title, its place as "
        f"location, before = \"{title}\", and start and end '', so Themi times it from the "
        f"drives. {title} keeps its time. Nothing was changed."
    )


async def _given_before(
    ctx: ToolContext,
    before: str,
    address: str,
    said: str,
    args: dict[str, Any],
    tz: ZoneInfo,
    title: str,
) -> tuple[When, tuple[str, ...]] | None:
    """F81a (F80h's baseline: "1:35-1:50 am" before a 2 pm pick-up): times sent with
    `before`, read against that event, and refused when they don't end in time to drive
    there. An event that isn't found is said (F109a), never dropped: the errand's own words
    came as `before` on the appointment, and the errand was lost. None with no travel times."""
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        return None
    found = travel.next_event(ctx.member, before, waiting=True)
    if found is None:
        raise ToolFailed(
            f'No upcoming event matches "{before}". before belongs on the errand, and names the '
            f"event it comes before. If {title} is the event: send it again with before '', then "
            f'the errand as its own add_calendar_event, with before = "{title}" and start and '
            "end ''. Nothing was changed."
        )
    entry = found[1]
    event_start = entry.starts_at.astimezone(tz)
    start, end = before_hours(
        str(args.get("start") or "").strip(), str(args.get("end") or "").strip(), event_start
    )
    day = str(args.get("date") or "").strip() or event_start.date().isoformat()
    when = parse_when(day, start, end, clock.now().astimezone(tz).date(), tz)
    if not when.all_day and event_start < when.starts:  # F109a: it comes first
        raise ToolFailed(
            f"{entry.title} is at {_clock(event_start)}, which is before "
            f"{_clock(when.starts.astimezone(tz))}: it comes first, so send this one with "
            "before ''. Nothing was changed."
        )
    try:
        plan: Stop | None = await _stop(ctx, before, address, said)
    except ToolFailed:  # no drives to go by: it ends by the event's start
        plan = None
    latest = plan.ends.astimezone(tz) if plan is not None else event_start
    if when.ends > latest:
        drive = int((event_start - latest).total_seconds() // 60)
        why = f"{_clock(event_start)}, {drive} min drive" if drive else _clock(event_start)
        timed = (
            f"Leave start and end '' to time it from the drives "
            f"({_clock(plan.starts.astimezone(tz))}-{_clock(latest)}), or send"
            if plan is not None
            else "Send"
        )
        raise ToolFailed(
            f"That would be {when_words(when, tz)}, which doesn't end before {entry.title} "
            f"({why}). {timed} times that end by {_clock(latest)}. Nothing was changed."
        )
    line = f"Leave there by {_clock(latest)} for {entry.title} at {_clock(event_start)}."
    return when, (line,)


def _tied_overlap(
    ctx: ToolContext, events: Any, args: dict[str, Any], title: str, when: When
) -> None:
    """F81a (F80h's baseline: ativan 2-3 pm beside Allie at 2, after "Before that"): a timed
    event their words tie to another that day can't overlap it."""
    if when.all_day:
        return
    timed = _timed_that_day_at(ctx, events, args)
    tied = tied_event([ctx.request_text, ctx.previous_text], title, [t for t, _, _ in timed])
    if tied is None:
        return
    tz = events.tz()
    for other, starts, ends in timed:
        if other == tied and when.starts < ends and when.ends > starts:
            raise ToolFailed(
                f"They said it comes before {tied} ({_clock(starts.astimezone(tz))}): "
                f'{when_words(when, tz)} overlaps it. Send before = "{tied}" and leave start '
                "and end '', so Themi times it from the drives. Nothing was added."
            )


def _timed_that_day(ctx: ToolContext, events: Any, args: dict[str, Any]) -> list[str]:
    return [title for title, _, _ in _timed_that_day_at(ctx, events, args)]


def _timed_that_day_at(
    ctx: ToolContext, events: Any, args: dict[str, Any]
) -> list[tuple[str, datetime, datetime]]:
    """The timed events on that day that this person can see, with their times: Themi's
    own (just made, maybe not synced yet) and their calendars'."""
    tz = events.tz()
    waiting = [(e.title, e.starts_at, e.ends_at) for e in events.waiting(ctx.member)]  # F109a
    try:
        day = date.fromisoformat(str(args.get("date") or "").strip())
    except ValueError:
        day = events.today()
    start = _at(day, time(0), tz)
    found = [
        (
            str(r["title"]),
            datetime.fromisoformat(r["starts_at"]),
            datetime.fromisoformat(r["ends_at"]),
        )
        for r in events.db.query(
            "SELECT title, starts_at, ends_at FROM themi_events WHERE deleted_at IS NULL "
            "AND all_day = 0 AND source NOT LIKE ? AND starts_at >= ? AND starts_at < ?",
            (f"{TASK_BLOCK}%", to_utc_iso(start), to_utc_iso(start + timedelta(days=1))),
        )
    ]
    reader = ctx.services.maybe(keys.calendars)
    if reader is not None:
        found += [
            (e.title, e.starts_at, e.ends_at)
            for owner in reader.visible_to(ctx.member)
            for e in reader.entries(owner, start, start + timedelta(days=1))
            if not e.all_day
        ]
    found += [w for w in waiting if w[1].astimezone(tz).date() == day]
    return found


CALENDAR_ARG = {"type": "string", "enum": ["", "mine", "family"]}


@staged_tool(
    "change_calendar_event",
    "Change one of their calendar events: its date or time, location, title or notes (the event's "
    "description). event: words from the title of the event to change, never one named as the "
    "time to fit around ('before tutoring'); a task (a run, a chore) is reschedule_task, even "
    "with a time of day. on: its current date (YYYY-MM-DD) if there could be more than one, else "
    "''. calendar: 'mine' or 'family' to pick one copy, '' for whichever has it (the same event "
    "on both changes on both). date, start, end as for add_calendar_event, all three '' to keep "
    "its time; location, title: the new one, or '' to keep it (a title only when they ask to "
    "rename it; a calendar's name is never a location; the place of another event, 'the same "
    "place as Tuesday's appointment', is location_from, never guessed from the context). notes: "
    "text for its description, or ''; notes_mode 'add' (after what's there) or 'replace'. Wanting "
    "to arrive early isn't a new time: that's drive_time arrive_by, and the event stays. An "
    "errand moved to just before another event ('right before we pick up Wren'): before has that "
    "event's words and date, start and end stay '', so Themi times it from the drives. An errand "
    "on the way to an event, asked for on the calendar, is add_calendar_event with before, never "
    "a note or a stop. Events Themi made change at once; others need their yes.",
    {
        "event": {"type": "string"},
        "on": {"type": "string"},
        "calendar": CALENDAR_ARG,
        "date": {"type": "string"},
        "start": {"type": "string"},
        "end": {"type": "string"},
        "location": {"type": "string"},
        "title": {"type": "string"},
        "notes": {"type": "string"},
        "notes_mode": {"type": "string", "enum": ["", "add", "replace"]},
        "location_from": {  # F71b
            "type": "string",
            "default": "",
            "description": "For 'the same place as <another event>': words from that "
            "event's title, and location ''. Never a place guessed from the context. '' if not.",
        },
        "location_from_on": {  # F71b
            "type": "string",
            "default": "",
            "description": "That event's date, YYYY-MM-DD (past days too), or ''.",
        },
        "before": {  # F80e
            "type": "string",
            "default": "",
            "description": "Another event this one now comes just before, its words, with "
            "date, start and end ''; or ''.",
        },
    },
)
async def change_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    events = _events(ctx)
    copies = events.find(ctx.member, args["event"], args["on"], str(args.get("calendar") or ""))
    copies = await events.still_there(copies)  # F109c
    found = copies[0]
    if named_as_anchor(found.title, ctx.request_text):
        raise ToolFailed(
            f"They named {found.title} as the time to fit around, not as the one to move. "
            "If they meant a task (a run, a chore), reschedule_task changes its time; "
            "otherwise ask which one."
        )
    tz = events.tz()
    title = _capital(" ".join(str(args.get("title") or "").split())[:MAX_TITLE])  # F81e
    said = " ".join(str(args.get("location") or "").split())[:200]
    if str(args.get("location_from") or "").strip():  # F71b: as written on that event
        location = await _location_from(ctx, args, said)
    else:
        location = await _located(ctx, said, title or found.title)
    before = " ".join(str(args.get("before") or "").split())
    if before and _is_itself(ctx, before, copies):  # F109a
        raise ToolFailed(_before_itself(found.title))
    stop = None
    given: tuple[When, tuple[str, ...]] | None = None
    said_texts = [ctx.request_text, ctx.previous_text]
    if before and made_up_before(ctx, said_texts, str(args.get("start") or "")):
        args = {**args, "start": "", "end": ""}  # F110a: timed from the drives instead
    if before and not any(str(args.get(k) or "").strip() for k in ("start", "end")):
        # F80e (bug #324): "right before we pick up Allie", timed from the drives
        stop = await _stop(ctx, before, location or found.location, said or found.location)
        when = When(stop.starts, stop.ends, False)
    else:
        start_is_said(ctx.request_text, str(args.get("start") or ""), str(args.get("end") or ""))
        if before:  # F81a: their times, read against the event it comes before
            given = await _given_before(
                ctx,
                before,
                location or found.location,
                said or found.location,
                args,
                tz,
                found.title,
            )
        when = given[0] if given is not None else _new_when(found.when, args, events.today(), tz)
        if when.starts != found.when.starts:  # F114f
            day = when.starts.astimezone(tz).date()
            if day != found.when.starts.astimezone(tz).date():
                said_dates.check(day, events.today(), ctx.request_text, ctx.previous_text)
    notes = str(args.get("notes") or "").strip()[:MAX_NOTES]
    if errand_as_note(ctx.request_text, notes):  # F81f
        raise ToolFailed(
            f'They asked for "{notes}" on their calendar, before {found.title}: that\'s its own '
            "event. Use add_calendar_event with the errand as its title, its place as "
            f'location, and before = "{found.title}", so Themi times it from the drives. '
            "Nothing was changed."
        )
    changes: list[str] = []
    if when != found.when:
        changes.append(f"to {when_words(when, tz)}")
    new_title = title if title and title != found.title else None
    if new_title:
        _not_another_events_title(ctx, events, new_title, copies)
    if new_title:
        changes.append(f'title to "{new_title}"')
    new_location = location if location and location != found.location else None
    if new_location:
        changes.append(f"location to {new_location}")
    if notes:
        changes.append(f'notes: "{notes}"')
    if not changes:  # reply 258: "moved" to the time it had, then "updated the description"
        raise ToolDeclined(
            f"{describe(found.title, found.when, found.location, tz)} is like that already. "
            "Nothing changed."
        )
    for each in copies:
        await events.withdraw_changes(each.event_id)
    earlier = when.starts < found.when.starts and when.ends == found.when.ends
    payload = {
        **_found_payload(found),
        "also": [_found_payload(each) for each in copies[1:]],
        "starts": when.starts.isoformat(),
        "ends": when.ends.isoformat(),
        "all_day": when.all_day,
        "new_title": new_title,
        "new_location": new_location,
        "notes": {"text": notes, "mode": args.get("notes_mode") or "add"} if notes else None,
        # The member's setting (idea #150): an earlier start is set-up time, and a later
        # change keeps the line true.
        "setup_note": ctx.services.store.preferences(ctx.member.id, CalendarPreferences).setup_note
        and when != found.when,
        "earlier": earlier,
    }
    both = " (on both calendars)" if len(copies) > 1 else ""
    if changes == [f"to {when_words(when, tz)}"]:
        summary = f"Moving {found.title} to {when_words(when, tz)}{both}"
    else:
        summary = f"{found.title}, {when_words(found.when, tz)}: {', '.join(changes)}{both}"
    hears = await event_guests.who_hears(events.hub(), copies, deleting=False)
    payload["guests_ok"] = bool(hears)
    at_once = all(each.themi_id is not None for each in copies) and not hears
    proposal = Proposal(OWN if at_once else CHANGE, summary, MOVE, payload)
    if stop is not None:  # F80e: the leave times, said by Themi itself
        proposal = replace(proposal, then=stop.lines, then_keys=stop.keys)
    elif given is not None:
        proposal = replace(proposal, then=given[1])
    if hears:
        proposal = replace(proposal, then=(*proposal.then, *hears))
    # No use once the time it moves to has come (bug #90: it came back at 1:33 for 12).
    return replace(
        proposal, requested=at_once, expires=when.starts if when != found.when else when.ends
    )


def _is_itself(ctx: ToolContext, before: str, copies: list[Found]) -> bool:
    """F109a: the event `before` names is the one being changed."""
    if name_key(before) == name_key(copies[0].title):
        return True
    travel = ctx.services.maybe(keys.travel)
    named = travel.next_event(ctx.member, before) if travel is not None else None
    return named is not None and named[1].event_id in {each.event_id for each in copies}


def _new_when(was: When, args: dict[str, Any], today: date, tz: ZoneInfo) -> When:
    """The new times: all three '' keeps them; a date alone keeps the times of day; a
    time alone keeps the day (F29a)."""
    day, start, end = (str(args.get(k) or "").strip() for k in ("date", "start", "end"))
    if not (day or start or end):
        return was
    local_start, local_end = was.starts.astimezone(tz), was.ends.astimezone(tz)
    if not day:
        day = local_start.date().isoformat()
    if not start and not end and not was.all_day:
        start, end = local_start.strftime("%H:%M"), local_end.strftime("%H:%M")
    return parse_when(day, start, end, today, tz)


def _fuller(a: Found, b: Found) -> tuple[Found, Found]:
    """(the detailed one, the placeholder): a place, then the longer title (F34d)."""
    rank = lambda f: (bool(f.location.strip()), len(f.title))  # noqa: E731
    return (a, b) if rank(a) >= rank(b) else (b, a)


@staged_tool(
    "merge_calendar_events",
    "Make two of their events one ('merge my placeholder with the real appointment', 'those "
    "two are the same thing'). first, second: words from each one's title; on: their date "
    "(YYYY-MM-DD) or ''. The merged event gets the fuller one's title, place and times and "
    "both sets of notes, and the other is deleted. keep_on: '' unless they said, 'mine' "
    "(their own calendar), 'family', 'both' (both kept, both given the details), or 'auto' "
    "when they leave it to Themi ('your call').",
    {
        "first": {"type": "string"},
        "second": {"type": "string"},
        "on": {"type": "string"},
        "keep_on": {"type": "string", "enum": ["", "mine", "family", "both", "auto"]},
    },
)
async def merge_calendar_events(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    events = _events(ctx)
    a = events.find(ctx.member, args["first"], args["on"])[0]
    b = events.find(ctx.member, args["second"], args["on"])[0]
    if a.event_id == b.event_id:
        raise ToolFailed(f'"{args["first"]}" and "{args["second"]}" are the same event.')
    detailed, placeholder = _fuller(a, b)
    keep_on = str(args.get("keep_on") or "")
    apart = events.on_family(a) != events.on_family(b)
    if apart and not keep_on:
        raise ToolFailed(
            f"They're on two calendars: {detailed.title} on {events.calendar_words(detailed)}, "
            f"{placeholder.title} on {events.calendar_words(placeholder)}. Ask which one to "
            "keep it on (keep_on 'mine' or 'family'), on both ('both'), or Themi's call "
            "('auto'), in one short question."
        )
    for each in (a, b):
        await events.withdraw_changes(each.event_id)
    payload, summary = events.merge_payload(a, b, keep_on)
    kept, other = (events.payload_found(payload[k]) for k in ("keep", "other"))
    hears = await event_guests.who_hears(events.hub(), [kept], deleting=False)
    hears += await event_guests.who_hears(events.hub(), [other], deleting=not payload["both"])
    payload["guests_ok"] = bool(hears)
    at_once = all(each.themi_id is not None for each in (a, b)) and not hears
    when = detailed.when
    return Proposal(
        OWN if at_once else CHANGE, summary, MERGE, payload, expires=when.ends,
        then=tuple(dict.fromkeys(hears)),
    )  # fmt: skip


@staged_tool(
    "delete_calendar_event",
    "Take one of their events off the calendar. event: words from its title; on: its date "
    "(YYYY-MM-DD) if there could be more than one, else ''. calendar: 'mine' or 'family' for "
    "one copy, '' for whichever has it (the same event on both goes from both). Events "
    "Themi made go at once; others need their yes.",
    {"event": {"type": "string"}, "on": {"type": "string"}, "calendar": CALENDAR_ARG},
)
async def delete_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    events = _events(ctx)
    copies = events.find(ctx.member, args["event"], args["on"], str(args.get("calendar") or ""))
    copies = await events.still_there(copies)  # F109c
    found = copies[0]
    if _just_made(ctx, copies) and _corrects(ctx.request_text):  # F81g: move, don't re-make
        raise ToolFailed(
            f'To change "{found.title}", use change_calendar_event (start, end, location). It '
            "stays one event. Nothing was changed."
        )
    for each in copies:
        await events.withdraw_changes(each.event_id)
    both = "both calendars" if len(copies) > 1 else "the calendar"
    hears = await event_guests.who_hears(events.hub(), copies, deleting=True)
    at_once = all(each.themi_id is not None for each in copies) and not hears
    proposal = Proposal(
        OWN if at_once else CHANGE,
        f"Deleting {found.title} ({when_words(found.when, events.tz())}) from {both}",
        DELETE,
        {
            **_found_payload(found),
            "also": [_found_payload(each) for each in copies[1:]],
            "guests_ok": bool(hears),
        },
        then=tuple(hears),
    )
    return replace(proposal, requested=at_once)


@tool(
    "unskip_email_sender",
    "Bring back the calendar offers from a sender whose offers they chose to skip ([Not "
    "ever], then [Yes, skip them], on an email's card): 'show me Lasagna Love's calendar "
    "offers again'. sender: their name or address, as they said it.",
    {"sender": {"type": "string"}},
)
async def unskip_email_sender(ctx: ToolContext, args: dict[str, Any]) -> Done:
    events = _events(ctx)
    said = name_key(str(args["sender"]))
    skips = events.skips(ctx.member)
    if not said or not skips:
        raise ToolFailed("They aren't skipping any sender's calendar offers.")
    found = [
        row for row in skips
        if said in name_key(row["name"]) or said in row["address"].lower()
        or (name_key(row["name"]) and name_key(row["name"]) in said)
    ]  # fmt: skip
    if not found:
        names = ", ".join(row["name"] or row["address"] for row in skips)
        raise ToolFailed(f"None of the skipped senders is called that. They skip: {names}.")
    for row in found:
        events.unskip(ctx.member, row["address"], row["category"])
    named = " and ".join(row["name"] or row["address"] for row in found)
    return Done(f"Calendar offers from {named} will come again.")


def _capital(title: str) -> str:
    """F81e: a title Themi makes starts with a capital ("pick up ativan from pharmacy" →
    "Pick up ativan from pharmacy"); the rest is as sent."""
    return title[:1].upper() + title[1:]


# F81g: how recent "made a moment ago" is, and the words that say they're correcting an
# event's time or place, not taking it away.
JUST_MADE = timedelta(hours=1)
CORRECTS = re.compile(
    r"\b(?:\d|before|after|earlier|later|instead|not all day|all day|minutes?|mins?|hours?|"
    r"move|moved|right before|just before|o'?clock|noon|morning|afternoon|evening|at the|"
    r"should take|takes?|actually|wrong)\b",
    re.I,
)
TAKES_AWAY = re.compile(
    r"\b(?:cancel(?:led)?|remove|delete|don'?t need|do not need|no longer|not going|scrap|"
    r"take (?:it|that|this) off|get rid)\b",
    re.I,
)


def _corrects(text: str) -> bool:
    """F81g: the message changes an event's time or place ("Not all day, it's right before
    Allie"), and doesn't take it away ("cancel it", "remove pick up ativan")."""
    return bool(CORRECTS.search(text or "")) and not TAKES_AWAY.search(text or "")


def _just_made(ctx: ToolContext, copies: list[Found]) -> bool:
    """F81g: Themi made every copy of this event for them in the last hour."""
    since = to_utc_iso(clock.now() - JUST_MADE)
    for each in copies:
        if each.themi_id is None:
            return False
        made = ctx.services.store.db.scalar(
            "SELECT created_at FROM themi_events WHERE id = ?", (each.themi_id,)
        )
        if made is None or str(made) < since:
            return False
    return True


def _correcting(ctx: ToolContext, title: str) -> bool:
    """F81g: an event with the same title words Themi made for them in the last hour, still
    there or taken off this turn: this add is the same ask, put right, and goes through as
    the first one did."""
    rows = ctx.services.store.db.query(
        "SELECT title, deleted_at FROM themi_events WHERE member_id = ? AND created_at >= ?",
        (ctx.member.id, to_utc_iso(clock.now() - JUST_MADE)),
    )
    deleted_now = [
        str(args.get("event") or "")
        for (name, outcome, _), args in zip(ctx.calls, ctx.arguments, strict=False)
        if name == "delete_calendar_event" and outcome == "ok"
    ]
    for row in rows:
        if not (title_matches(row["title"], title) and title_matches(title, row["title"])):
            continue
        if row["deleted_at"] is None or any(title_matches(w, row["title"]) for w in deleted_now):
            return True
    return False
