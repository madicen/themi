"""Step timers while cooking (RC3c).

A step with a time ("cook for 10 minutes", "about 2 to 3 minutes") gets [Timer 10 min]; a
range offers its low end and says the range ("Timer 2 min (2-3)"). "Overnight" and times of
8 hours or more offer a reminder instead. Up to three per step, the rest under "More timers" on
the cook screen. F101h: when to start checking goes with the time before it ("Timer 33 min
(33-37, check at 30)"), not on a timer of its own.

Each timer is a row and a scheduler job on `themi.clock`, so a restart doesn't lose it, and
several can run at once. When one ends: "Time's up: 10 min for step 3 of Pad Thai." as an
urgent message, even in quiet hours, because they asked for it. "How long left?", "cancel
the timer" and "add 2 minutes" work typed; ending the session with timers running asks
whether to keep them.

WA6: a timer from chat ("start a 6 minute timer", `start_timer`) is the same kind of row with
no cook session and no step, its label "6 min timer" unless they named it. It ends with
"Time's up: 6 min timer.", answers "how long left", "add 2 minutes" and "cancel the timer"
like any other, and shows on the wall with a clock.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core.prompts import as_data
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.core.wording import name_key
from themi.localtime import next_waking_start, to_utc_iso
from themi.modules import Module, ModuleContext, Said, icons
from themi_home import home_groups, keys
from themi_home.groups import COOKING

if TYPE_CHECKING:
    from themi.scheduler import Scheduler
    from themi_home.cooking import Cooking, Part, Session
    from themi_home.recipes import Recipe

log = logging.getLogger(__name__)

JOB = "cooking.timer"
KIND = "cooking_timer"
LONG = 8 * 60  # minutes: past this, a reminder instead of a timer
PER_STEP = 3
LABEL = 40  # characters of a timer's own label (CK3)
PRESETS = (1, 3, 5, 10, 15, 30)  # CK3: [+ Timer]'s minutes
DASHES = "-\u2013\u2014"  # hyphen, en and em dash
UNIT = r"(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)"
DURATION = re.compile(
    rf"\b(?P<low>\d+(?:\.\d+)?)(?:\s*(?:[{DASHES}]|to)\s*(?P<high>\d+(?:\.\d+)?))?\s*{UNIT}\b",
    re.IGNORECASE,
)
# F101h (bug #348): "(start checking at 30 minutes)", "check after 5", "check it at the 30 minute
# mark": not "check every 5 minutes", nor a temperature ("check that it's at 165 degrees")
CHECK = re.compile(
    rf"\b(?:start(?:ing)?\s+)?check(?:ing)?\b[^.;\d]{{0,30}}?\b(?:at|after|from|around)\s+"
    rf"(?:about\s+|around\s+|the\s+)?(?P<low>\d+(?:\.\d+)?)(?:\s*(?:[{DASHES}]|to)\s*\d+)?"
    rf"(?![\d.]*\d)(?!\s*(?:°|degrees?\b|[fc]\b))(?:[\s-]*{UNIT}\b)?",
    re.IGNORECASE,
)
RIGHT_AFTER = re.compile(r"^[^.]{0,60}$|^\.[\s(]*$")  # in its sentence, or opening the next
CHECKED = re.compile(r"(?: \(|, )check at [\d.]+(?: \w+)?(?=\))\)?")
OVERNIGHT = re.compile(r"\bovernight\b", re.IGNORECASE)
# F101f (bug #352): the everyday ways of asking, and what it's about when they say ("on the
# cake"): a name no timer has goes on to the model ("how long left on the wash").
LEFT = re.compile(
    r"^(?:(?:and|so|ok|okay|hey themi|themi),? )?(?:"
    r"(?:how (?:long|much (?:longer|time|more time))|time)"
    r"(?: (?:is|is there|do we have|have i got))?"
    r"(?: (?:left|to go|now|remaining|still))*"
    r"(?: (?:on|for|in|until|till|before) (?P<on>.+?)"
    r"(?: (?:is|are|goes|go) (?:off|done|up|ready))?)?"
    r"|when (?:does|do|will|is|are) (?P<when>.+?) (?:go off|going off|be done|be up|be ready|end|"
    r"finish|done|up|ready|over)"
    r")(?: left)?$"
)
ASKS_LEFT = re.compile(r"left|longer|to go|now|remaining|more time|timer|when")
NO_TIMERS = "No timers are running."
CANCEL = re.compile(r"^(?:cancel|stop) (?:the |my |all )?(?:timers?)$")
ADD = re.compile(
    r"^(?:add|another|plus) (\d+) (?:more )?(?:minutes?|mins?)(?: to (?:the )?timer)?$"
)


@dataclass(frozen=True)
class Found:
    minutes: float  # what the timer is set for
    said: str  # how the button says it: "10 min", "2 min (2-3)"
    reminder: bool = False


def _minutes(value: float, unit: str) -> float:
    unit = unit.lower()
    if unit.startswith("s"):
        return value / 60
    if unit.startswith("h"):
        return value * 60
    return value


def minutes_text(minutes: float) -> str:
    if minutes < 1:
        return f"{round(minutes * 60)} sec"
    if minutes >= 60 and minutes % 60 == 0:
        hours = int(minutes // 60)
        return f"{hours} hr" if hours == 1 else f"{hours} hrs"
    if minutes >= 60:
        return f"{int(minutes // 60)} hr {int(minutes % 60)} min"
    return f"{minutes:g} min"


def _found(low_said: str, high_said: str | None, unit: str) -> Found:
    low = _minutes(float(low_said), unit)
    high = _minutes(float(high_said), unit) if high_said else None
    if (high or low) >= LONG:
        return Found(high or low, minutes_text(high or low), reminder=True)
    said = minutes_text(low)
    if high is not None:
        said += f" ({low_said}-{high_said})"
    return Found(low, said)


def _checked(found: Found, at: float, unit: str | None, was_unit: str) -> Found:
    """The cooking time with when to start checking it, when that's sooner than it ends."""
    if _minutes(at, unit or was_unit) >= found.minutes:
        return found
    check = f"check at {at:g}"
    if unit and _minutes(1, unit) != _minutes(1, was_unit):  # "1 hour, check after 50 minutes"
        check += f" {minutes_text(_minutes(at, unit)).split()[-1]}"
    said = found.said
    said = f"{said[:-1]}, {check})" if said.endswith(")") else f"{said} ({check})"
    return replace(found, said=said)


