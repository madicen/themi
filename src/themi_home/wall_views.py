"""The wall's views (WL5a): what slides up when something on the home screen is tapped.

The Themi Wall Plan's "Tapping things". One view at a time, one level deep:

- Event: whose calendar, the time, how long until it starts or how long is left, where (only
  when its details are shown at all: WL3's Busy rule holds), when to leave (the travel
  lead-in's rough drive), Send to <person>'s phone, and (MV2) Move to another calendar.
- Day: a day of the week ahead as its own timeline, what's due, its weather.
- Weather: the rest of today, hour by hour.
- Person: someone's whole day: their events, every routine with its steps, their chores and
  to-dos for today.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock, region
from themi.accounts.at_home import at_home
from themi.accounts.together import sentence, together
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.wall_lists import on_the_wall
from themi_home.wall_view import (
    COOKING,
    REST_KEPT,
    Chip,
    TodayLine,
    WallEvent,
    WallItem,
    WallOffer,
    WallPerson,
    WallSection,
    WallView,
    current_routine,
    done_item,
    is_for_both,
    last_routine,
    lay_out_today,
    since,
    task_rank,
)

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi.standard.tasks import Task

DAYS_AHEAD = 13  # the Day view goes from today to two weeks out
NOTES_SHOWN = 280  # WL7: an event's notes, shortened for the Event view


def shorten(notes: str, most: int = NOTES_SHOWN) -> str:
    """An event's notes cut at a word, with an ellipsis when there was more."""
    if len(notes) <= most:
        return notes
    cut = notes[:most].rsplit(None, 1)[0] if " " in notes[:most] else notes[:most]
    return cut.rstrip(" ,.;:") + "\u2026"


@dataclass(frozen=True)
class EventView:
    whose: str  # "Erin's calendar", "the Madicen Family calendar"
    title: str
    when: str  # "Today, 6:30-8:30 pm", with an en dash
    status: str  # "Happening now · 48 minutes left", "Starts in 2 hours", "Finished"
    place: str
    video: bool
    leave_by: str  # "Leave around 6:05", or ""
    send_to: tuple[tuple[int, str], ...]  # who can have it on their phone
    ref: str
    sent: str = ""  # "Sent to Erin's phone."
    notes: str = ""  # WL7: the event's notes, shortened; "" for a Busy event
    tone: str = ""  # WL9a: its row's colour, for the card
    can_move: bool = False  # MV2: Move to another calendar is offered
    why_not: str = ""  # MV2: why it can't move, when that's worth saying
    moved: str = ""  # MV2: "Moved to the family calendar.", after a move or Undo
    undo: int = 0  # MV2: the move Undo puts back, while the card is open


@dataclass(frozen=True)
class Due:
    title: str
    whose: str


@dataclass(frozen=True)
class DayView:
    day: date
    heading: str  # "Tuesday, November 24"
    near: str  # "Tomorrow", "In 5 days"
    line: TodayLine
    due: tuple[Due, ...]
    weather: str  # "High 58°, low 47°", or ""
    icon: str  # a data URI, or ""
    before: str  # the day before, ISO, or "" at today
    after: str
    tone: str = ""  # WL9a: the family's colour, for the card


@dataclass(frozen=True)
class HourView:
    label: str  # "8 pm"
    temp: str
    chance: str  # "40%", or "" under 10%
    icon: str


@dataclass(frozen=True)
class WeatherView:
    heading: str
    high: str
    low: str
    alert: str
    hours: tuple[HourView, ...]


@dataclass(frozen=True)
class ScheduleRow:
    """WL9d: one of today's events on a person's page."""

    when: str  # "All day", "10-11 am", "6:30-8:30 pm", with an en dash
    title: str  # "Busy", or their words for it, when their details aren't shared
    past: bool = False
    now: bool = False
    ref: str = ""  # MV3: its Event view's address, which a tap opens


@dataclass(frozen=True)
class RoutinePart:
    """WL9d: a routine on a person's page: this part of the day's open, the rest folded."""

    id: int
    title: str  # "Morning routine"
    section: WallSection
    open: bool

    @property
    def left(self) -> int:
        return sum(1 for i in self.section.items if not i.done)

    @property
    def summary(self) -> str:
        """The folded line's words after the title: "4 steps, all done", "1 step"."""
        steps = len(self.section.items)
        said = f"{steps} step{'' if steps == 1 else 's'}"
        done = steps - self.left
        return (
            f"{said}, all done"
            if steps and not self.left
            else f"{said}, {done} done"
            if done
            else said
        )


