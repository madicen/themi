"""KL6 (Little Plan): daycare and sick days.

Her week is kept here: for each daycare weekday, when she's dropped off and picked up, and who
does each. The evening before a daycare day:

- drop-off and pick-up go on the calendar of whoever does each, through the trust tiers
  (category `daycare`: a card until they make it automatic), as "Drop off Allie" at the
  daycare's address, so the usual leave times (and KL5's time to get her ready) follow;
- the daycare bag list goes to whoever drops her off ("Allie's daycare bag: spare clothes,
  diapers, water bottle").

A parent swaps one in chat ("can you do pick-up tomorrow?"), before the evening's events go.

A sick day (said in chat): her drop-off and pick-up are taken off that day, and each parent
gets one message offering to move the rest of their day ("Allie's home sick today. Your day:
10 am Dentist, 2 pm Planning. Say which to move."). Moving goes through the calendar's own
tools and tiers. It's evidence for both parents' energy (`child.sick_day`, the "Count sick
days" switch on each person's tracking settings).

Fever and doses keep working as in the Baby stage (KB1, KB5): those tools act for a child in
the Little stage too.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock, region
from themi.accounts import Child, Member
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.little import STAGE, LittleSettings

CATEGORY = "daycare"
ADD = "calendar.add_event"  # the calendar module's executor (K3)
BAG_KIND = "child.daycare_bag"
SICK_KIND = "child.sick_day"
EVENING = time(18)  # tomorrow's events and the bag list go from 6 pm
LENGTH = timedelta(minutes=15)  # a drop-off or pick-up on the calendar
SICK_SIGNAL = -1.0  # child.sick_day: a day home with a sick child, for each parent
SICK_INPUT = (
    "child_sick_day",
    "Count sick days: a day home with a sick child makes the day lighter",
    "sick days",
    ("child.sick_day",),
)
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True)
class DaycareDay:
    weekday: int
    drop_at: time
    drop_by: int | None
    pick_at: time
    pick_by: int | None


def clock_words(at: time) -> str:
    return region.clock(at)


class Daycare:
    """KL6 (`keys.daycare`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db

    def zone(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self) -> date:
        return clock.now().astimezone(self.zone()).date()

    def settings(self) -> LittleSettings:
        return self.store.household(LittleSettings)

    def little_ones(self) -> list[Child]:
        return self.services.get(keys.children).in_stage_now(STAGE)

    def _guardian(self, member: Member, child_id: int) -> None:
        if not self.services.get(keys.children).can_act_for(member.id, child_id):
            raise PermissionError("only a parent sets daycare")

    # ----- her week ------------------------------------------------------------------

    def week(self, child_id: int) -> dict[int, DaycareDay]:
        rows = self.db.query(
            "SELECT * FROM little_daycare_week WHERE child_id = ? ORDER BY weekday", (child_id,)
        )
        return {
            r["weekday"]: DaycareDay(
                r["weekday"], time.fromisoformat(r["drop_at"]), r["drop_by"],
                time.fromisoformat(r["pick_at"]), r["pick_by"],
            )
            for r in rows
        }  # fmt: skip

    def set_day(
        self,
        actor: Member,
        child_id: int,
        weekday: int,
        drop_at: time | None,
        drop_by: int | None,
        pick_at: time | None,
        pick_by: int | None,
    ) -> None:
        """One weekday of her week; no times takes the day off her week."""
        self._guardian(actor, child_id)
        if drop_at is None or pick_at is None:
            self.db.execute(
                "DELETE FROM little_daycare_week WHERE child_id = ? AND weekday = ?",
                (child_id, weekday),
            )
            return
        if pick_at <= drop_at:
            raise ValueError("Pick-up comes after drop-off.")
        self.db.execute(
            "INSERT INTO little_daycare_week (child_id, weekday, drop_at, drop_by, pick_at, "
            "pick_by) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (child_id, weekday) DO UPDATE SET "
            "drop_at = excluded.drop_at, drop_by = excluded.drop_by, "
            "pick_at = excluded.pick_at, pick_by = excluded.pick_by",
            (child_id, weekday, drop_at.isoformat("minutes"), drop_by,
             pick_at.isoformat("minutes"), pick_by),
        )  # fmt: skip

    # ----- one day ---------------------------------------------------------------------

    def _day_row(self, child_id: int, day: date) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM little_daycare_days WHERE child_id = ? AND day = ?",
            (child_id, day.isoformat()),
        )

    def plan(self, child_id: int, day: date) -> tuple[DaycareDay, bool] | None:
        """That day's drop-off and pick-up, after any swap, and whether she's home sick.
        None when it isn't a daycare day."""
        planned = self.week(child_id).get(day.weekday())
        if planned is None:
            return None
        row = self._day_row(child_id, day)
        if row is None:
            return planned, False
        swapped = DaycareDay(
            planned.weekday,
            planned.drop_at,
            row["drop_by"] if row["drop_by"] is not None else planned.drop_by,
            planned.pick_at,
            row["pick_by"] if row["pick_by"] is not None else planned.pick_by,
        )
        return swapped, bool(row["sick"])

    def _ensure_row(self, child_id: int, day: date) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO little_daycare_days (child_id, day) VALUES (?, ?)",
            (child_id, day.isoformat()),
        )

    def swap(self, actor: Member, child: Child, day: date, which: str, to: Member) -> str:
        self._guardian(actor, child.id)
        if not self.services.get(keys.children).can_act_for(to.id, child.id):
            raise ToolFailed(f"{to.name} isn't one of {child.called}'s parents.")
        found = self.plan(child.id, day)
        if found is None:
            raise ToolFailed(f"{day:%A} isn't one of {child.called}'s daycare days.")
        row = self._day_row(child.id, day)
        if row is not None and row["staged_at"]:
            raise ToolFailed(
                f"{day:%A}'s drop-off and pick-up are on the calendar already: change the event "
                "itself (calendar_event_change), and say so."
            )
        self._ensure_row(child.id, day)
        columns = {
            "drop_off": ("drop_by",),
            "pick_up": ("pick_by",),
            "both": ("drop_by", "pick_by"),
        }
        for column in columns[which]:
            self.db.execute(
                f"UPDATE little_daycare_days SET {column} = ? WHERE child_id = ? AND day = ?",
                (to.id, child.id, day.isoformat()),
            )
        plan, _ = self.plan(child.id, day) or (found[0], False)
        return self.day_words(child, day, plan)

    def day_words(self, child: Child, day: date, plan: DaycareDay) -> str:
        def who(member_id: int | None) -> str:
            return self.store.get_member(member_id).name if member_id else "nobody yet"

        return (
            f"{child.called}, {day:%A}: drop-off {clock_words(plan.drop_at)} {who(plan.drop_by)}, "
            f"pick-up {clock_words(plan.pick_at)} {who(plan.pick_by)}."
        )

    # ----- the evening before ------------------------------------------------------------

    async def evening(self) -> None:
        """The job: from 6 pm, tomorrow's drop-off and pick-up for the calendar, and the bag
        list to whoever drops her off. Once a day for each child."""
        now = clock.now().astimezone(self.zone())
        if now.time() < EVENING:
            return
        tomorrow = now.date() + timedelta(days=1)
        for child in self.little_ones():
            found = self.plan(child.id, tomorrow)
            row = self._day_row(child.id, tomorrow)
            if found is None or found[1] or (row is not None and row["staged_at"]):
                continue
            plan, with_us = found[0], self.services.get(keys.children).with_us
            here = {  # HH19: the home she's at then takes her, or picks her up
                which: with_us(child.id, datetime.combine(tomorrow, at, self.zone()))
                for which, at in (("drop_off", plan.drop_at), ("pick_up", plan.pick_at))
            }
            if not any(here.values()):
                continue
            self._ensure_row(child.id, tomorrow)
            self.db.execute(
                "UPDATE little_daycare_days SET staged_at = ? WHERE child_id = ? AND day = ?",
                (to_utc_iso(clock.now()), child.id, tomorrow.isoformat()),
            )
            for which, at, by in (("drop_off", plan.drop_at, plan.drop_by),
                                  ("pick_up", plan.pick_at, plan.pick_by)):  # fmt: skip
                if by is not None and here[which]:
                    await self._stage(child, tomorrow, which, at, self.store.get_member(by))
            if plan.drop_by is not None and here["drop_off"]:
                await self._bag(child, self.store.get_member(plan.drop_by))

    def _title(self, child: Child, which: str) -> str:
        return f"Drop off {child.called}" if which == "drop_off" else f"Pick up {child.called}"

    async def _stage(self, child: Child, day: date, which: str, at: time, by: Member) -> None:
        if ADD not in self.services.autonomy.executors:
            return  # no calendar module: the bag list still goes
        starts = datetime.combine(day, at, self.zone())
        title = self._title(child, which)
        place = self.settings().daycare_place
        payload = {
            "title": title,
            "location": place,
            "starts": starts.isoformat(),
            "ends": (starts + LENGTH).isoformat(),
            "all_day": False,
            "calendar": "mine",
            "source": f"daycare:{child.id}:{day.isoformat()}:{which}",
        }
        summary = f"{title}, {day:%A} at {clock_words(at)}, on your calendar"
        await self.services.autonomy.stage(CATEGORY, by, summary, payload, ADD, expires=starts)

    async def _bag(self, child: Child, to: Member) -> None:
        bag = self.settings().daycare_bag
        if not bag:
            return
        items = ", ".join(bag)
        await self.services.outbox.send(
            to,
            f"{child.called}'s daycare bag for tomorrow: {items}.",
            priority=Priority.NORMAL,  # LOW waits for tomorrow's good moment: too late
            kind=BAG_KIND,
            dedupe_key=f"daycare-bag:{child.id}:{self.today().isoformat()}",
        )

    # ----- sick days ---------------------------------------------------------------------

    async def sick(self, actor: Member, child: Child, day: date) -> str:
        """She's home sick that day: drop-off and pick-up off, the day's events offered for
        moving to each parent, and a lighter day in each parent's energy."""
        self._guardian(actor, child.id)
        self._ensure_row(child.id, day)
        row = self._day_row(child.id, day)
        if row is not None and row["sick"]:
            return f"{child.called} is already down as home sick {self._day_name(day)}."
        self.db.execute(
            "UPDATE little_daycare_days SET sick = 1 WHERE child_id = ? AND day = ?",
            (child.id, day.isoformat()),
        )
        dropped = await self._take_off(child, day)
        for parent in self.services.get(keys.children).guardians(child.id):
            self.services.energy.record(
                parent, "child.sick_day", SICK_SIGNAL, f"{child.called} home sick {day}"
            )
            await self._offer_moves(child, day, parent)
        said = f"{child.called} is down as home sick {self._day_name(day)}."
        if dropped:
            said += child.spoken(" Her drop-off and pick-up are coming off the calendar.")
        return said

    def _day_name(self, day: date) -> str:
        today = self.today()
        if day == today:
            return "today"
        return "tomorrow" if day == today + timedelta(days=1) else f"on {day:%A}"

    async def _take_off(self, child: Child, day: date) -> bool:
        """Her drop-off and pick-up for that day off the calendar (a card still waiting is
        withdrawn; one made is deleted through the calendar's own tier)."""
        autonomy = self.services.autonomy
        prefix = f"daycare:{child.id}:{day.isoformat()}:"
        any_found = False
        for row in self.db.query(
            "SELECT id, payload FROM pending_actions WHERE category = ? AND status IN "
            "('pending', 'snoozed')",
            (CATEGORY,),
        ):
            if f'"{prefix}' in row["payload"]:
                await autonomy.withdraw(row["id"], f"{child.called} is home sick")
                any_found = True
        made = self.db.query(
            "SELECT * FROM themi_events WHERE source LIKE ? AND deleted_at IS NULL",
            (f"{prefix}%",),
        )
        for event in made:
            any_found = True
            payload = {
                "account_id": event["account_id"],
                "calendar_id": event["calendar_id"],
                "event_id": event["event_id"],
                "title": event["title"],
                "location": event["location"],
                "was_starts": event["starts_at"],
                "was_ends": event["ends_at"],
                "was_all_day": bool(event["all_day"]),
                "themi_id": event["id"],
            }
            member = self.store.get_member(event["member_id"])
            summary = f"Take {event['title']} off the calendar: {child.spoken("she's")} home sick"
            delete = "calendar.delete_event"
            await autonomy.stage("calendar_event", member, summary, payload, delete)
        return any_found

    async def _offer_moves(self, child: Child, day: date, parent: Member) -> None:
        reader = self.services.maybe(keys.calendars)
        start = datetime.combine(day, time(0), self.zone())
        entries = reader.entries(parent, start, start + timedelta(days=1)) if reader else []
        entries = [
            e for e in entries
            if not e.all_day and not str(e.source or "").startswith("daycare:")
            and child.called.casefold() not in e.title.casefold()
        ]  # fmt: skip
        when = self._day_name(day)
        if not entries:
            text = f"{child.called}'s home sick {when}. Nothing on your calendar to move."
        else:
            listed = ", ".join(
                f"{clock_words(e.starts_at.astimezone(self.zone()).time())} {e.title}"
                for e in entries
            )
            text = f"{child.called}'s home sick {when}. Your day: {listed}. Say which to move."
        await self.services.outbox.send(
            parent,
            text,
            priority=Priority.NORMAL,
            kind=SICK_KIND,
            dedupe_key=f"sick-day:{child.id}:{day.isoformat()}:{parent.id}",
        )