def unchecked(said: str) -> str:
    """A button's words without when to check: how it was said before F101h."""
    return CHECKED.sub(lambda m: "" if m[0].startswith(" (") else ")", said)


def durations(text: str) -> list[Found]:
    """Every time a step names, as timers or (for overnight and long ones) reminders."""
    found: list[Found] = []
    if OVERNIGHT.search(text):
        found.append(Found(0, "overnight", reminder=True))
    checks = list(CHECK.finditer(text))
    ended, was_unit = 0, ""  # the cooking time before this one
    timed = False
    for match in sorted([*DURATION.finditer(text), *checks], key=lambda m: m.start()):
        if match.re is CHECK:
            if timed and RIGHT_AFTER.match(text[ended : match.start()]):
                found[-1] = _checked(found[-1], float(match["low"]), match["unit"], was_unit)
            elif not match["unit"]:
                continue
            else:  # a time of its own after all
                found.append(_found(match["low"], None, match["unit"]))
            timed = False
            continue
        if any(c.start() < match.start() < c.end() for c in checks):
            continue  # read with its check
        item = _found(match["low"], match["high"], match["unit"])
        found.append(item)
        ended, was_unit, timed = match.end(), match["unit"], not item.reminder
    seen: set[str] = set()
    unique = []
    for item in found:
        if item.said not in seen:
            seen.add(item.said)
            unique.append(item)
    return unique


def step_durations(db: Any, recipe: Recipe, part: Any) -> list[Found]:
    """A step's times with the recipe's timer fixes from cooking notes made (CF7)."""
    from themi_home.cooking_notes import timer_fixed

    return timer_fixed(db, recipe, part.label, durations(part.text))


def default_label(recipe: Recipe, step: str) -> str:
    """ "Sauce, step 3" where the recipe groups its steps, else "Step 3"."""
    from themi_home.cooking import step_parts

    group = next((p.group for p in step_parts(recipe) if p.label == step), "")
    return f"{group}, step {step}" if group else f"Step {step}"


# What "the timer" and "it" are about: any of them.
ABOUT_ANY = frozenset("the a my our it that this one timer timers kitchen time".split())