@dataclass(frozen=True)
class PersonView:
    member_id: int
    name: str
    tone: str
    events: tuple[Chip, ...]  # with their times in the title
    sections: tuple[WallSection, ...]  # everything tappable on it (a tap finds its item here)
    # WL9d: the page
    day: str = ""  # "Wednesday, October 21"
    headline: str = ""  # "3 done tonight", or the part of the day
    listed: str = ""  # "4 chores and 3 to-dos on your list"
    schedule: tuple[ScheduleRow, ...] = ()
    breathe: str = ""  # "Nothing else this evening", when nothing else is on
    routines: tuple[RoutinePart, ...] = ()  # this part of the day's first
    chores: WallSection | None = None
    todos: WallSection | None = None
    opened: int = 0  # a folded routine unfolded
    rest: str = ""  # BO4: the phone's People page, as short as their column on the wall
    offer: WallOffer | None = None  # BO10: "Up for something?", at its top


@dataclass(frozen=True)
class TogetherView:
    """WL9d: the Together page: the family's open things and what's done today."""

    day: str
    tone: str
    headline: str  # "This evening"
    line: str  # "4 open · 3 done"
    either: WallSection
    family: WallSection
    done: tuple[WallItem, ...]  # with who did it; a tap unticks
    people: tuple[WallPerson, ...] = ()  # for "Who did it?"
    lead: str = ""  # "Things either of you could pick up."