# ----- the tools ---------------------------------------------------------------------------


def _daycare(ctx: ToolContext) -> Daycare:
    found = ctx.services.maybe(keys.daycare)
    if found is None:
        raise ToolFailed("The Little module isn't on.")
    return found


def which_child(ctx: ToolContext, daycare: Daycare, name: str) -> Child:
    mine = [
        c for c in daycare.little_ones()
        if daycare.services.get(keys.children).can_act_for(ctx.member.id, c.id)
    ]  # fmt: skip
    if not mine:
        raise ToolFailed("No child of theirs is in the Little stage.")
    said = " ".join(name.split()).casefold()
    if said and said not in ("she", "her", "he", "him", "they", "them"):
        for child in mine:
            if said in (child.name.casefold(), child.called.casefold()):
                return child
        raise ToolFailed(f"None of their children in the Little stage is called {name}.")
    if len(mine) == 1:
        return mine[0]
    names = " or ".join(c.called for c in mine)
    raise ToolAsks(f"Ask which child ({names}).", f"Which one: {names}?")


def _day(daycare: Daycare, said: str) -> date:
    today = daycare.today()
    said = said.strip().casefold()
    if said in ("", "today"):
        return today
    if said == "tomorrow":
        return today + timedelta(days=1)
    try:
        day = date.fromisoformat(said)
    except ValueError as exc:
        raise ToolFailed("day: 'today', 'tomorrow' or YYYY-MM-DD.") from exc
    if day < today:
        raise ToolFailed("That day has passed.")
    return day


