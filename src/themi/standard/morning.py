"""The morning message (MM1-MM5; the Themi Morning Message Plan).

One message starts the day, at the person's `morning_summary` time: a greeting, the date
and today's calendar events, a weather line only when the day's weather is worth knowing
(MM5, with the weather module), with up to four buttons for the rest:

    Good morning, Erin.
    Wed 21 Oct:
    - 10-11 am: Dentist (at Smile Dental)
    Rain likely from about 2 pm, high 58°F.

    [Today's tasks] [Email]
    [Everything else] [Just one thing]

- The calendar is their own and the family calendar's (F42d, idea #200). When their
  partner has events of their own that day, an [Everyone's calendar] button comes first
  and sends them (as far as the partner shares details); the day card draws the same.
- It's one proactive message and counts once toward the daily limit. Its time is its
  deadline, so the daily limit and good windows don't hold it (bug #57's rule), nor does a
  busy time or a calendar event (F103a: a private block kept it until 5 pm); quiet hours
  and a pause still do. It's built again as it goes, so it's true when it's read. It's
  dropped, with no recap, once it's `SEND_WITHIN` past when it could have gone.
- The morning tray (MM2): from the start of the day until the morning message goes, the
  outbox holds proactive `normal` and `low` messages in a tray instead of sending them:
  task nudges in "tasks", email (approval cards from email, the email audit, inbox notes)
  in "email", the rest in "other". Never held: urgent messages and replies, reminders the
  person set for a time, a task nudge for a time today or a medicine, a message meant to go
  at once (its deadline as it was made), answers (praise, an update's result), questions
  to the family group.
- A tap is answered as a reply (sent now, not counted): Today's tasks sends the morning
  list (today's due tasks and any held nudges, a tick each); Email and Everything else send
  what waits in their tray, each brought up to date; Just one thing is `focus_now` with one.
  The message is then edited to drop that button. A button with nothing behind it isn't
  shown. A tap on an older day's message says so and answers with today's.
- Nothing tapped by noon: one message, with the same buttons for what still waits (or at
  5 pm when a busy time covers noon). It counts once; there's no other push. What's still in
  a tray after that waits for tomorrow's morning message.
- In burnout mode (F103b) it's the greeting, the calendar and its blocks, with only
  Everyone's calendar as a button, and there's no recap.
- The weather line is a statement, never advice, and is rebuilt with the message. A
  noteworthy line alone is reason enough to send the message. PT6a: so is a line about
  their own parcels due that day or with a problem, after the weather.
- No morning message (the setting's off, or Themi was down past `SEND_WITHIN`): no tray;
  anything left in one goes back to the normal flow.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member, NotFound
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core import keys
from themi.localtime import free_from, quiet_hours_end, to_utc_iso
from themi.standard.burnout import HELD_TEXT, held_answer, resting
from themi.standard.day_summary import DaySummary, DaySummaryPreferences
from themi.standard.drawings import DAY_CARD, DrawingsPreferences
from themi.standard.tasks import TaskBoard, nudged_task

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

SEND_WITHIN = timedelta(hours=3)  # a morning missed by more than this (Themi was down) is skipped
TIMELY = timedelta(minutes=5)  # a deadline this close to when it was made: meant to go at once
RECAP_AT = time(12)
RECAP_BUSY_AT = time(17)  # when a busy time covers noon
RECAP_AFTER = timedelta(hours=2)  # F103a: never sooner than this after the message itself

KIND = "morning"
RECAP_KIND = "morning_recap"
TASKS, EMAIL, OTHER, ONE = "tasks", "email", "other", "one"
EVERYONE = "everyone"  # F42d (idea #200): their partner's calendar, behind a button
LABELS = {
    EVERYONE: "Everyone's calendar",
    TASKS: "Today's tasks",
    EMAIL: "Email",
    OTHER: "Everything else",
    ONE: "Just one thing",
}
ORDER = (EVERYONE, TASKS, EMAIL, OTHER, ONE)

TASK_KINDS = frozenset({"task", "task_summary"})
EMAIL_KINDS = frozenset({"email", "email_audit"})
# Never held: Themi's own morning messages, what the person set for a time, what answers
# them, and notices that are about this very moment.
NEVER_TRAYED = frozenset(
    {
        KIND,
        RECAP_KIND,
        "summary",
        "reminder",
        "routine",
        "break",
        "focus",
        "system",
        "slow_notice",
    }
)

GREETINGS = ("Good morning, {name}.", "Morning, {name}.")
NOTHING_ON_TEXT = "Nothing on the calendar today."
NOTHING_YOURS_TEXT = "Nothing on your calendar today."  # F42d: only someone else's day
THEIR_DAY_TEXT = "{name}'s day, {day:%a %d %b}:\n{lines}"
RECAP_TEXT = "A few things from this morning are still here, whenever you want them."
STALE_TEXT = "That one was from {day:%a %d %b}; here's today."
NO_TASKS_TEXT = "Nothing due today."
NO_EMAIL_TEXT = "Nothing waiting from email."
NO_OTHER_TEXT = "Nothing else waiting."


class MorningMessage:
    def __init__(self, services: Services, summary: DaySummary, board: TaskBoard) -> None:
        self.services = services
        self.summary = summary
        self.board = board
        self.db = services.store.db
        self.outbox = services.outbox
        # KB4: a module's block of its own after the lines (the baby's morning handoff), or
        # None. Reason enough to send the message, like a noteworthy line.
        self.blocks: list[Callable[[Member, date], str | None]] = []

    def install(self) -> None:
        self.services.provide(keys.morning, self)
        self.outbox.tray = self
        self.outbox.past_busy.add(KIND)  # F103a (bug #360): they chose its time
        self.outbox.refreshers[KIND] = self._refresh
        self.outbox.captions[DAY_CARD] = self._caption  # F49g
        self.services.button_handlers[KIND] = self.on_button

    # ----- whose mornings ------------------------------------------------------------------

    def _at(self, member: Member) -> time | None:
        return self.services.store.preferences(member.id, DaySummaryPreferences).morning_summary

    def morning_on(self, member: Member) -> bool:
        return member.reachable and self._at(member) is not None

    def _today(self) -> date:
        return clock.now().astimezone(self.summary.tz()).date()

    def _on(self, day: date, at: time) -> datetime:
        return datetime(day.year, day.month, day.day, at.hour, at.minute, tzinfo=self.summary.tz())

    def _record(self, member: Member, day: date) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM morning_summaries WHERE member_id = ? AND day = ?",
            (member.id, day.isoformat()),
        )

    def holding(self, member: Member, now: datetime) -> bool:
        """Whether the morning's messages wait in the tray for this person now: from the
        start of the day until their morning message has gone."""
        at = self._at(member)
        if at is None or not member.reachable:
            return False
        day = now.astimezone(self.summary.tz()).date()
        record = self._record(member, day)
        if record is None:
            return now < self._on(day, at) + SEND_WITHIN
        if record["outbox_id"] is None:
            return False  # nothing to say this morning, or too late: the usual flow
        return self.outbox.is_waiting(record["outbox_id"])

    # ----- the tray ------------------------------------------------------------------------

    def tray_for(self, member: Member, row: dict[str, Any], now: datetime) -> str | None:
        kind = row["kind"]
        if kind in NEVER_TRAYED or not self.holding(member, now):
            return None
        if resting(self.services, member):
            return None  # F103b: its message has no button to bring this back
        if (
            row["deadline"]
            and datetime.fromisoformat(row["deadline"])
            <= datetime.fromisoformat(row["created_at"]) + TIMELY
        ):
            return None  # meant to go at once (a timely approval, a bundle already made)
        if kind in TASK_KINDS:
            task_id = nudged_task(row)
            if task_id is not None and self._audit_task(task_id):
                return EMAIL  # the email audit's nudge (E2)
            if task_id is not None and self._timed(task_id, now):
                return None
            return TASKS
        if kind in EMAIL_KINDS or (kind == "approval" and self._from_email(row["id"])):
            return EMAIL
        return OTHER

    def _audit_task(self, task_id: int) -> bool:
        return bool(self.db.one("SELECT 1 FROM email_audits WHERE task_id = ?", (task_id,)))

    def _timed(self, task_id: int, now: datetime) -> bool:
        """A medicine, or a task for a time today: its nudge goes at its time."""
        try:
            task = self.board.get(task_id)
        except NotFound:
            return False
        today = now.astimezone(self.summary.tz()).date()
        return task.medicine or (
            task.due_on == today and (task.due_time or task.from_time) is not None
        )

    def _from_email(self, outbox_id: int) -> bool:
        """An approval card staged from an email: one of an email thread's messages (F26b),
        or a single card for an email action."""
        if self.db.one("SELECT 1 FROM approval_groups WHERE outbox_id = ?", (outbox_id,)):
            return True
        return bool(
            self.db.one(
                "SELECT 1 FROM approval_messages m JOIN pending_actions a ON a.id = m.action_id "
                "WHERE m.outbox_id = ? AND (a.category LIKE 'email%' "
                "OR a.category = 'calendar_from_email')",
                (outbox_id,),
            )
        )

    # ----- the message ---------------------------------------------------------------------

    def text(self, member: Member, day: date) -> str:
        """The greeting, then the day's calendar (MM1) and the weather when it's worth
        knowing (MM5), without the AI."""
        greeting = GREETINGS[day.toordinal() % len(GREETINGS)].format(name=member.name)
        events = self.summary.items(member, day, partner=True, tasks=False, scope="mine")
        weather = self.weather_line(member, day)
        parcels = self.parcels_line(member, day)  # PT6a
        fridge = self.fridge_line(member, day)  # FR4
        trip = self.trip_line(member, day)  # VA3
        tail = "".join(f"\n{line}" for line in (weather, parcels, fridge, trip) if line)
        tail += "".join(f"\n\n{block}" for block in self.blocks_for(member, day))  # KB4
        if not events:
            nothing = NOTHING_YOURS_TEXT if self._theirs(member, day) else NOTHING_ON_TEXT
            return f"{greeting} {nothing}{tail}"
        lines = "\n".join(f"- {e}" for e in events)
        return f"{greeting}\n{day:%a %d %b}:\n{lines}{tail}"

    def blocks_for(self, member: Member, day: date) -> list[str]:
        """KB4: the modules' blocks for them that day."""
        return [block for source in self.blocks if (block := source(member, day))]

    def weather_line(self, member: Member, day: date) -> str | None:
        """MM5: the day's weather from their morning time, when it's noteworthy; None
        without the weather module, on a fair day, or with no forecast to go on."""
        weather = self.services.maybe(keys.weather)
        at = self._at(member)
        if at is None:
            return None
        start = self._on(day, at)
        trips = self.services.maybe(keys.trips)  # VA8: away, the weather where they are
        away = trips.weather_line(member, start) if trips is not None else None
        if away is not None:
            return away or None
        return weather.line(start) if weather is not None else None

    def parcels_line(self, member: Member, day: date) -> str | None:
        """PT6a: their own parcels due that day, or with a problem; None without email
        triage or with nothing to say."""
        deliveries = self.services.maybe(keys.deliveries)
        return deliveries.morning_line(member.id, day) if deliveries is not None else None

    def fridge_line(self, member: Member, day: date) -> str | None:
        """FR4: what they put in the fridge that's best or ready that day; None without the
        Leftovers module, with nothing, or with their preference off."""
        leftovers = self.services.maybe(keys.leftovers)
        return leftovers.morning_line(member, day) if leftovers is not None else None

    def trip_line(self, member: Member, day: date) -> str | None:
        """VA3: getting ready for a trip they're going on; VA8: while away, a line about
        home. None without the Trips module or a trip."""
        trips = self.services.maybe(keys.trips)
        return trips.morning_line(member, day) if trips is not None else None

    def _worth_sending(self, member: Member, day: date, offers: list[str]) -> bool:
        return bool(
            offers
            or self.has_events(member, day)
            or self.weather_line(member, day)
            or self.parcels_line(member, day)
            or self.fridge_line(member, day)
            or self.trip_line(member, day)
            or self.blocks_for(member, day)
            or self._empty_ok(member)
        )

    def picture(self, member: Member) -> str | None:
        """DC5: the day card goes with it, when drawings are on and they haven't turned the
        picture off. Drawn as it goes, so it's as up to date as the words."""
        if self.services.maybe(keys.drawings) is None:
            return None
        prefs = self.services.store.preferences(member.id, DrawingsPreferences)
        return DAY_CARD if prefs.picture_morning else None

    def _caption(self, member: Member, row: dict[str, Any]) -> str | None:
        """F49g (idea #221): the words beside the drawn day card when they chose "Just the
        greeting": the card shows the events, the weather and its alert. None: all of them."""
        prefs = self.services.store.preferences(member.id, DrawingsPreferences)
        if prefs.morning_text != "greeting" or row.get("kind") != KIND:
            return None
        return self.short_text(member, date.fromisoformat(_day(row)))

    def short_text(self, member: Member, day: date) -> str:
        """The greeting, and what the day card had no room for: all-day events past its rows
        (the card draws every timed event, the weather panel and an alert)."""
        from themi.drawing.layout import all_day_rows

        greeting = GREETINGS[day.toordinal() % len(GREETINGS)].format(name=member.name)
        drawings = self.services.maybe(keys.drawings)
        if drawings is None:
            return greeting
        card = drawings.day_card
        events = card.events(member, day, card.start(member, day), scope="mine")
        all_day = [e for e in events if e.all_day]
        shown, _ = all_day_rows([e.key for e in all_day])
        hidden = [e.said for e in all_day if e.key not in shown]  # DC14: text says whose
        return f"{greeting}\nAlso all day: {', '.join(hidden)}." if hidden else greeting

    def has_events(self, member: Member, day: date) -> bool:
        return bool(self.summary.items(member, day, partner=True, tasks=False))

    def offers(self, member: Member, day: date, tapped: set[str] | None = None) -> list[str]:
        """The buttons with something behind them, in their order, less those tapped. In
        burnout mode none that ask anything (F103b)."""
        tapped = tapped or set()
        if resting(self.services, member):
            return [EVERYONE] if self._theirs(member, day) and EVERYONE not in tapped else []
        trays = {r["tray"] for r in self.outbox.trayed(member.id)}
        due = bool(self.summary.due(member, day))
        shown = {
            EVERYONE: bool(self._theirs(member, day)),
            TASKS: due or TASKS in trays,
            EMAIL: EMAIL in trays,
            OTHER: OTHER in trays,
            ONE: due and self.services.maybe(keys.focus) is not None,
        }
        return [o for o in ORDER if shown[o] and o not in tapped]

    def buttons(self, offers: list[str], day: date) -> list[Button]:
        return [Button(LABELS[o], KIND, {"action": o, "day": day.isoformat()}) for o in offers]

    def _tapped(self, record: dict[str, Any] | None) -> set[str]:
        return {t for t in (record or {}).get("tapped", "").split(",") if t}

    def _refresh(self, member: Member, row: dict[str, Any]) -> tuple[str, list[Button]] | None:
        """As it goes: today's calendar and what's behind the buttons now. An older day's
        is dropped (it also expires)."""
        day = date.fromisoformat(_day(row))
        if day != self._today():
            return None
        offers = self.offers(member, day)
        if not self._worth_sending(member, day, offers):
            return None
        return self.text(member, day), self.buttons(offers, day)

    def _empty_ok(self, member: Member) -> bool:
        return self.services.store.preferences(
            member.id, DaySummaryPreferences
        ).morning_summary_empty

    # ----- the scheduler jobs --------------------------------------------------------------

    async def morning(self) -> int:
        """Send each morning message that's due. Returns how many went (or were queued)."""
        tz = self.summary.tz()
        now = clock.now().astimezone(tz)
        today = now.date()
        sent = 0
        for member in self.services.store.list_members():
            at = self._at(member)
            if at is None or not member.reachable:
                self.outbox.untray(member.id)  # turned off with things held: the usual flow
                continue
            due_at = self._on(today, at)
            record = self._record(member, today)
            if record is not None:
                self._let_go(member, today, record)
                continue
            if now < due_at:
                continue
            self.db.execute(
                "INSERT INTO morning_summaries (member_id, day) VALUES (?, ?)",
                (member.id, today.isoformat()),
            )
            if now >= due_at + SEND_WITHIN:
                self.outbox.untray(member.id)  # Themi was down: nothing is lost, it all goes
                continue
            self.outbox.tray_waiting(member.id)
            weather = self.services.maybe(keys.weather)
            if weather is not None:
                await weather.ensure_today()  # Themi just started: a forecast first
            offers = self.offers(member, today)
            if not self._worth_sending(member, today, offers):
                continue
            result = await self.outbox.send(
                member,
                self.text(member, today),
                priority=Priority.NORMAL,
                kind=KIND,
                buttons=self.buttons(offers, today),
                dedupe_key=f"morning-{member.id}-{today.isoformat()}",
                deadline=due_at,  # the time they chose: the daily limit doesn't hold it (#57)
                expires=self._too_late(member, due_at),
                picture=self.picture(member),
            )
            self.db.execute(
                "UPDATE morning_summaries SET outbox_id = ? WHERE member_id = ? AND day = ?",
                (result.outbox_id, member.id, today.isoformat()),
            )
            sent += 1
        return sent

    def _too_late(self, member: Member, due_at: datetime) -> datetime:
        """F103a: when the message is no use any more: `SEND_WITHIN` past its time, or past
        the quiet hours it's in, and never past its own day."""
        could_go = quiet_hours_end(member, due_at, str(self.summary.tz()))
        day = due_at.date()
        return min(could_go + SEND_WITHIN, self._on(day + timedelta(days=1), time()))

    def _let_go(self, member: Member, day: date, record: dict[str, Any]) -> None:
        """F103a: today's message was dropped (too late, or nothing left to say): what it held
        goes back to the usual flow, and there's no recap."""
        if record["outbox_id"] is None or record["recap_at"]:
            return
        if self.outbox.status(record["outbox_id"]) is None:
            self.outbox.untray(member.id)
            self._recapped(member, day)

    async def rest(self, member: Member) -> None:
        """F103b: burnout mode has just started: what went today stops asking. The morning
        message and its recap lose their task buttons; a list of tasks says it's held."""
        today = self._today()
        start = self._on(today, time())
        rows = [
            row
            for kind in (KIND, RECAP_KIND, "task_summary", "focus")
            for row in self.outbox.find(member_id=member.id, kind=kind, status="sent")
            if row["sent_at"] >= to_utc_iso(start) and row["telegram_message_id"] is not None
        ]
        for row in rows:
            number = row["telegram_message_id"]
            if row["kind"] in (KIND, RECAP_KIND):
                await self._edit(member, number, self.offers(member, today), today)
            elif row["buttons"] != "[]":
                await self.outbox.edit(member, number, HELD_TEXT)

    async def recap(self) -> int:
        """Noon (5 pm when a busy time covers noon): one message for what still waits from
        the morning, with its buttons. Once a day at most. Returns how many went."""
        tz = self.summary.tz()
        now = clock.now().astimezone(tz)
        today = now.date()
        sent = 0
        for member in self.services.store.list_members():
            if not self.morning_on(member):
                continue
            record = self._record(member, today)
            if record is None or record["outbox_id"] is None or record["recap_at"]:
                continue
            status = self.outbox.status(record["outbox_id"])
            noon = self._on(today, RECAP_AT)
            if status != "sent" or now < noon or resting(self.services, member):
                continue
            went = self.outbox.sent_at(record["outbox_id"])
            if went is not None and now < went + RECAP_AFTER:
                continue
            if not self.outbox.trayed(member.id):
                self._recapped(member, today)  # all looked at: nothing to come back to
                continue
            when = noon
            if self._busy(member, noon):
                when = self._on(today, RECAP_BUSY_AT)
                if now < when:
                    continue
            offers = self.offers(member, today, self._tapped(record))
            self._recapped(member, today)
            if not offers:
                continue
            await self.outbox.send(
                member,
                RECAP_TEXT,
                priority=Priority.NORMAL,
                kind=RECAP_KIND,
                buttons=self.buttons(offers, today),
                dedupe_key=f"morning-recap-{member.id}-{today.isoformat()}",
                deadline=when,
                expires=datetime(today.year, today.month, today.day, tzinfo=tz) + timedelta(days=1),
            )
            sent += 1
        return sent

    def _busy(self, member: Member, moment: datetime) -> bool:
        source = self.outbox.calendar_blocks
        blocks = source(member, moment, moment + timedelta(hours=6)) if source else []
        return free_from(member, moment, str(self.summary.tz()), blocks) != moment

    def _recapped(self, member: Member, day: date) -> None:
        self.db.execute(
            "UPDATE morning_summaries SET recap_at = ? WHERE member_id = ? AND day = ?",
            (to_utc_iso(clock.now()), member.id, day.isoformat()),
        )

    # ----- the buttons ---------------------------------------------------------------------

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        member = self.services.store.get_member(event.member.id)
        action = str(event.button.payload.get("action"))
        day = date.fromisoformat(str(event.button.payload.get("day")))
        today = self._today()
        if action != EVERYONE and await held_answer(
            self.services, member, KIND, event.button.payload
        ):
            return
        if day != today:
            await self.outbox.send(member, STALE_TEXT.format(day=day), priority=Priority.REPLY)
            await self._edit(member, event.button.message_id, [], day)
        else:
            tapped = self._tap(member, today, action)
            await self._edit(
                member, event.button.message_id, self.offers(member, today, tapped), today
            )
        if action == EVERYONE:
            await self._everyone(member, today)
        elif action == TASKS:
            await self._tasks(member, today)
        elif action == EMAIL:
            if not await self.outbox.release(member, EMAIL):
                await self.outbox.send(member, NO_EMAIL_TEXT, priority=Priority.REPLY)
        elif action == OTHER:
            if not await self.outbox.release(member, OTHER):
                await self.outbox.send(member, NO_OTHER_TEXT, priority=Priority.REPLY)
        elif action == ONE:
            focus = self.services.maybe(keys.focus)
            if focus is None:
                await self._tasks(member, today)
            else:
                await focus.send(member, count=1)

    def _theirs(self, member: Member, day: date) -> list[tuple[Member, list[str]]]:
        """F42d: each other person's own events that day, as far as they share them (the
        family calendar's are in the message already)."""
        out = []
        for other in self.services.store.list_members():
            if other.id == member.id:
                continue
            lines = self.summary.items(other, day, viewer=member, tasks=False, scope="own")
            if lines:
                out.append((other, lines))
        return out

    async def _everyone(self, member: Member, day: date) -> None:
        theirs = self._theirs(member, day)
        if not theirs:
            await self.outbox.send(member, NOTHING_ON_TEXT, priority=Priority.REPLY)
            return
        for other, lines in theirs:
            text = THEIR_DAY_TEXT.format(
                name=other.name, day=day, lines="\n".join(f"- {line}" for line in lines)
            )
            await self.outbox.send(member, text, priority=Priority.REPLY, kind=KIND)

    def _tap(self, member: Member, day: date, action: str) -> set[str]:
        tapped = self._tapped(self._record(member, day)) | {action}
        self.db.execute(
            "UPDATE morning_summaries SET tapped = ? WHERE member_id = ? AND day = ?",
            (",".join(o for o in ORDER if o in tapped), member.id, day.isoformat()),
        )
        return tapped

    async def _edit(
        self, member: Member, message_id: int | None, offers: list[str], day: date
    ) -> None:
        """The tapped message again, without the button just tapped (or any, for an older
        day's): it shows what's been looked at."""
        if message_id is None:
            return
        row = self.outbox.last(member_id=member.id, message_id=message_id)
        if row is None:
            return
        words = row["text"]
        if row["picture_sent"]:  # F49g: under the card, the words it went with
            words = self._caption(member, row) or words
        await self.outbox.edit(member, message_id, words, self.buttons(offers, day))

    async def _tasks(self, member: Member, today: date) -> None:
        """Today's tasks, and any task nudge held this morning, as the morning list."""
        tasks = list(self.summary.due(member, today))
        seen = {t.id for t in tasks}
        for row in self.outbox.trayed(member.id, TASKS):
            task_id = nudged_task(row)
            self.outbox.cancel(row["id"])  # the list is their nudge now
            if task_id is None or task_id in seen:
                continue
            try:
                task = self.board.get(task_id)
            except NotFound:
                continue
            if task.status == "open":
                seen.add(task.id)
                tasks.append(task)
        if not tasks:
            await self.outbox.send(member, NO_TASKS_TEXT, priority=Priority.REPLY)
            return
        await self.board.send_list(member, tasks)


def _day(row: dict[str, Any]) -> str:
    """The day a morning message is for, from its dedupe key ("morning-3-2026-10-21")."""
    return str(row["dedupe_key"])[-10:]