class WallViews:
    def __init__(self, view: WallView) -> None:
        self.view = view
        self.services = view.services

    # ----- Event ------------------------------------------------------------------------

    async def event(
        self,
        day: date,
        member_id: int,
        calendar_id: str,
        event_id: str,
        by: Member | None = None,
    ) -> EventView | None:
        """`by`: who's signed in, on a phone (None on a frame): MV2's Move asks."""
        found = await self.wall_event(day, member_id, calendar_id, event_id)
        return self.event_view(found, by) if found is not None else None

    async def wall_event(
        self, day: date, member_id: int, calendar_id: str, event_id: str
    ) -> WallEvent | None:
        """F104a: read as the calendar screen reads it, so one further out than what's kept
        opens too."""
        return next(
            (
                e
                for e in (await self.view.range_events(day, day))[day]
                if e.member_id == member_id
                and e.calendar_id == calendar_id
                and e.event_id == event_id
            ),
            None,
        )

    def event_view(self, found: WallEvent, by: Member | None = None) -> EventView:
        from themi_home.wall_moves import WallMoves

        member_id = found.member_id
        people = self.view.people()
        names = {m.id: m.name for m in people}
        family = found.row == "family"
        send_to = (
            tuple((m.id, m.name) for m in people)
            if family
            else ((member_id, names.get(member_id, "")),)
        )
        can_move, why_not = WallMoves(self).offered(found, by)
        return EventView(
            whose=at_home(self.services.store, "the family calendar")
            if family
            else f"{names.get(member_id, '')}'s calendar",
            title=found.title,
            when=_when(found, self.view.now()),
            status=_status(found, self.view.now()),
            place=found.place,
            video=found.video and not found.private,
            leave_by=self._leave_by(found, member_id),
            send_to=send_to,
            ref=found.ref,
            notes=shorten(found.notes),
            tone=found.tone,
            can_move=can_move,
            why_not=why_not,
        )

    def _leave_by(self, event: WallEvent, member_id: int) -> str:
        travel = self.services.maybe(keys.travel)
        if travel is None or not event.place or event.start <= self.view.now():
            return ""
        entry = event.entry
        if entry is None:
            return ""
        minutes = travel.rough_lead(self.services.store.get_member(member_id), entry)  # PW1
        if not minutes:
            return ""
        return f"Leave around {_clock(event.start - timedelta(minutes=minutes))}"

    async def send_event(self, view: EventView, event_day: date, to: Member) -> str:
        """The event on their phone, through the outbox (WL5a's Send to my phone)."""
        from themi.channels.outbox import Priority

        lines = [f"From the wall: {view.title}", view.when]
        if view.place:
            lines.append(f"At {view.place}")
        if view.leave_by:
            lines.append(view.leave_by)
        outbox = self.services.outbox
        await outbox.send(to, "\n".join(lines), priority=Priority.REPLY, kind="wall")
        return f"Sent to {to.name}'s phone."

    # ----- Day --------------------------------------------------------------------------

    def day(self, day: date) -> DayView | None:
        now = self.view.now()
        today = now.date()
        if not (today <= day <= today + timedelta(days=DAYS_AHEAD)):
            return None
        rows = self.view.timeline_rows()
        live = day == today and not self.view.clock_hidden()  # NY5
        moment = now if live else datetime.combine(day, now.time().min, tzinfo=now.tzinfo)
        line = lay_out_today(moment, rows, self.view.events(day), [], live=live)
        weather, icon = self.day_weather(day)
        offset = (day - today).days
        return DayView(
            day=day,
            heading=f"{day:%A}, {day:%B} {day.day}",
            near="Today" if offset == 0 else "Tomorrow" if offset == 1 else f"In {offset} days",
            line=line,
            due=self.due_on_day(day),
            weather=weather,
            icon=icon,
            before=(day - timedelta(days=1)).isoformat() if day > today else "",
            after=(day + timedelta(days=1)).isoformat() if offset < DAYS_AHEAD else "",
            tone=self.view.together_tone(),
        )

    def _shared_by(self, task: Task) -> str:
        board = self.services.maybe(keys.taskboard)
        return sentence(board.together(task).any_of_you) if board is not None else ""

    def due_on_day(self, day: date) -> tuple[Due, ...]:
        names = {m.id: m.name for m in self.view.people()}
        tasks = self.view.open_tasks(self.view.people())
        due = sorted((t for t in tasks if t.due_on == day), key=lambda t: task_rank(t, day))
        return tuple(
            Due(t.title, self._shared_by(t) if is_for_both(t) else names.get(t.assignee or 0, ""))
            for t in due
        )

    def day_weather(self, day: date) -> tuple[str, str]:
        from themi.drawing.svg import icon
        from themi.standard.day_card import ICONS, degrees

        weather = self.services.maybe(keys.weather)
        forecast = weather.latest() if weather is not None else None
        found = forecast.day(day) if forecast is not None else None
        if weather is None or found is None:
            return "", ""
        units = weather.settings.units
        words = f"High {degrees(found.high, units)}, low {degrees(found.low, units)}"
        return words, icon(ICONS.get(found.code, "overcast")) if found.code else ""

    # ----- Weather ----------------------------------------------------------------------

    def weather(self) -> WeatherView | None:
        from themi.drawing.svg import icon
        from themi.standard.day_card import ICONS, degrees

        shown = self.view.weather()
        weather = self.services.maybe(keys.weather)
        forecast = weather.latest() if weather is not None else None
        if shown is None or weather is None or forecast is None:
            return None
        now = self.view.now()
        start = now.replace(minute=0, second=0, microsecond=0)
        if self.view.clock_hidden():  # NY5: not from the hour it is
            start = start.replace(hour=0)
        units = weather.settings.units
        hours = tuple(
            HourView(
                _clock(at),
                degrees(h.temp, units),
                f"{h.chance}%" if h.chance >= 10 else "",
                icon(ICONS.get(h.code, "overcast")),
            )
            for h in forecast.hours
            if (at := h.at.astimezone(now.tzinfo)).date() == now.date() and at >= start
        )
        return WeatherView(
            heading=f"{now:%A}, {now:%B} {now.day}",
            high=shown.high,
            low=shown.low,
            alert=shown.alert,
            hours=hours,
        )

    # ----- Person -----------------------------------------------------------------------

    def person(self, member_id: int, opened: int = 0) -> PersonView | None:
        people = self.view.people()
        index = next((i for i, m in enumerate(people) if m.id == member_id), None)
        if index is None:
            return None
        member = people[index]
        now = self.view.now()
        today = now.date()
        mine = sorted(
            (e for e in self.view.events(today) if e.row == f"m{member.id}"),
            key=lambda e: (not e.all_day, e.start),
        )
        events = tuple(
            Chip(f"{_clock(e.start)} {e.title}" if not e.all_day else e.title, e.tone) for e in mine
        )
        schedule = tuple(_schedule_row(e, now) for e in mine)
        ahead = any(not e.all_day and e.end > now for e in mine)
        routines = self._routine_parts(member, opened)
        chores, todos = self._tasks(member, self.view.day_of(member))  # F59c: their day
        count = self.view.done_today(member)
        return PersonView(
            member_id=member.id,
            name=member.name,
            tone=self.view.tone_of(member),
            events=events,
            sections=(*(r.section for r in routines), chores, todos),
            day=f"{now:%A}, {now:%B} {now.day}",
            headline=f"{count} done {self.view.today_word()}" if count else self.view.part_word(),
            listed=_listed(
                sum(1 for i in chores.items if not i.done and not i.undo),
                sum(1 for i in todos.items if not i.done and not i.undo),
            ),
            schedule=schedule,
            breathe="" if ahead else f"Nothing else {self.view.part_word().lower()}",
            routines=routines,
            chores=chores,
            todos=todos,
            opened=opened,
        )

    def short_person(self, member_id: int) -> PersonView | None:
        """BO4: their page as the phone's People tab opens it while they rest: what their
        column has. The whole day (`person`) is a tap away, unchanged."""
        full, burnout = self.person(member_id), self.services.maybe(keys.burnout)
        if full is None or burnout is None or member_id not in burnout.less_shown():
            return full
        member = next(m for m in self.view.people() if m.id == member_id)
        still = {f"task-{i}" for i in burnout.still_shown(member)}

        def kept(section: WallSection | None) -> WallSection | None:
            if section is None:
                return None
            return replace(section, items=tuple(i for i in section.items if i.key in still))

        routines = full.routines
        if member_id in burnout.short_routines():
            short = self.view.short_routine(member)
            routines = (RoutinePart(0, short.title, short, open=True),) if short else ()
        return replace(
            full,
            routines=routines,
            chores=kept(full.chores),
            todos=kept(full.todos),
            headline=self.view.part_word(),
            listed="",
            rest=REST_KEPT,
            offer=self.view.offer(member) if member_id in burnout.resting() else None,
        )

    def _routine_parts(self, member: Member, opened: int) -> tuple[RoutinePart, ...]:
        """Each routine for today: the one for this part of the day (or the last one, while
        a step is open: F55c) first and open, the rest folded unless `opened`."""
        routines = self.services.maybe(keys.routines)
        if routines is None:
            return ()
        day = routines.today(member)
        now = self.view.now()
        burnout = self.services.maybe(keys.burnout)  # BO6b: the whole of it, on the whole day
        whole = burnout is not None and member.id in burnout.less_shown()
        live = current_routine(routines, member, now)
        current = live or last_routine(routines, member, now)
        parts = [
            RoutinePart(
                routine.id,
                f"{routine.name} routine",
                section,
                open=routine.id == opened or (current is not None and routine.id == current.id),
            )
            for routine in routines.of(member)
            if (section := self._routine_section(routines, routine, day, whole)).items
        ]
        if (
            live is None
            and current is not None
            and all(i.done for p in parts if p.id == current.id for i in p.section.items)
        ):
            # F55c: the last one (its window over) only stays first while a step is open
            parts = [replace(p, open=p.id == opened) if p.id == current.id else p for p in parts]
        first = [p for p in parts if current is not None and p.id == current.id and p.open]
        return (*first, *(p for p in parts if p not in first))

    def _routine_section(
        self, routines: Any, routine: Any, day: date, whole: bool = False
    ) -> WallSection:
        return WallSection(
            routine.name,
            tuple(
                WallItem(
                    f"step-{item.id}-{day.isoformat()}",
                    item.title,
                    done=routines.ticked(item, day),
                    emoji=self.view.step_emoji(item.title),
                )
                for item in routines.today_items(routine, day, whole=whole)
            ),
            empty="Nothing set",
        )

    # ----- Together ---------------------------------------------------------------------

    def together(self, asking: str = "") -> TogetherView:
        view = self.view
        people = view.people()
        names = {m.id: m.name for m in people}
        now = view.now()
        today = view.household_day()  # F59c
        both = [t for t in view.open_tasks(people) if is_for_both(t)]
        either = view.family_ordered(  # F65j: the family's own order first
            (t for t in both if t.repeats and t.due_on is not None and t.due_on <= today), today
        )
        family = view.family_ordered((t for t in both if not t.repeats), today)
        done = tuple(
            done_item(t, f"{names[by]} did it" if by in names else "", emoji=view.emoji_of(t))
            for t, by, _ in view.done_tasks(people, view.since(None))
            if is_for_both(t)
        )

        def items(tasks: list[Any]) -> tuple[WallItem, ...]:
            return tuple(
                replace(i, asking=True) if i.key == asking else i
                for i in (view.task_item(t, today) for t in tasks)
            )

        open_count = len(either) + len(family)
        anyone = together(self.services.store)
        return TogetherView(
            lead=f"Things {anyone.any_of_you} could pick up.",
            day=f"{now:%A}, {now:%B} {now.day}",
            tone=view.together_tone(),
            headline=view.part_word(),
            line=f"{open_count} open · {len(done)} done",
            either=WallSection(anyone.heading, items(either), empty="Nothing due"),
            family=WallSection(
                at_home(self.services.store, "Family to-do"),
                (*items(family), *view.moved_items(None)),
                empty="Nothing on the list",
            ),
            done=done,
            people=tuple(WallPerson(m.id, m.name, view.tone_of(m)) for m in people),
        )

    def find_together(self, key: str) -> WallItem | None:
        view = self.together()
        return next(
            (i for i in (*view.either.items, *view.family.items, *view.done) if i.key == key), None
        )

    def _tasks(self, member: Member, today: date) -> tuple[WallSection, WallSection]:
        tasks = self.view.open_tasks([member])
        mine = [t for t in tasks if t.assignee == member.id and not is_for_both(t)]
        chores = self.view.ordered(  # F64i: their own order first
            (
                t
                for t in mine
                if t.repeats
                and t.due_on is not None
                and t.due_on <= today
                and not self.view.held(t, member)  # F59c: as their chart shows
            ),
            member,
            today,
        )
        todos = self.view.ordered(
            (t for t in mine if not t.repeats and (t.due_on is None or t.due_on <= today)),
            member,
            today,
        )
        done = [
            t
            for t, _, _ in self.view.done_tasks([member], self.view.since(member))
            if t.assignee == member.id and not is_for_both(t)
        ]
        shown = {t.id for t in chores} | {t.id for t in todos}
        finished = [t for t in done if t.id not in shown]
        return (
            WallSection(
                "Chores",
                tuple(self.view.task_item(t, today) for t in chores)
                + tuple(done_item(t, emoji=self.view.emoji_of(t)) for t in finished if t.repeats),
                empty="Nothing due",
            ),
            WallSection(
                "To-do",
                tuple(self.view.task_item(t, today) for t in todos)
                + self.view.moved_items(member)
                + tuple(
                    done_item(t, emoji=self.view.emoji_of(t)) for t in finished if not t.repeats
                ),
                empty="Nothing on the list",
            ),
        )

    def find(self, member_id: int, key: str) -> WallItem | None:
        """An item showing in someone's Person view, for a tap made there."""
        view = self.person(member_id)
        if view is None:
            return None
        return next((i for s in view.sections for i in s.items if i.key == key), None)