def time_left(row: dict[str, Any]) -> str:
    ends = datetime.fromisoformat(row["ends_at"])
    seconds = max(0, (ends - clock.now()).total_seconds())
    return f"{math.ceil(seconds / 60)} min" if seconds >= 60 else f"{int(seconds)} sec"


def timer_name(row: dict[str, Any]) -> str:
    """ "step 3" for a recipe's timer; "the 6 min timer" or "the tea" for one from chat."""
    if row["step"]:
        return f"step {row['step']}"
    return f"the {row['label'] or row['recipe']}"


@tool(
    "start_timer",
    "A timer they ask for in chat, counting down from now ('start a 6 minute timer', 'set a "
    "timer for 20 minutes for the tea'): it shows on the wall and Themi says when it's up. "
    "Not a message at a time of day (add_reminder), and not a recipe step's timer (the cook "
    "screen has those). minutes: how long, up to 480; label: what it's for in their words "
    "('the tea'), or ''.",
    {"minutes": {"type": "number"}, "label": {"type": "string"}},
)
async def start_timer(ctx: ToolContext, args: dict[str, Any]) -> str:
    cooking = ctx.services.maybe(keys.cooking)
    timers = cooking.timers if cooking is not None else None
    if timers is None:
        raise ToolFailed("Timers aren't set up.")
    try:
        minutes = float(args.get("minutes") or 0)
    except (TypeError, ValueError):
        raise ToolFailed("minutes must be a number.") from None
    if not 0 < minutes <= LONG:
        raise ToolFailed(
            f"A timer runs from a few seconds up to {LONG // 60} hours; for longer, or a time "
            "of day, use add_reminder."
        )
    label = " ".join(str(args.get("label") or "").split()).removeprefix("the ")
    _, ends = timers.start_alone(ctx.member, minutes, label)
    named = f" for {label}" if label else ""
    return f"Timer set: {minutes_text(minutes)}{named}, done at {timers.clock_text(ends)}."


@tool(
    "show_timers",
    "The kitchen timers running now, each with its time left and when it's done, and any that "
    "just went off: the cook screen's, the ones from chat, and the oven's own. Use it for any "
    "question about a timer ('how much longer on the timer?', 'when does the cake's go off?', "
    "'is there a timer on?'), and never say there is or isn't one without it.",
    {},
)
async def show_timers(ctx: ToolContext, args: dict[str, Any]) -> str:
    """F101f (bug #352): "There is no active timer", with the cake's at 3 minutes."""
    cooking = ctx.services.maybe(keys.cooking)
    timers = cooking.timers if cooking is not None else None
    if timers is None:
        raise ToolFailed("Timers aren't set up.")
    lines = timers.lines(ctx.member)
    if not lines:
        return NO_TIMERS
    return as_data("timers", "\n".join(f"- {line}" for line in lines))


