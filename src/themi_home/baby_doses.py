"""KB5: a child's medicines and doses. The parents save what the doctor said (the medicine,
the dose in the doctor's words, how often, the times); reminders reach both of them; a
second dose inside the saved interval asks first, saying when the last one was and who gave
it. Themi never works out a dose: every dose it says is one the parents saved or logged.

Rx1's safe wording: "not sure" never becomes given, and the safe way is no second dose
until it's checked, or until her doctor or pharmacist says.

At night (KB3) a reminder goes to the parent on shift (to both with nobody on), at once; the
parent off shift reads the night's doses in their handoff (KB4)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol

from themi import clock, region
from themi.accounts import Child, Member
from themi.accounts.together import together
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.core.wording import and_list, name_key
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.baby import (
    OTHER_HOME,
    BabyLogs,
    ChildLog,
    at_words,
    clock_words,
    length_words,
    which_baby,
)
from themi_home.baby_nights import BabyShifts

KIND = "baby_dose"  # the outbox kind and the buttons' kind
DEFAULT_GUARD = timedelta(hours=4)  # a medicine with no saved interval: ask inside this
REMIND_WITHIN = timedelta(hours=2)  # a reminder later than this after its time isn't sent
GIVEN_ASK = "Given already, or later?"
NOT_SURE_TEXT = (
    "Not sure is okay. The safe way is no second dose until it's checked, or until her doctor "
    "or pharmacist says. Nothing is logged."
)


@dataclass(frozen=True)
class Medicine:
    id: int
    child_id: int
    name: str
    dose: str  # in the doctor's words, as the parents saved it
    instructions: str
    every_hours: float | None
    times: tuple[time, ...]
    starts: date
    ends: date | None

    @property
    def interval(self) -> timedelta | None:
        return timedelta(hours=self.every_hours) if self.every_hours else None

    def says(self) -> str:
        """'Amoxicillin, 5ml'."""
        return ", ".join(p for p in (self.name, self.dose) if p)


def time_words(at: time) -> str:
    """'8am', '8:30pm'."""
    return region.clock(at, gap="")


def same_medicine(a: str, b: str) -> bool:
    """'Tylenol' and 'infant Tylenol' are the same; '' matches nothing."""
    ka, kb = name_key(a), name_key(b)
    return bool(ka and kb) and (ka in kb or kb in ka)


class Elsewhere(Protocol):
    """HH17: the other home of a child with two."""

    async def hear(self, child_id: int) -> None:
        """Its latest doses into the log here, or up to 30 seconds spent trying."""
        ...

    def caution(self, child_id: int, name: str) -> str:
        """What to say before a dose whatever the log says, or ""."""
        ...

    def longest(self, child_id: int, name: str) -> timedelta | None:
        """The longer interval, while the homes differ about one."""
        ...

    def reminded_there(self, child_id: int, at: datetime) -> bool:
        """HH19: whether that time's reminder is the other home's to send."""
        ...


class ChildMedicines:
    def __init__(self, logs: BabyLogs, shifts: BabyShifts) -> None:
        self.logs = logs
        self.shifts = shifts
        self.services = logs.services
        self.store = logs.store
        self.db = logs.db
        # HH16: called with a medicine a guardian here saved, or stopped (True)
        self.on_change: list[Callable[[Medicine, bool], None]] = []
        # HH17: a child's other home, asked before a dose is logged or a reminder is sent
        self.elsewhere: Elsewhere | None = None

    # ----- what the doctor said -----------------------------------------------------

    def save(
        self,
        actor: Member,
        child_id: int,
        name: str,
        dose: str,
        *,
        every_hours: float | None = None,
        times: tuple[time, ...] = (),
        days: int = 0,
        instructions: str = "",
    ) -> Medicine:
        if not self.logs.children.can_act_for(actor.id, child_id):
            raise PermissionError("only a child's guardian saves medicines")
        name = " ".join(name.split())
        if not name:
            raise ValueError("Which medicine?")
        today = clock.now().astimezone(self.logs.tz()).date()
        ends = today + timedelta(days=days - 1) if days > 0 else None
        saved = self.keep(
            Medicine(
                0, child_id, name, dose.strip(), instructions.strip(), every_hours or None,
                tuple(sorted(times)), today, ends,
            ),
            by=actor.id,
        )  # fmt: skip
        for hook in self.on_change:
            hook(saved, False)
        return saved

    def keep(self, medicine: Medicine, by: int | None = None) -> Medicine:
        """Write it down in place of the one it's the same as: a guardian's (`save`), or as
        the other home has it (HH16)."""
        self.end(medicine.child_id, medicine.name)  # saving it again replaces it
        details = {
            "name": medicine.name, "dose": medicine.dose, "instructions": medicine.instructions,
        }  # fmt: skip
        medicine_id = self.db.execute(
            "INSERT INTO child_medicines (child_id, details, every_hours, times, starts, ends, "
            "saved_by, saved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                medicine.child_id,
                self.store.cipher.encrypt(json.dumps(details)),
                medicine.every_hours,
                json.dumps([t.strftime("%H:%M") for t in medicine.times]),
                medicine.starts.isoformat(),
                medicine.ends.isoformat() if medicine.ends else None,
                by,
                to_utc_iso(clock.now()),
            ),
        )
        found = self.get(medicine_id)
        assert found is not None
        return found

    def stop(self, actor: Member, child_id: int, name: str) -> bool:
        if not self.logs.children.can_act_for(actor.id, child_id):
            raise PermissionError("only a child's guardian changes medicines")
        ended = self.end(child_id, name)
        for medicine in ended:
            for hook in self.on_change:
                hook(medicine, True)
        return bool(ended)

    def end(self, child_id: int, name: str) -> list[Medicine]:
        found = [m for m in self.active(child_id) if same_medicine(m.name, name)]
        for medicine in found:
            self.db.execute(
                "UPDATE child_medicines SET stopped_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), medicine.id),
            )
        return found

    def set_interval(self, medicine_id: int, every_hours: float | None) -> None:
        """HH16: the interval both homes agreed."""
        self.db.execute(
            "UPDATE child_medicines SET every_hours = ? WHERE id = ?", (every_hours, medicine_id)
        )

    def _from_row(self, row: dict[str, Any]) -> Medicine:
        details = json.loads(self.store.cipher.decrypt(row["details"]).reveal())
        return Medicine(
            row["id"],
            row["child_id"],
            details["name"],
            details.get("dose", ""),
            details.get("instructions", ""),
            row["every_hours"],
            tuple(time.fromisoformat(t) for t in json.loads(row["times"])),
            date.fromisoformat(row["starts"]),
            date.fromisoformat(row["ends"]) if row["ends"] else None,
        )

    def get(self, medicine_id: int) -> Medicine | None:
        row = self.db.one("SELECT * FROM child_medicines WHERE id = ?", (medicine_id,))
        return self._from_row(row) if row else None

    def active(self, child_id: int, day: date | None = None) -> list[Medicine]:
        day = day or clock.now().astimezone(self.logs.tz()).date()
        rows = self.db.query(
            "SELECT * FROM child_medicines WHERE child_id = ? AND stopped_at IS NULL "
            "AND starts <= ? AND (ends IS NULL OR ends >= ?) ORDER BY id",
            (child_id, day.isoformat(), day.isoformat()),
        )
        return [self._from_row(r) for r in rows]

    def saved_for(self, child_id: int, name: str) -> Medicine | None:
        return next((m for m in self.active(child_id) if same_medicine(m.name, name)), None)

    # ----- the guard ----------------------------------------------------------------

    def last_dose(self, child_id: int, name: str, now: datetime) -> ChildLog | None:
        doses = self.logs.between(child_id, now - timedelta(days=2), now + timedelta(seconds=1))
        given = [d for d in doses if d.kind == "dose"]
        return next(
            (d for d in reversed(given) if same_medicine(d.details.get("medicine", ""), name)),
            None,
        )

    async def hear(self, child_id: int) -> None:
        """HH17: ask the other home first: a dose there counts here."""
        if self.elsewhere is not None:
            await self.elsewhere.hear(child_id)

    def caution(self, child_id: int, name: str) -> str:
        return self.elsewhere.caution(child_id, name) if self.elsewhere is not None else ""

    def guard(self, child_id: int, name: str) -> timedelta:
        """How far apart two doses have to be not to be asked about."""
        saved = self.saved_for(child_id, name)
        longer = self.elsewhere.longest(child_id, name) if self.elsewhere is not None else None
        return longer or (saved.interval if saved else None) or DEFAULT_GUARD

    def asks_first(self, child_id: int, name: str, at: datetime) -> str:
        """What a dose then has to be asked about, as a key a card can send back with its
        "Log it anyway"; "" when nothing."""
        near, caution = self.near_dose(child_id, name, at), self.caution(child_id, name)
        said = hashlib.sha256(caution.encode()).hexdigest()[:12] if caution else ""
        return "/".join(p for p in (near.key if near else "", said) if p)

    def near_dose(self, child_id: int, name: str, at: datetime) -> ChildLog | None:
        """The dose a new one at `at` would be too close to, before it or after it (KB12: one
        filled in for 1:00 when 2:00's is logged); None when it's fine."""
        interval = self.guard(child_id, name)
        doses = self.logs.between(child_id, at - interval, at + interval)
        close = [
            d
            for d in doses
            if d.kind == "dose"
            and abs(at - d.at) < interval
            and same_medicine(d.details.get("medicine", ""), name)
        ]
        return min(close, key=lambda d: (abs(at - d.at), -d.id), default=None)

    def near_words(self, child: Child, name: str, at: datetime, near: ChildLog) -> str:
        """KB5's guard: when that dose was, who gave it and what's saved."""
        saved = self.saved_for(child.id, name)
        order = "before" if near.at <= at else "after"
        given = (
            f"{child.called} had {near.details.get('medicine', name)} "
            f"{at_words(near.at, clock.now(), self.logs.tz())}"
            + (
                f", at {OTHER_HOME}"
                if near.by_name == OTHER_HOME
                else f", given by {near.by_name}"
                if near.by_name
                else ", logged on the wall"
            )
            + f" ({length_words(abs(at - near.at))} {order} this one)."
        )
        rule = (
            child.spoken(f" Her saved instructions say every {saved.every_hours:g} hours.")
            if saved and saved.every_hours and not self._differ(child.id, name)
            else ""
        )
        return f"{given}{rule}"

    def _differ(self, child_id: int, name: str) -> bool:
        return self.elsewhere is not None and self.elsewhere.longest(child_id, name) is not None

    def too_soon(self, child: Child, name: str, at: datetime) -> str | None:
        """KB5's guard: what to ask before logging a dose inside the saved interval (or,
        with none saved, within four hours of another); None when it's fine."""
        near, caution = self.near_dose(child.id, name, at), self.caution(child.id, name)
        if near is not None:
            words = f"{self.near_words(child, name, at, near)} {caution}".strip()
            return f"{words} Log another dose anyway?"
        return f"{caution} Log this dose?" if caution else None

    # ----- reminders ----------------------------------------------------------------

    def reminder_text(self, child: Child, medicine: Medicine, now: datetime) -> str:
        zone = self.logs.tz()
        line = f"{child.called}: {medicine.says()}, as saved from the doctor."
        if medicine.instructions:
            line += f" ({medicine.instructions})"
        last = self.last_dose(child.id, medicine.name, now)
        if last is not None:
            by = f", at {OTHER_HOME}" if last.by_name == OTHER_HOME else f", {last.by_name}"
            line += f" Last given {clock_words(last.at, now, zone)}{by if last.by_name else ''}."
        if caution := self.caution(child.id, medicine.name):
            line += f" {caution}"
        return f"{line} {GIVEN_ASK}"

    async def remind_due(self) -> None:
        """The periodic job: each saved time that has come, once, to both parents (at
        night, to the one on shift)."""
        now, zone = clock.now(), self.logs.tz()
        today = now.astimezone(zone).date()
        for child in self.logs.babies():
            for medicine in self.active(child.id, today):
                for at in medicine.times:
                    due = datetime.combine(today, at, zone)
                    if not due <= now < due + REMIND_WITHIN:
                        continue
                    if self.elsewhere is not None and self.elsewhere.reminded_there(child.id, due):
                        continue  # HH19: the home the child is at says it
                    if self.db.one(
                        "SELECT 1 FROM child_dose_reminders WHERE medicine_id = ? AND due_at = ?",
                        (medicine.id, to_utc_iso(due)),
                    ):
                        continue
                    self.db.execute(
                        "INSERT INTO child_dose_reminders (medicine_id, due_at, sent_at) "
                        "VALUES (?, ?, ?)",
                        (medicine.id, to_utc_iso(due), to_utc_iso(now)),
                    )
                    await self._remind(child, medicine, due)

    async def _remind(self, child: Child, medicine: Medicine, due: datetime) -> None:
        await self.hear(child.id)
        now = clock.now()
        text = self.reminder_text(child, medicine, now)
        payload = {"child": child.id, "medicine": medicine.id}
        buttons = [
            Button("Given", KIND, {**payload, "answer": "given"}),
            Button("Not sure", KIND, {**payload, "answer": "not_sure"}),
            Button("Later", KIND, {**payload, "answer": "later"}),
        ]
        night = self.shifts.night_of(now)
        on = self.shifts.on_shift(night) if night is not None else None
        for adult in self.logs.children.guardians(child.id):
            if night is not None and on is not None and on.id != adult.id:
                continue  # off shift: the handoff has it in the morning
            await self.services.outbox.send(
                adult,
                text,
                # at night the one up with her needs it now; by day, at its time
                priority=Priority.URGENT if night is not None else Priority.NORMAL,
                kind=KIND,
                buttons=buttons,
                deadline=due,
                dedupe_key=f"child-dose:{medicine.id}:{to_utc_iso(due)}",
            )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload: dict[str, Any] = event.button.payload
        member, child_id = event.member, int(payload["child"])
        outbox = self.services.outbox
        if not self.logs.children.can_act_for(member.id, child_id):
            await outbox.send(member, "That button isn't yours to use.", priority=Priority.REPLY)
            return
        medicine = self.get(int(payload["medicine"]))
        if medicine is None:
            return
        answer = payload["answer"]
        if answer == "not_sure":
            await outbox.send(
                member,
                self.store.get_child(child_id).spoken(NOT_SURE_TEXT),
                priority=Priority.REPLY,
                kind=KIND,
            )
            return
        if answer == "not_given":
            await outbox.send(member, "Nothing is logged.", priority=Priority.REPLY, kind=KIND)
            return
        if answer == "later":
            await outbox.send(member, "Okay, later.", priority=Priority.REPLY, kind=KIND)
            return
        child = self.store.get_child(child_id)
        await self.hear(child.id)
        now = clock.now()
        near = self.near_dose(child.id, medicine.name, now)
        if near is not None and answer != "again":
            first = self.near_words(child, medicine.name, now, near)
            if near.elsewhere:  # HH17: two may have been given: never refuse to write it down
                again = {**payload, "answer": "again"}
                buttons = [
                    Button("Yes, log it", KIND, again),
                    Button("No", KIND, {**payload, "answer": "not_given"}),
                ]
                await outbox.send(
                    member,
                    f"{first} Did you give another one?",
                    priority=Priority.REPLY,
                    kind=KIND,
                    buttons=buttons,
                )
                return
            # the other parent gave it already: don't log it twice
            await outbox.send(
                member, f"{first} Not logged again.", priority=Priority.REPLY, kind=KIND
            )
            return
        entry = self.logs.log(
            child_id, "dose", {"medicine": medicine.name, "dose": medicine.dose}, by=member
        )
        await self.logs.say_logged(member, entry)
        if caution := self.caution(child_id, medicine.name):
            await outbox.send(member, caution, priority=Priority.REPLY, kind=KIND)

    # ----- the handoff (KB4) --------------------------------------------------------

    def next_due_line(self, child: Child, now: datetime) -> str | None:
        """For the morning handoff: each medicine's next time today, or for one taken as
        needed, the soonest the next may be (from her saved interval)."""
        zone = self.logs.tz()
        lines = []
        for medicine in self.active(child.id):
            local = now.astimezone(zone)
            upcoming = [t for t in medicine.times if t > local.time()]
            if upcoming:
                lines.append(f"{medicine.says()} next at {time_words(upcoming[0])}")
                continue
            last = self.last_dose(child.id, medicine.name, now)
            if medicine.interval and last is not None and last.at + medicine.interval > now:
                soonest = clock_words(last.at + medicine.interval, now, zone)
                lines.append(f"{medicine.name} not before {soonest}")
        return f"Next: {'; '.join(lines)}." if lines else None