# ----- words -----------------------------------------------------------------------------


def _schedule_row(event: WallEvent, now: datetime) -> ScheduleRow:
    from themi.standard.day_card import span_words

    when = "All day" if event.all_day else span_words(event.start, event.end)
    live = not event.all_day and event.start <= now < event.end
    return ScheduleRow(when, event.title, past=event.end <= now, now=live, ref=event.ref)


def _listed(chores: int, todos: int) -> str:
    """ "4 chores and 3 to-dos on your list": never a score, just what's there."""
    parts = [
        f"{n} {word}{'' if n == 1 else 's'}"
        for n, word in ((chores, "chore"), (todos, "to-do"))
        if n
    ]
    return f"{' and '.join(parts)} on your list" if parts else "Nothing on your list"


def _clock(at: datetime) -> str:
    if at.hour == 12 and at.minute == 0:
        return "noon"
    return region.clock(at)


def _when(event: WallEvent, now: datetime) -> str:
    from themi.standard.day_card import span_words

    offset = (event.start.date() - now.date()).days
    day = (
        "Today"
        if offset == 0
        else "Tomorrow"
        if offset == 1
        else f"{event.start:%A}, {event.start:%B} {event.start.day}"
    )
    return f"{day}, all day" if event.all_day else f"{day}, {span_words(event.start, event.end)}"