class CookingTimers:
    def __init__(self, cooking: Cooking, jobs: Scheduler) -> None:
        self.cooking = cooking
        self.services = cooking.services
        self.db = cooking.db
        self.jobs = jobs

    def install(self) -> None:
        self.jobs.handler(JOB, prompt=True)(self.run_job)
        self.services.tools.register(start_timer)  # WA6
        self.services.tools.register(show_timers)  # F101f
        self.cooking.timers = self
        self.services.button_handlers["cooking_timer"] = self.on_button
        self.services.text_handlers.append(self.on_text)
        self.services.group_sources.append(  # EV3: "how long's left on the eggs?"
            lambda m: {home_groups.RECIPES.name} if self.running(m) else set()
        )

    # ----- buttons on a step ----------------------------------------------------------------

    def buttons(self, session: Session, part: Part) -> list[Button]:
        out = []
        recipe = self.cooking.recipes.get(session.recipe_id)
        found_times = step_durations(self.db, recipe, part) if recipe else durations(part.text)
        for found in found_times[:PER_STEP]:
            payload: dict[str, Any] = {
                "session": session.id, "step": part.label, "minutes": found.minutes,
            }  # fmt: skip
            if found.reminder:
                label = (
                    "Remind me tomorrow"
                    if found.said == "overnight"
                    else f"Remind me in {found.said}"
                )
                out.append(Button(label, "cooking_timer", {**payload, "action": "remind"}))
            else:
                out.append(
                    Button(f"Timer {found.said}", "cooking_timer", {**payload, "action": "start"})
                )
        return out

    # ----- running ------------------------------------------------------------------------

    def running(self, member: Member) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM cooking_timers WHERE member_id = ? AND fired_at IS NULL "
            "AND cancelled_at IS NULL ORDER BY ends_at",
            (member.id,),
        )

    def any_running(self) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM cooking_timers WHERE fired_at IS NULL AND cancelled_at IS NULL"
            )
        )

    def start(
        self,
        member: Member,
        session: Session,
        recipe: Recipe,
        step: str,
        minutes: float,
        label: str | None = None,
    ) -> datetime:
        """A timer for `step`; its label is theirs (CK3) or the step's ("Sauce, step 3").
        Returns when it ends."""
        return self.begin(member, session, recipe, step, minutes, label)[1]

    def begin(
        self,
        member: Member,
        session: Session,
        recipe: Recipe,
        step: str,
        minutes: float,
        label: str | None = None,
    ) -> tuple[int, datetime]:
        """`start`, returning the new timer's id too (F59h: the oven's timer is tied to it)."""
        now = clock.now()
        ends = now + timedelta(minutes=minutes)
        label = " ".join((label or "").split())[:LABEL] or default_label(recipe, step)
        timer_id = self.db.execute(
            "INSERT INTO cooking_timers (session_id, member_id, recipe, step, minutes, ends_at, "
            "in_group, created_at, label) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session.id, member.id, recipe.name, step, minutes, to_utc_iso(ends),
             int(session.in_group), to_utc_iso(now), label),
        )  # fmt: skip
        self.jobs.enqueue(JOB, {"timer": timer_id}, run_after=ends)
        return int(timer_id), ends

    def start_alone(self, member: Member, minutes: float, label: str = "") -> tuple[int, datetime]:
        """WA6: a timer from chat, with no cook session or step. Returns its id and end."""
        now = clock.now()
        ends = now + timedelta(minutes=minutes)
        label = " ".join(label.split())[:LABEL] or f"{minutes_text(minutes)} timer"
        timer_id = self.db.execute(
            "INSERT INTO cooking_timers (session_id, member_id, recipe, step, minutes, ends_at, "
            "in_group, created_at, label) VALUES (NULL, ?, ?, '', ?, ?, 0, ?, ?)",
            (member.id, label, minutes, to_utc_iso(ends), to_utc_iso(now), label),
        )
        self.jobs.enqueue(JOB, {"timer": timer_id}, run_after=ends)
        return int(timer_id), ends

    # ----- one timer, from the cook screen (CK3) -------------------------------------------

    def _one(self, member_id: int, timer_id: int) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM cooking_timers WHERE id = ? AND member_id = ? AND cancelled_at IS NULL",
            (timer_id, member_id),
        )

    def add(self, member_id: int, timer_id: int, minutes: int) -> datetime | None:
        """More time on a running timer, as a typed "add 2 minutes": the job already queued
        sees the later end and queues itself again."""
        row = self._one(member_id, timer_id)
        if row is None or row["fired_at"] is not None or not 0 < minutes <= 60:
            return None
        ends = datetime.fromisoformat(row["ends_at"]) + timedelta(minutes=minutes)
        self.db.execute(
            "UPDATE cooking_timers SET ends_at = ?, minutes = minutes + ? WHERE id = ?",
            (to_utc_iso(ends), minutes, row["id"]),
        )
        return ends

    def move(self, timer_id: int, ends: datetime) -> None:
        """F84: a running timer's new end, from the oven's timer it goes with (changed at the
        range). Sooner needs a job of its own; later, the one queued queues itself again."""
        row = self.db.one(
            "SELECT * FROM cooking_timers WHERE id = ? AND fired_at IS NULL "
            "AND cancelled_at IS NULL",
            (timer_id,),
        )
        if row is None:
            return
        was = datetime.fromisoformat(row["ends_at"])
        more = round((ends - was).total_seconds() / 60)
        self.db.execute(
            "UPDATE cooking_timers SET ends_at = ?, minutes = ? WHERE id = ?",
            (to_utc_iso(ends), max(1, row["minutes"] + more), timer_id),
        )
        if ends < was:
            self.jobs.enqueue(JOB, {"timer": timer_id}, run_after=ends)

    def owner_of(self, timer_id: int) -> int | None:
        """Whose timer it is, for a tap from a screen that's everyone's (the wall)."""
        row = self.db.one("SELECT member_id FROM cooking_timers WHERE id = ?", (timer_id,))
        return int(row["member_id"]) if row is not None else None

    def cancel(self, member_id: int, timer_id: int) -> bool:
        """One running timer off, as a typed "cancel the timer" (whose job finds it gone)."""
        return bool(
            self.db.update(
                "UPDATE cooking_timers SET cancelled_at = ? WHERE id = ? AND member_id = ? "
                "AND fired_at IS NULL AND cancelled_at IS NULL",
                (to_utc_iso(clock.now()), timer_id, member_id),
            )
        )

    def cleared_at_the_oven(self, timer_id: int) -> None:
        """Its twin on the range was turned off: this goes too, whoever set it. The oven knows,
        so it isn't told (`changed`)."""
        owner = self.owner_of(timer_id)
        if owner is not None and not self.cancel(owner, timer_id):
            self.clear(owner, timer_id)  # F107: already rung here, a little before the oven

    def not_silenced(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """F107: less those that ran out and were silenced on the oven they were sent to."""
        oven = self.services.maybe(keys.oven)
        now = clock.now()
        done = oven.silenced_cook_timers(now) if oven is not None else set()
        return [
            r
            for r in rows
            if r["id"] not in done
            or (r["fired_at"] is None and datetime.fromisoformat(r["ends_at"]) > now)
        ]

    async def changed(self) -> bool:
        """F45f (bug #215): the oven's timer follows a cancel or more time now. True when
        the oven's timer changed with it."""
        oven = self.services.maybe(keys.oven)
        if oven is None:
            return False
        try:
            return bool(await oven.follow_timers())
        except Exception:
            log.exception("The oven's timer didn't follow the cook screen's")
            return False

    def clear(self, member_id: int, timer_id: int) -> bool:
        """A fired timer tapped on the screen: the chime and the pulse stop."""
        return bool(
            self.db.update(
                "UPDATE cooking_timers SET cleared_at = ? WHERE id = ? AND member_id = ? "
                "AND fired_at IS NOT NULL AND cleared_at IS NULL",
                (to_utc_iso(clock.now()), timer_id, member_id),
            )
        )

    def shown(self, now: datetime, fired_shown: timedelta) -> list[dict[str, Any]]:
        """WA3: everyone's timers as the wall shows them: running, or gone off within
        `fired_shown` and not tapped (as the cook screen keeps them), soonest first."""
        return self.not_silenced(
            self.db.query(
                "SELECT * FROM cooking_timers WHERE cancelled_at IS NULL AND cleared_at IS NULL "
                "AND (fired_at IS NULL OR fired_at > ?) ORDER BY ends_at, id",
                (to_utc_iso(now - fired_shown),),
            )
        )

    async def run_job(self, payload: dict[str, Any]) -> None:
        row = self.db.one(
            "SELECT * FROM cooking_timers WHERE id = ? AND fired_at IS NULL "
            "AND cancelled_at IS NULL",
            (int(payload.get("timer", 0)),),
        )
        if row is None:
            return  # cancelled, or moved (a new job carries it)
        ends = datetime.fromisoformat(row["ends_at"])
        if ends > clock.now() + timedelta(seconds=1):  # "add 2 minutes" moved it later
            self.jobs.enqueue(JOB, {"timer": row["id"]}, run_after=ends)
            return
        self.db.execute(
            "UPDATE cooking_timers SET fired_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), row["id"]),
        )
        member = self.services.store.get_member(row["member_id"])
        session = self.cooking.get(row["session_id"]) if row["session_id"] else None
        front = self.cooking.current(member)
        go = (  # F64e: its recipe is set aside behind another: a tap brings it forward
            [Button(f"Go to {row['recipe']}"[:40], "cooking",
                    {"session": session.id, "action": "front"})]
            if session is not None and session.ended_at is None and front is not None
            and front.id != session.id else []
        )  # fmt: skip
        said = (
            f"Time's up: {minutes_text(row['minutes'])} for step {row['step']} of {row['recipe']}."
            if row["step"]
            else f"Time's up: {row['label'] or row['recipe']}."  # WA6: a timer from chat
        )
        await self.services.outbox.send(
            member,
            said,
            priority=Priority.URGENT,  # they set it: it rings in quiet hours too
            kind=KIND,  # to their own chat: a group message waits for everyone to be free
            buttons=go,
        )
        await self.cooking.timer_line(row["session_id"], row["label"] or f"step {row['step']}")

    def cancel_all(self, member: Member) -> int:
        return self.db.update(
            "UPDATE cooking_timers SET cancelled_at = ? WHERE member_id = ? AND fired_at IS NULL "
            "AND cancelled_at IS NULL",
            (to_utc_iso(clock.now()), member.id),
        )

    def everyones(self, member: Member) -> list[dict[str, Any]]:
        """F101f: every timer the wall shows, theirs first: the cook timers and chat's, then
        the oven's own, set on the range."""
        from themi_home.cooking_screen import FIRED_SHOWN  # it imports the cook session

        now = clock.now()
        rows = sorted(
            self.shown(now, FIRED_SHOWN), key=lambda r: (r["member_id"] != member.id, r["ends_at"])
        )
        oven = self.services.maybe(keys.oven)
        return rows + (oven.wall_timers(now, FIRED_SHOWN) if oven is not None else [])

    def lines(self, member: Member) -> list[str]:
        """Each as a line: "the cake (step 5 of Cake): 3 min left, done at 5:00 pm"."""
        out = []
        for row in self.everyones(member):
            name = f"{row['label'] or row['recipe']}"
            if row["step"]:
                name += f" (step {row['step']} of {row['recipe']})"
            if row["member_id"] not in (None, member.id):
                name += f", {self.services.store.get_member(row['member_id']).name}'s"
            ends = self.clock_text(datetime.fromisoformat(row["ends_at"]))
            state = (
                f"went off at {ends}"
                if row["fired_at"]
                else f"{time_left(row)} left, done at {ends}"
            )
            out.append(f"{name}: {state}")
        return out

    def answer_left(self, member: Member, said: str) -> str | None:
        """F101f: the answer to "how much longer on the timer?" (lower-case, no end mark), or
        None when it isn't asking that, or is about something no timer is for."""
        match = LEFT.match(said)
        if match is None or ASKS_LEFT.search(said) is None:
            return None
        rows = [r for r in self.everyones(member) if not r["fired_at"]]
        about = set(name_key(match.group("on") or match.group("when") or "").split()) - ABOUT_ANY
        if match.group("when") and not about and "timer" not in said:
            return None  # "when does it end?" may be about anything
        if about:
            rows = [
                r for r in rows
                if about <= set(name_key(
                    f"{r['label']} {r['recipe']} " + (f"step {r['step']}" if r["step"] else "")
                ).split())
            ]  # fmt: skip
        return self._left(member, rows) if rows else None

    def left_text(self, member: Member) -> str:
        return self._left(member, [r for r in self.everyones(member) if not r["fired_at"]])

    def _left(self, member: Member, timers: list[dict[str, Any]]) -> str:
        if not timers:
            return NO_TIMERS
        parts = []
        several = len({row["session_id"] for row in timers}) > 1  # F64e: say whose
        for row in timers:
            whose = f" of {row['recipe']}" if several and row["step"] else ""
            if row["member_id"] not in (None, member.id):
                whose += f" ({self.services.store.get_member(row['member_id']).name}'s)"
            parts.append(f"{time_left(row)} left on {timer_name(row)}{whose}")
        return "; ".join(parts) + "."

    # ----- taps and typing ------------------------------------------------------------------

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        member = self.services.store.get_member(event.member.id)
        action = payload.get("action")
        if action in ("keep", "cancel"):
            if action == "cancel" and payload.get("session"):  # F64e: that recipe's only
                self.db.execute(
                    "UPDATE cooking_timers SET cancelled_at = ? WHERE member_id = ? AND "
                    "session_id = ? AND fired_at IS NULL AND cancelled_at IS NULL",
                    (to_utc_iso(clock.now()), member.id, int(payload["session"])),
                )
                await self.changed()
            elif action == "cancel":
                self.cancel_all(member)
                await self.changed()
            self.cooking.answer_timers(member, kept=action == "keep")  # CK3: the screen too
            text = "Timers cancelled." if action == "cancel" else "The timers keep running."
            if event.button.message_id is not None:
                await self.services.outbox.edit(member, event.button.message_id, text)
            return
        session = self.cooking.get(int(payload.get("session", 0)))
        if session is None or (session.member_id != member.id and not session.in_group):
            return
        recipe = self.cooking.recipes.get(session.recipe_id)
        assert recipe is not None
        minutes = float(payload.get("minutes", 0))
        step = str(payload.get("step", ""))
        owner = self.services.store.get_member(session.member_id)
        if action == "remind":
            when = (
                next_waking_start(owner, clock.now(), self._tz())
                if minutes == 0
                else clock.now() + timedelta(minutes=minutes)
            )
            await self.services.outbox.send(
                owner, f"{recipe.name}: step {step} has had its time.", priority=Priority.NORMAL,
                kind=KIND, not_before=when, deadline=when + timedelta(minutes=30),
            )  # fmt: skip
            said = f"I'll say when step {step}'s time is up."
        else:
            ends = self.start(owner, session, recipe, step, minutes)
            done_at = self.clock_text(ends)
            said = f"Timer set: {minutes_text(minutes)} for step {step}, done at {done_at}."
        await self.services.outbox.send(owner, said, priority=Priority.REPLY, kind=KIND)
        if event.button.message_id is not None:  # a keyboard takes one tap: fresh buttons
            session.message_id = event.button.message_id
            await self.cooking.show(session)

    async def on_text(self, event: InboundEvent, member: Member, text: str) -> bool:
        said = " ".join(text.lower().strip().rstrip("!?. ").split())
        left = self.answer_left(member, said)
        if left is None and not self.running(member):
            return False
        if left is not None:
            reply = left
        elif CANCEL.match(said):
            count = self.cancel_all(member)
            reply = "Timer cancelled." if count == 1 else f"{count} timers cancelled."
            if await self.changed():
                reply = reply.removesuffix(".") + ", and the oven's too."
        elif found := ADD.match(said):
            row = self.running(member)[-1]
            ends = self.add(member.id, row["id"], int(found.group(1))) or clock.now()
            reply = (
                f"Added {found.group(1)} min: {timer_name(row)} is done at {self.clock_text(ends)}."
            )
        else:
            return False
        session = self.cooking.current(member) if event.from_page else None
        if session is not None:  # CK13: said on the cook screen, answered there
            await self.cooking.say(session, reply)
            return True
        await self.services.outbox.send(member, reply, priority=Priority.REPLY, kind=KIND)
        return True

    async def ask_on_end(self, member: Member, session_id: int | None = None) -> None:
        """A session ended with timers still running: keep them or not. F64e: with other
        recipes still on the go, only the ended one's timers are asked about."""
        mine = session_id is not None and bool(self.cooking.open_sessions(member))
        rows = [r for r in self.running(member) if not mine or r["session_id"] == session_id]
        if not rows:
            return
        only = {"session": session_id} if mine else {}
        await self.services.outbox.send(
            member,
            "There's a timer still running. Keep it going?",
            priority=Priority.REPLY,
            kind=KIND,
            buttons=[
                Button("Keep timers", "cooking_timer", {"action": "keep", **only}),
                Button("Cancel them", "cooking_timer", {"action": "cancel", **only}),
            ],
        )

    def _tz(self) -> str:
        family = self.services.store.get_family()
        return family.timezone if family else "UTC"

    def clock_text(self, moment: datetime) -> str:
        from themi.localtime import to_local

        local = to_local(moment, self._tz())
        hour = local.hour % 12 or 12
        return f"{hour}:{local.minute:02d} {'am' if local.hour < 12 else 'pm'}"


class CookingTimersModule(Module):
    """RC3c: a step's timers, as scheduler jobs."""

    name = "cooking_timers"
    message_kinds = (MessageKind("cooking_timer", "receptivity"),)
    title = "Cooking timers"
    group = COOKING
    icon = icons.CLOCK
    summary = "Sets the timers a recipe's steps call for."
    sample = (
        Said("start a 6 minute timer for the eggs", me=True),
        Said("Timer set: 6 minutes for the eggs, done at 8:12 am."),
        Said("Time's up: eggs."),
    )
    requires = ("cooking",)

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.cooking import Cooking  # at install: at the top it would be an import cycle
        from themi_home.kitchen_wall import cook_timers

        timers = ctx.provide(CookingTimers(ctx.get(Cooking), ctx.scheduler))
        timers.install()
        ctx.wall(cook_timers(timers))