# ----- the tool -----------------------------------------------------------------------


def _medicines(ctx: ToolContext) -> ChildMedicines:
    found = ctx.services.maybe(keys.child_medicines)
    if found is None:
        raise ToolFailed("The Baby module isn't on.")
    return found


def _times(words: list[str]) -> tuple[time, ...]:
    found = []
    for word in words:
        try:
            found.append(time.fromisoformat(word.strip()))
        except ValueError as exc:
            raise ToolFailed(f"'{word}' isn't a time as HH:MM.") from exc
    return tuple(found)


@tool(
    "child_medicine",
    "A baby's medicine as the parents saved it from the doctor ('the doctor said amoxicillin 5ml "
    "twice a day, 8am and 8pm, for 10 days'; 'Tylenol 2.5ml every 6 hours as needed'). action "
    "save: medicine; dose exactly as the doctor said it, never worked out; every_hours: the least "
    "time between doses if said, else 0; times: reminder times as HH:MM (24-hour), [] for as "
    "needed; days: how many days, 0 until stopped. action stop: 'he's done with the amoxicillin'. "
    "action list: the saved medicines. Never suggest or work out a dose; a question about a dose "
    "goes to the doctor or pharmacist. A save is the doctor's own word: say what's saved, with no "
    "caution to check with them.",
    {
        "child": {"type": "string"},
        "action": {"type": "string", "enum": ["save", "stop", "list"]},
        "medicine": {"type": "string"},
        "dose": {"type": "string"},
        "every_hours": {"type": "number"},
        "times": {"type": "array", "items": {"type": "string"}},
        "days": {"type": "integer"},
    },
)
async def child_medicine(ctx: ToolContext, args: dict[str, Any]) -> str:
    medicines = _medicines(ctx)
    baby = which_baby(ctx, medicines.logs, str(args.get("child") or ""), little=True)  # KL6
    action, name = args["action"], str(args.get("medicine") or "")
    try:
        if action == "list":
            saved = medicines.active(baby.id)
            if not saved:
                return f"No medicines are saved for {baby.called}."
            return "; ".join(saved_words(m) for m in saved) + "."
        if action == "stop":
            if medicines.stop(ctx.member, baby.id, name):
                return f"Stopped {name} for {baby.called}: no more reminders."
            return f"No saved medicine called {name} for {baby.called}."
        saved = medicines.save(
            ctx.member,
            baby.id,
            name,
            str(args.get("dose") or ""),
            every_hours=float(args.get("every_hours") or 0) or None,
            times=_times(list(args.get("times") or [])),
            days=int(args.get("days") or 0),
        )
    except (PermissionError, ValueError) as exc:
        raise ToolFailed(str(exc)) from exc
    who = together(ctx.services.store, [g.id for g in medicines.logs.children.guardians(baby.id)])
    reach = f" Reminders go to {who.all_of_you}." if saved.times else ""
    return f"Saved for {baby.called}: {saved_words(saved)}, as the doctor said.{reach}"


def saved_words(medicine: Medicine) -> str:
    parts = [medicine.says()]
    if medicine.times:
        parts.append("at " + and_list([time_words(t) for t in medicine.times]))
    if medicine.every_hours:
        parts.append(f"at least {medicine.every_hours:g} hours apart")
    if medicine.ends:
        parts.append(f"until {medicine.ends:%a %b} {medicine.ends.day}")
    return ", ".join(parts)