def _status(event: WallEvent, now: datetime) -> str:
    if event.end <= now:
        return "Finished"
    if event.all_day:
        return ""
    if event.start <= now:
        return f"Happening now · {_span(event.end - now)} left"
    if event.start.date() != now.date():
        return ""
    return f"Starts in {_span(event.start - now)}"


def _span(gap: timedelta) -> str:
    minutes = max(1, round(gap.total_seconds() / 60))
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours, rest = divmod(minutes, 60)
    whole = f"{hours} hour{'s' if hours != 1 else ''}"
    return whole if rest < 10 else f"{whole} {rest} minutes"


# ----- WL5b: List, Dish and Note --------------------------------------------------------

LATELY = timedelta(days=7)


@dataclass(frozen=True)
class ListRow:
    id: int
    title: str
    sub: str = ""
    open: bool = False  # its menu is showing


@dataclass(frozen=True)
class ListView:
    which: str  # "todo/3", "todo/family", "groceries"
    title: str  # "Erin's to-do list"
    tone: str
    rows: tuple[ListRow, ...]
    lately: tuple[str, ...] = ()  # ticked off in the last week
    give_to: tuple[tuple[int, str], ...] = ()  # the others it can go to
    family: bool = False  # "Make it a family to-do" is offered
    groceries: bool = False
    said: str = ""  # what the last change did
    shared_with: tuple[str, ...] = ()  # WL9a: the household, for the Groceries foot
    named: bool = False  # F59e: a household list ("list/<id>"): tick, untick, add
    ticked: tuple[ListRow, ...] = ()  # F59e: its items ticked off in the last week