@tool(
    "daycare_swap",
    "Swap who does a child's daycare drop-off or pick-up on one day ('can you do pick-up "
    "tomorrow?' from Dana to Eli means Eli does it). child: the name or ''. day: 'today', "
    "'tomorrow' or YYYY-MM-DD. which: drop_off, pick_up or both. to: the parent doing it now.",
    {
        "child": {"type": "string"},
        "day": {"type": "string"},
        "which": {"type": "string", "enum": ["drop_off", "pick_up", "both"]},
        "to": {"type": "string"},
    },
)
async def daycare_swap(ctx: ToolContext, args: dict[str, Any]) -> str:
    daycare = _daycare(ctx)
    child = which_child(ctx, daycare, str(args.get("child", "")))
    to = ctx.services.store.member_by_name(str(args.get("to", "")))
    if to is None:
        raise ToolFailed(f"There's nobody called {args.get('to')!r} in the family.")
    return daycare.swap(ctx.member, child, _day(daycare, str(args.get("day", ""))),
                        str(args["which"]), to)  # fmt: skip


@tool(
    "child_sick_day",
    "A child is home sick (from daycare) on a day: the drop-off and pick-up come off the "
    "calendar, and each parent is offered to move the rest of their day. child: the name or ''. "
    "day: 'today', 'tomorrow' or YYYY-MM-DD. Never medical advice; a fever or a dose is log_child.",
    {"child": {"type": "string"}, "day": {"type": "string"}},
)
async def child_sick_day(ctx: ToolContext, args: dict[str, Any]) -> str:
    daycare = _daycare(ctx)
    child = which_child(ctx, daycare, str(args.get("child", "")))
    return await daycare.sick(ctx.member, child, _day(daycare, str(args.get("day", ""))))