@dataclass(frozen=True)
class DishView:
    item_id: int
    name: str
    ingredients: tuple[str, ...]  # shopping items, from the recipe; () without one
    recipe: bool
    people: tuple[tuple[int, str], ...]
    said: str = ""
    tone: str = ""  # WL9a: the household's colour, for the card


@dataclass(frozen=True)
class NoteView:
    text: str
    why: str
    key: str
    chore: bool  # They're in / Later tonight / In the morning; else just Got it
    both: bool  # "Who brought them in?" with Both of us
    people: tuple[tuple[int, str], ...]
    asking: bool = False
    said: str = ""
    later: bool = False  # FR4: Got it and Later tonight


def list_view(views: WallViews, which: str, opened: int = 0, said: str = "") -> ListView | None:
    view = views.view
    people = view.people()
    today = view.now().date()
    if which == "groceries":
        groceries = views.services.maybe(keys.groceries)
        if groceries is None:
            return None
        rows = tuple(
            ListRow(g.id, g.name[:1].upper() + g.name[1:], open=g.id == opened)
            for g in groceries.needed()
        )
        return ListView(
            which,
            "Groceries",
            view.together_tone(),
            rows,
            groceries=True,
            said=said,
            shared_with=tuple(m.name for m in people),
        )
    if which.startswith("list/"):
        return _named_list(views, which, said)
    whose = which.removeprefix("todo/")
    tasks = view.open_tasks(people)
    if whose == "family":
        mine = [t for t in tasks if is_for_both(t) and not t.repeats]
        owner, title, tone = (
            None,
            at_home(view.services.store, "Family to-do"),
            view.together_tone(),
        )
    elif whose.isdigit() and (index := _index(people, int(whose))) is not None:
        owner = people[index]
        mine = [t for t in tasks if t.assignee == owner.id and not is_for_both(t) and not t.repeats]
        title, tone = f"{owner.name}'s to-do list", view.tone_of(owner)
    else:
        return None
    today = view.day_of(owner) if owner is not None else view.household_day()  # F59c
    rows = tuple(
        ListRow(
            t.id, t.title, since(t.due_on, today) or _due_words(t.due_on, today), t.id == opened
        )
        for t in sorted(mine, key=lambda t: task_rank(t, today))
    )
    lately = _lately(views, people, owner)
    others = tuple((m.id, m.name) for m in people if owner is None or m.id != owner.id)
    return ListView(which, title, tone, rows, lately, others, family=owner is not None, said=said)


def _named_list(views: WallViews, which: str, said: str) -> ListView | None:
    """F59e (idea #254): a household list from the wall's bottom strip, all of it: tap to
    tick off, the last week's ticks to put back, and an add box. Not a personal list, nor
    one with a purpose of its own, except Things to Buy (F80d, `on_the_wall`)."""

    lists = views.services.maybe(keys.lists)
    people = views.view.people()
    list_id = which.removeprefix("list/")
    if lists is None or not people or not list_id.isdigit():
        return None
    nl = lists.get(int(list_id), people[0])
    if nl is None or not on_the_wall(nl):
        return None
    since = to_utc_iso(clock.now() - LATELY)
    rows = views.services.store.db.query(
        "SELECT id, name FROM list_items WHERE list_id = ? AND done = 1 AND done_at >= ? "
        "ORDER BY done_at DESC",
        (nl.id, since),
    )
    return ListView(
        which,
        nl.name,
        views.view.together_tone(),
        tuple(ListRow(i.id, i.name) for i in nl.open_items),
        said=said,
        named=True,
        ticked=tuple(ListRow(int(r["id"]), str(r["name"])) for r in rows),
    )


def _index(people: list[Member], member_id: int) -> int | None:
    return next((i for i, m in enumerate(people) if m.id == member_id), None)


def _due_words(due: date | None, today: date) -> str:
    if due is None:
        return ""
    if due == today:
        return "today"
    if due == today + timedelta(days=1):
        return "tomorrow"
    return f"{due:%a %b} {due.day}"


def _lately(views: WallViews, people: list[Member], owner: Member | None) -> tuple[str, ...]:
    board = views.services.maybe(keys.taskboard)
    if board is None:
        return ()
    now = views.view.now()
    seen: dict[int, str] = {}
    for member in [owner] if owner is not None else people:
        for done in board.done_between(member, now - LATELY, now + timedelta(seconds=1)):
            task = done.task
            if task.repeats or task.off_displays:
                continue
            if (owner is None) == is_for_both(task) and (
                owner is None or task.assignee == owner.id
            ):
                seen.setdefault(task.id, task.title)
    return tuple(seen.values())


@dataclass(frozen=True)
class DishesView:
    """WL9b: the household's Things to cook, numbered; one dish unfolded at most."""

    title: str  # the list's own name
    tone: str
    dishes: tuple[tuple[int, str], ...]
    open: DishView | None = None
    list_id: int = 0  # F64g: where an added dish goes
    said: str = ""  # F64g: what an add, rename or remove did


def dishes_view(views: WallViews, opened: int = 0, said: str = "") -> DishesView | None:
    lists = views.services.maybe(keys.lists)
    people = views.view.people()
    if lists is None or not people:
        return None
    found = next(
        (
            nl
            for nl in lists.visible(people[0])
            if not nl.personal and nl.purpose is None and COOKING.search(nl.name)
        ),
        None,
    )
    if found is None:
        return None
    dishes = tuple((i.id, i.name) for i in found.open_items)
    dish = dish_view(views, opened, said) if opened in {i for i, _ in dishes} else None
    return DishesView(
        found.name, views.view.together_tone(), dishes, dish, found.id, "" if dish else said
    )


def dish_view(views: WallViews, item_id: int, said: str = "") -> DishView | None:
    """A Things to cook item: its recipe's ingredients as shopping items (as already read,
    or by rule: never a model call on the wall), or the item alone without a recipe."""
    lists = views.services.maybe(keys.lists)
    people = views.view.people()
    if lists is None or not people:
        return None
    item = next(
        (
            i
            for nl in lists.visible(people[0])
            if not nl.personal
            for i in nl.open_items
            if i.id == item_id
        ),
        None,
    )
    if item is None:
        return None
    recipe = recipe_named(views, item.name)
    shopping = views.services.maybe(keys.recipe_groceries)
    names: tuple[str, ...] = ()
    if recipe is not None and shopping is not None:
        names = tuple(dict.fromkeys(i.item for i in shopping.known(recipe) if i.item))
    return DishView(
        item_id,
        item.name,
        names,
        recipe is not None,
        tuple((m.id, m.name) for m in people),
        said,
        views.view.together_tone(),
    )


def recipe_named(views: WallViews, name: str) -> Any:
    recipes = views.services.maybe(keys.recipes)
    if recipes is None:
        return None
    matches = recipes.find(name, charts=False)
    best = matches[0] if matches else None
    if best is None or not (best.exact or best.name_hits == best.wanted):
        return None
    return best.recipe


def note_view(views: WallViews, asking: bool = False, said: str = "") -> NoteView | None:
    note = views.view.note()
    if note is None:
        return None
    return NoteView(
        note.text,
        note.why,
        note.key,
        chore=note.task_id is not None,
        both=note.both,
        people=tuple((m.id, m.name) for m in views.view.people()),
        asking=asking,
        said=said,
        later=note.later,
    )


# ----- F59f: the calendar screen ---------------------------------------------------------

MONTHS_BACK, MONTHS_AHEAD = 6, 12  # how far the calendar screen goes
MONTH_EVENTS = 3  # chips in a month's day, then "+N"


@dataclass(frozen=True)
class MonthDay:
    iso: str
    number: int
    chips: tuple[Chip, ...]
    more: int
    today: bool
    inside: bool  # in the month shown (the grid's first and last weeks run over)


@dataclass(frozen=True)
class CalendarView:
    """F59f (idea #258): the calendar on its own screen, a day or a month at a time."""

    mode: str  # "day" or "month"
    month: str  # "2026-11": the month shown, or the day's
    month_label: str  # "November 2026"
    day: DayView | None  # Day mode
    past: bool  # Day mode: before today (no weather)
    weeks: tuple[tuple[MonthDay, ...], ...]  # Month mode: Monday first
    before: str  # the day or month before, or "" past the limit
    after: str
    months: tuple[tuple[str, str], ...]  # the month picker: ("2026-11", "November 2026")
    calendars: tuple[Any, ...]  # F55f's chips, for what's shown
    tone: str = ""
    jump: str = ""  # Month mode's [Day]: today in this month, else its first day


def add_months(day: date, months: int) -> date:
    """The same day `months` later (or earlier), the month's last day when it's shorter."""
    year, zero_based = divmod(day.year * 12 + day.month - 1 + months, 12)
    first = date(year, zero_based + 1, 1)
    following = date(year + (zero_based == 11), (zero_based + 1) % 12 + 1, 1)
    return min(first + timedelta(days=day.day - 1), following - timedelta(days=1))


def calendar_range(today: date) -> tuple[date, date]:
    """The first and last day the calendar screen goes to."""
    first = add_months(today, -MONTHS_BACK).replace(day=1)
    last = add_months(today.replace(day=1), MONTHS_AHEAD + 1) - timedelta(days=1)
    return first, last


def _month_of(text: str) -> date | None:
    try:
        return date.fromisoformat(f"{text}-01")
    except ValueError:
        return None


async def calendar_view(views: WallViews, *, day: str = "", month: str = "") -> CalendarView | None:
    """Day mode for `day` (ISO, or "" for today), Month mode for `month` ("2026-11"). None
    for a day or month outside what the screen goes to, or nonsense."""
    view = views.view
    today = view.now().date()
    lo, hi = calendar_range(today)
    months = tuple(
        (f"{m:%Y-%m}", f"{m:%B %Y}")
        for n in range(MONTHS_BACK + MONTHS_AHEAD + 1)
        if (m := add_months(lo, n)) <= hi
    )
    from themi_home.wall_calendars import WallCalendars

    hidden = WallCalendars(views.services.store.db).hidden()

    def shown(events: list[WallEvent]) -> list[WallEvent]:
        return [e for e in events if not e.calendar_id or e.calendar_id not in hidden]

    if month:
        first = _month_of(month)
        if first is None or not lo <= first <= hi:
            return None
        start = first - timedelta(days=first.weekday())
        last = add_months(first, 1) - timedelta(days=1)
        end = last + timedelta(days=6 - last.weekday())
        found = await view.range_events(start, end)
        cells = []
        for offset in range((end - start).days + 1):
            d = start + timedelta(days=offset)
            events = sorted(shown(found[d]), key=lambda e: (not e.all_day, e.start))
            chips = tuple(Chip(e.title, e.tone) for e in events)
            cells.append(
                MonthDay(d.isoformat(), d.day, chips[:MONTH_EVENTS],
                         max(0, len(chips) - MONTH_EVENTS), d == today, d.month == first.month)
            )  # fmt: skip
        before, after = add_months(first, -1), add_months(first, 1)
        return CalendarView(
            mode="month",
            month=f"{first:%Y-%m}",
            month_label=f"{first:%B %Y}",
            day=None,
            past=False,
            weeks=tuple(tuple(cells[i : i + 7]) for i in range(0, len(cells), 7)),
            before=f"{before:%Y-%m}" if before >= lo else "",
            after=f"{after:%Y-%m}" if after <= hi else "",
            months=months,
            calendars=view.calendar_chips([found[d] for d in found]),
            tone=view.together_tone(),
            jump=(
                today if (today.year, today.month) == (first.year, first.month) else first
            ).isoformat(),
        )
    try:
        when = date.fromisoformat(day) if day else today
    except ValueError:
        return None
    if not lo <= when <= hi:
        return None
    found = await view.range_events(when, when)
    events = shown(found[when])
    live = when == today and not view.clock_hidden()  # NY5
    now = view.now()
    moment = now if live else datetime.combine(when, now.time().min, tzinfo=now.tzinfo)
    line = lay_out_today(moment, view.timeline_rows(), events, [], live=live)
    weather, icon = views.day_weather(when) if when >= today else ("", "")
    offset = (when - today).days
    near = (
        "Today" if offset == 0 else "Tomorrow" if offset == 1 else "Yesterday" if offset == -1
        else f"In {offset} days" if offset > 0 else f"{-offset} days ago"
    )  # fmt: skip
    before, after = when - timedelta(days=1), when + timedelta(days=1)
    return CalendarView(
        mode="day",
        month=f"{when:%Y-%m}",
        month_label=f"{when:%B %Y}",
        day=DayView(
            day=when,
            heading=f"{when:%A}, {when:%B} {when.day}",
            near=near,
            line=line,
            due=views.due_on_day(when),
            weather=weather,
            icon=icon,
            before=before.isoformat() if before >= lo else "",
            after=after.isoformat() if after <= hi else "",
            tone=view.together_tone(),
        ),
        past=when < today,
        weeks=(),
        before=before.isoformat() if before >= lo else "",
        after=after.isoformat() if after <= hi else "",
        months=months,
        calendars=view.calendar_chips([found[when]]),
        tone=view.together_tone(),
    )
