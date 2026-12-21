"""The oven: what Themi tells and does with the range's two ovens (OV3, the Oven Module Plan).

The connector (`themi_home.connectors.smarthq`) reads and writes the ovens; this decides who
hears what and puts every write through the trust tiers:

- `oven_heat` (preheat, proof, a new temperature): never automatic (capped). The tap on the
  cook screen or a card is the person's yes: Themi stages it and approves it as them, so the
  audit has it and no second card asks again (approvals hold the category). A heat card
  older than `STALE` is refused, and the oven as it is now is said instead.
- `oven_timer` (the oven's kitchen timer): asked by default, a rule may make it automatic.
  A tap is the request.
- `oven_off`: automatic from the start, so turning an oven off never waits on anyone. It's
  still staged, so it's in the audit. If staging ever left it waiting (an anomaly
  escalation), the person is told to turn it off at the range.

What people hear, through the outbox, once per heat-up (`oven_heatups`):

- "The lower oven's preheated to 400°F.", to whoever started it through Themi.
- "The oven timer's done.", to whoever set it through Themi, unless a cook-screen timer
  covers it (OV5): then that one says it.
- The probe nearing its target and reaching it, to whoever's cooking with that oven, else
  everyone.
- Left on: still on when the first person's quiet hours begin, or 30 minutes after a cook
  session ended. Everyone hears it, with [Turn it off] [It's fine]. [It's fine] holds it
  until the next heat-up.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.autonomy import Decision
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.localtime import in_quiet_hours, quiet_hours_start, to_utc_iso
from themi_home import keys
from themi_home.connectors.smarthq import (
    LOWER,
    UPPER,
    Oven,
    OvenReading,
    OvenRefused,
    OvenWatcher,
    SmartHQError,
)
from themi_home.connectors.smarthq import events as ov

if TYPE_CHECKING:
    from themi.autonomy.engine import ExecutionContext
    from themi.core.approvals import ApprovalsUI

log = logging.getLogger(__name__)

HEAT_CATEGORY, HEAT = "oven_heat", "devices.oven_heat"
TIMER_CATEGORY, TIMER = "oven_timer", "devices.oven_timer"
OFF_CATEGORY, OFF = "oven_off", "devices.oven_off"
BUTTON = "oven"
STALE = timedelta(minutes=10)  # a heat card older than this is refused, and refreshed
LEFT_ON_AFTER = timedelta(minutes=30)  # after a cook session ended
PROBE_NEAR_F = 5
TIMER_KIND, COOK = "timer", "cook"  # F73b, F73d: oven_kitchen_timers.kind
LATE_S, EXACT_S = 60, 10  # F84: how late a timer's end may be: from a 30 s read, or a push
IN_STEP = timedelta(seconds=90)  # F84: the read before a push this recent: the push is the change
DIALLED = timedelta(minutes=1)  # F84: changed this soon after it began: still being set
THEMIS_WITHIN = timedelta(minutes=2)  # F73b: an oven timer Themi set started this near it
BEEP_SHOWN = timedelta(minutes=2)  # F107: "Time's up" for the oven's timer goes by itself
PRESS = timedelta(seconds=3)  # F107: a button just before the reading that says it ended
STARTED_WITHIN = timedelta(minutes=5)  # a heat-up begun this soon after Themi's write is its


@dataclass(frozen=True)
class Said:
    """What a tap did, in words for the person."""

    ok: bool
    words: str


class OvenControl:
    def __init__(self, services: Services, watcher: OvenWatcher, approvals: ApprovalsUI) -> None:
        self.services = services
        self.watcher = watcher
        self.approvals = approvals
        self.db = services.store.db
        self.autonomy = services.autonomy
        self._why: dict[int, str] = {}  # action id -> why the oven refused, for the person
        self._key_down = False  # F107
        self._pressed_at: datetime | None = None
        self._following = False  # OV5: syncing the oven's timer (its own reads come back here)

    def install(self) -> None:
        # The tap is the yes (or the request): no card in the chat for these.
        self.approvals.held.update({HEAT_CATEGORY, TIMER_CATEGORY})
        self.autonomy.executors.register(HEAT)(self._heat)
        self.autonomy.executors.register(TIMER)(self._timer)
        self.autonomy.executors.register(OFF)(self._off)
        self.watcher.listeners.append(self.on_reading)
        self.watcher.lost_listeners.append(self.on_lost)
        self.services.button_handlers[BUTTON] = self.on_button

    # ----- what the cook screen and the cards call -------------------------------------

    def linked(self) -> bool:
        return self.watcher.account.linked() and bool(self.watcher.ovens())

    def oven(self, cavity: str) -> Oven | None:
        return self.watcher.oven(cavity)

    def for_mode(self, mode: int) -> Oven | None:
        """The oven that does this mode (the lower for convection; the upper for Proof); for
        Bake, the lower oven, the bigger one."""
        if mode == ov.PROOF:
            return self.oven(UPPER)
        return self.oven(LOWER) if mode in ov.OFFERS[LOWER] else self.oven(UPPER)

    async def heat(
        self,
        member: Member,
        oven: Oven,
        mode: int,
        temp_f: int,
        *,
        offered_at: datetime | None = None,
        session_id: int | None = None,
    ) -> Said:
        """Preheat (or proof): staged in `oven_heat` and approved by this tap."""
        if offered_at is not None and clock.now() - offered_at > STALE:
            return Said(False, f"That was a while ago, so I've left it. {await self.now(oven)}")
        why = self.watcher.can_heat(oven, mode, temp_f)
        if why:
            return Said(False, why)
        last = self.watcher.last(oven)
        if last is not None and last.on and last.mode == mode and last.set_f == temp_f:
            return Said(True, f"The {oven.name} is already on {ov.state_words(last)}.")
        doing = f"{ov.mode_words(mode)} at {temp_f}°F" if mode != ov.PROOF else "Proof (85°F)"
        payload = {"oven": oven.cavity, "mode": mode, "temp_f": temp_f, "session": session_id}
        staged = await self.autonomy.stage(
            HEAT_CATEGORY, member, f"Start the {oven.name} on {doing}", payload, HEAT,
            interactive=True,
        )  # fmt: skip
        outcome = staged
        if staged.action.status == "pending":  # capped: always asks, and this tap answered
            outcome = await self.autonomy.resolve(staged.action.id, Decision.APPROVE, by=member)
        return self._said(outcome.action.id, outcome.action.status, outcome.message)

    async def set_timer(self, member: Member, minutes: int, *, link: int | None = None) -> Said:
        """The upper oven's kitchen timer (`link`: the cook-screen timer it goes with, OV5)."""
        oven = self.oven(ov.TIMER_OVEN)
        if oven is None:
            return Said(False, "Themi can't see the oven.")
        what = f"Set the oven's timer for {minutes} minutes" if minutes else "Clear the oven timer"
        outcome = await self.autonomy.stage(
            TIMER_CATEGORY, member, what, {"minutes": minutes, "link": link}, TIMER,
            interactive=True, requested=True,
        )  # fmt: skip
        if outcome.action.status == "pending":
            return Said(False, f"Waiting on your yes: {what}.")
        return self._said(outcome.action.id, outcome.action.status, outcome.message)

    async def off(self, member: Member, oven: Oven) -> Said:
        """Turn it off: `oven_off`, automatic, so it never waits."""
        outcome = await self.autonomy.stage(
            OFF_CATEGORY, member, f"Turn the {oven.name} off", {"oven": oven.cavity}, OFF,
            interactive=True, requested=True,
        )  # fmt: skip
        if outcome.action.status == "pending":  # escalated: don't leave it to a card
            return Said(False, f"I couldn't turn the {oven.name} off. Turn it off on the range.")
        return self._said(outcome.action.id, outcome.action.status, outcome.message)

    async def now(self, oven: Oven) -> str:
        """The oven as it is, in a sentence."""
        try:
            reading = await self.watcher.read(oven)
        except SmartHQError:
            return f"I can't read the {oven.name} right now."
        return f"The {oven.name} is {ov.state_words(reading)}."

    def _said(self, action_id: int, status: str, message: str) -> Said:
        if status == "done":
            return Said(True, message)
        why = self._why.pop(action_id, None)
        return Said(False, why or message)

    # ----- the executors ------------------------------------------------------------------

    async def _heat(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        oven = self._oven(payload)
        try:
            reading = await self.watcher.heat(
                oven, int(payload["mode"]), int(payload["temp_f"]), ctx.member
            )
        except OvenRefused as exc:
            self._why[ctx.action_id] = str(exc)
            raise
        self._heatup(oven, reading, ctx.member, payload.get("session"))
        if reading.state == ov.STATE_PROOF:
            return f"The {oven.name} is on Proof (85°F)."
        return f"The {oven.name} is preheating to {reading.set_f}°F."

    async def _timer(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        oven = self.oven(ov.TIMER_OVEN)
        if oven is None:
            raise SmartHQError("no oven")
        minutes = int(payload["minutes"])
        # F84: the oven has one timer, so a new one takes the place of the last: that one's
        # cook timer goes on by itself, and isn't moved by what the oven shows now.
        last = self._open_timer(oven) if minutes else None
        self._let_go(last, to_utc_iso(clock.now()))
        try:
            await self.watcher.set_timer(oven, minutes, ctx.member)
        except BaseException as exc:
            self._let_go(last, None)
            if isinstance(exc, OvenRefused):
                self._why[ctx.action_id] = str(exc)
            raise
        if not minutes:  # F45f: a clear isn't a timer, so no 0-minute row left open
            return "The oven timer's cleared."
        self.db.execute(
            "INSERT INTO oven_timers (oven_id, member_id, minutes, cooking_timer_id, set_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (oven.id, ctx.member.id, minutes, payload.get("link"), to_utc_iso(clock.now())),
        )
        return f"The oven's timer is set for {_minutes(minutes)}."

    def _let_go(self, row: dict[str, Any] | None, at: str | None) -> None:
        if row is not None:
            self.db.execute("UPDATE oven_timers SET done_at = ? WHERE id = ?", (at, row["id"]))

    async def _off(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        oven = self._oven(payload)
        try:
            await self.watcher.off(oven, ctx.member)
        except OvenRefused as exc:
            self._why[ctx.action_id] = str(exc)
            raise
        return f"The {oven.name} is off."

    def _oven(self, payload: dict[str, Any]) -> Oven:
        oven = self.oven(str(payload["oven"]))
        if oven is None:
            raise SmartHQError("That oven isn't linked any more.")
        return oven

    # ----- heat-ups -------------------------------------------------------------------------

    def _heatup(
        self, oven: Oven, reading: OvenReading, member: Member | None, session: Any = None
    ) -> int:
        """The open heat-up for this oven, started now if there's none; Themi's write names
        who started it."""
        row = self.open_heatup(oven)
        if row is not None:
            if member is not None and row["member_id"] is None:
                self.db.execute(
                    "UPDATE oven_heatups SET member_id = ?, session_id = ? WHERE id = ?",
                    (member.id, session, row["id"]),
                )
            return int(row["id"])
        return self.db.execute(
            "INSERT INTO oven_heatups (oven_id, member_id, session_id, mode, set_f, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                oven.id,
                member.id if member else None,
                session,
                reading.mode,
                reading.set_f,
                to_utc_iso(clock.now()),
            ),
        )

    def open_heatup(self, oven: Oven) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM oven_heatups WHERE oven_id = ? AND ended_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (oven.id,),
        )

    def started_by(self, oven: Oven) -> Member | None:
        """Who started the oven's current heat-up through Themi, if anyone did."""
        row = self.open_heatup(oven)
        if row is None or row["member_id"] is None:
            return None
        return self.services.store.get_member(int(row["member_id"]))

    # ----- what the oven says ------------------------------------------------------------

    async def on_reading(self, oven: Oven, before: OvenReading | None, now: OvenReading) -> None:
        if now.on:
            self._heatup(oven, now, None)
        else:
            self.db.execute(
                "UPDATE oven_heatups SET ended_at = ? WHERE oven_id = ? AND ended_at IS NULL",
                (to_utc_iso(clock.now()), oven.id),
            )
        timer = None
        if oven.cavity == ov.TIMER_OVEN and now.timer_minutes is not None:
            recent = before is not None and before.read_at is not None
            recent = recent and clock.now() - before.read_at < IN_STEP  # type: ignore[union-attr,operator]
            timer = self._kitchen_timer(  # F73b: before anything's told
                oven, now.timer_minutes, before.timer_minutes if before else None,
                fresh=now.pushed and recent,
            )  # fmt: skip
        what = f"{ov.mode_words(now.mode)} {now.set_f}°F" if now.on else ""
        self._kitchen_timer(  # F73d: a timed bake
            oven, now.cook_minutes_left or 0, before.cook_minutes_left if before else None,
            kind=COOK, what=what,
        )  # fmt: skip
        self._keys(now.key_down)
        if before is None:
            return  # the starting point: nothing to tell
        heatup = self.open_heatup(oven)
        if heatup is not None and before.preheating and now.heated and now.state in ov.COOKING:
            await self._preheated(oven, now, heatup)
        if timer == "moved":
            self._timer_moved(oven, now.timer_minutes or 0)
        elif timer is not None:
            await self._timer_done(oven, cleared=timer == "cleared")
        self._silence()
        if oven.cavity == ov.TIMER_OVEN:
            await self._follow_cook_timers(oven)
        if heatup is not None and now.probe_f is not None and now.probe_target_f:
            await self._probe(oven, now, heatup)

    async def _preheated(self, oven: Oven, now: OvenReading, heatup: dict[str, Any]) -> None:
        if heatup["preheated_at"] or heatup["member_id"] is None:
            return  # started at the range: whoever did is standing at it
        self.db.execute(
            "UPDATE oven_heatups SET preheated_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), heatup["id"]),
        )
        member = self.services.store.get_member(int(heatup["member_id"]))
        await self.services.outbox.send(
            member,
            f"The {oven.name}'s preheated to {now.set_f}°F.",
            priority=Priority.URGENT,  # they asked for it
            kind="oven",
            dedupe_key=f"oven-preheated-{heatup['id']}",
        )

    # ----- F107: silencing the beep ----------------------------------------------------------

    def _keys(self, down: bool) -> None:
        """A button going down on the range; one that stays down is one press."""
        if down and not self._key_down:
            self._pressed_at = clock.now()
        self._key_down = down

    def _silence(self) -> None:
        """Any button on the range: someone's at the oven, so what has run out there is off
        the wall and the cook screen, as Got it."""
        at = clock.now()
        if self._pressed_at is None or at - self._pressed_at > PRESS:
            return
        for table in ("oven_kitchen_timers", "oven_timers"):
            self.db.execute(
                f"UPDATE {table} SET silenced_at = ? WHERE fired_at IS NOT NULL "
                "AND silenced_at IS NULL",
                (to_utc_iso(at),),
            )

    def silenced_cook_timers(self, now: datetime) -> set[int]:
        """The cook timers sent to the oven whose beep there was silenced, or began
        `BEEP_SHOWN` ago: done with, once they've run out."""
        rows = self.db.query(
            "SELECT cooking_timer_id FROM oven_timers WHERE cooking_timer_id IS NOT NULL "
            "AND fired_at IS NOT NULL AND (silenced_at IS NOT NULL OR fired_at <= ?)",
            (to_utc_iso(now - BEEP_SHOWN),),
        )
        return {int(r["cooking_timer_id"]) for r in rows}

    def _open_timer(self, oven: Oven) -> dict[str, Any] | None:
        """The timer Themi set that the oven's running now."""
        return self.db.one(
            "SELECT * FROM oven_timers WHERE oven_id = ? AND minutes > 0 AND done_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (oven.id,),
        )

    async def _timer_done(self, oven: Oven, *, cleared: bool) -> None:
        row = self._open_timer(oven)
        if row is None:
            return  # set at the range: it beeps there
        at = to_utc_iso(clock.now())
        self.db.execute(
            "UPDATE oven_timers SET done_at = ?, fired_at = ? WHERE id = ?",
            (at, None if cleared else at, row["id"]),
        )
        if row["cooking_timer_id"] is not None:  # OV5: the cook screen's own timer says it
            cooking = self.services.maybe(keys.cooking)
            if cleared and cooking is not None and cooking.timers is not None:
                cooking.timers.cleared_at_the_oven(int(row["cooking_timer_id"]))  # both go
            return
        if cleared:
            return  # whoever turned it off knows
        member = self.services.store.get_member(int(row["member_id"]))
        await self.services.outbox.send(
            member,
            "The oven timer's done.",
            priority=Priority.URGENT,
            kind="oven",
            dedupe_key=f"oven-timer-{row['id']}",
        )

    def _timer_moved(self, oven: Oven, minutes: int) -> None:
        """F84: given a new time at the range: the cook timer it goes with ends with it."""
        row = self._open_timer(oven)
        if row is None:
            return
        at = clock.now()
        self.db.execute(
            "UPDATE oven_timers SET minutes = ?, set_at = ? WHERE id = ?",
            (minutes, to_utc_iso(at), row["id"]),
        )
        cooking = self.services.maybe(keys.cooking)
        if row["cooking_timer_id"] is None or cooking is None or cooking.timers is None:
            return
        cooking.timers.move(int(row["cooking_timer_id"]), at + timedelta(minutes=minutes))

    # ----- F73b (idea #316): the oven's own timer, for the wall -------------------------

    def _kitchen_timer(
        self,
        oven: Oven,
        minutes: int,
        before: int | None,
        *,
        fresh: bool = False,
        kind: str = TIMER_KIND,
        what: str = "",
    ) -> str | None:
        """Follow the kitchen timer (F73d: or, `kind` COOK, an oven's cook time, `what` it's
        cooking) as the oven shows it, `before` being the reading before this. Returns what
        happened to one already running: "moved" (a new time), "cleared" or "fired".

        The oven says whole minutes, rounded up, so what it says is the most there can be
        left, and exactly what's left as it changes. F84: `fresh` is a reading the range
        pushed, so a change in it has just happened, and the end comes into step with it. A
        time that went up, or is less than the end can be out by (`late_s`), is a new one:
        it closes the row and opens another, except while it's still being dialled in. Back
        to 0 within `late_s` of its end it ran out (fired); earlier, it was cleared. A cook
        time keeps its first end."""
        at = clock.now()
        row = self.db.one(
            "SELECT * FROM oven_kitchen_timers WHERE oven_id = ? AND kind = ? "
            "AND ended_at IS NULL ORDER BY id DESC LIMIT 1",
            (oven.id, kind),
        )
        exact = fresh and minutes != before and kind == TIMER_KIND
        late_s = EXACT_S if exact else LATE_S
        said = at + timedelta(minutes=minutes)  # the latest it can end
        happened = None
        if row is not None:
            ends = datetime.fromisoformat(row["ends_at"])
            if not minutes:
                fired = at >= ends - timedelta(seconds=row["late_s"])
                self._end_row(row, at, min(at, ends) if fired else None)
                return "fired" if fired else "cleared"
            off = (said - ends).total_seconds()  # above 0: more left than Themi has it
            rose = before is not None and minutes > before
            if kind == COOK:
                moved = rose or not -120 < off < 120
            else:
                moved = minutes != before and (rose or off < -row["late_s"] or off > 120)
            if not moved:
                if kind == TIMER_KIND and (off <= -2 or (exact and off <= EXACT_S)):
                    self.db.execute(  # in step; a second or two off isn't worth a redraw
                        "UPDATE oven_kitchen_timers SET ends_at = ?, late_s = ? WHERE id = ?",
                        (to_utc_iso(min(ends, said)), min(late_s, row["late_s"]), row["id"]),
                    )
                return None
            happened = "moved"
            if at - datetime.fromisoformat(row["started_at"]) < DIALLED:
                self.db.execute(
                    "UPDATE oven_kitchen_timers SET minutes = ?, started_at = ?, ends_at = ?, "
                    "late_s = ? WHERE id = ?",
                    (minutes, to_utc_iso(at), to_utc_iso(said), late_s, row["id"]),
                )
                return happened
            self._end_row(row, at, None)
        if minutes > 0:
            self.db.execute(
                "INSERT INTO oven_kitchen_timers (oven_id, kind, what, minutes, started_at, "
                "ends_at, late_s) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (oven.id, kind, what, minutes, to_utc_iso(at), to_utc_iso(said), late_s),
            )
        return happened

    def _end_row(self, row: dict[str, Any], at: datetime, fired: datetime | None) -> None:
        self.db.execute(
            "UPDATE oven_kitchen_timers SET ended_at = ?, fired_at = ? WHERE id = ?",
            (to_utc_iso(at), to_utc_iso(fired) if fired else None, row["id"]),
        )

    async def cancel_from_wall(self, row_id: int) -> bool:
        """F84: Cancel on the wall's card for a timer set at the range. The wall has no one
        person at it, so it's staged as the household's first member, as its tap is the
        request."""
        row = self.db.one(
            "SELECT * FROM oven_kitchen_timers WHERE id = ? AND ended_at IS NULL", (row_id,)
        )
        if row is None or row["kind"] != TIMER_KIND:
            return False  # a cook time's end is the oven's: that's turning it off
        said = await self.set_timer(self.services.store.list_members()[0], 0)
        if not said.ok:
            log.warning("The wall's Cancel didn't clear the oven's timer: %s", said.words)
        return said.ok

    def wall_timers(self, now: datetime, fired_shown: timedelta) -> list[dict[str, Any]]:
        """F73b: the oven's own timers the wall shows, in the shape `kitchen_alerts` reads:
        running, or run out within `fired_shown` (a kitchen timer, `BEEP_SHOWN`) with no button
        pressed on the range since (F107). One Themi set (an `oven_timers` row still
        running, or one from within `THEMIS_WITHIN` of its start and not done by then) isn't
        here: its cook timer's card stands."""
        rows = self.db.query(
            "SELECT k.* FROM oven_kitchen_timers k WHERE (k.ended_at IS NULL OR "
            "(k.silenced_at IS NULL AND k.fired_at > CASE k.kind WHEN 'timer' THEN ? ELSE ? END)) "
            "AND NOT EXISTS (SELECT 1 FROM "
            "oven_timers t WHERE k.kind = 'timer' AND t.oven_id = k.oven_id AND t.minutes > 0 AND "
            "((t.done_at IS NULL AND k.ended_at IS NULL) OR (t.done_at >= k.started_at AND "
            "ABS(julianday(t.set_at) - julianday(k.started_at)) * 86400 <= ?))) "
            "ORDER BY k.ends_at, k.id",
            (
                to_utc_iso(now - min(fired_shown, BEEP_SHOWN)),
                to_utc_iso(now - fired_shown),
                THEMIS_WITHIN.total_seconds(),
            ),
        )
        names = {o.id: o.name for o in self.watcher.ovens()}
        out: list[dict[str, Any]] = []
        for r in rows:
            row = {
                "id": r["id"], "source": "oven", "member_id": None, "session_id": None,
                "step": None, "recipe": "", "label": "Oven timer", "minutes": r["minutes"],
                "ends_at": r["ends_at"], "fired_at": r["fired_at"],
            }  # fmt: skip
            if r["kind"] == COOK:  # F73d: "Lower oven · Bake 350°F", "Bake's done"
                name = names.get(r["oven_id"], "oven")
                what = r["what"] or "Cooking"
                mode = what.rsplit(" ", 1)[0] if what.endswith("°F") else what
                row.update(
                    label=f"{name[:1].upper()}{name[1:]} · {what}",
                    running_label="Cook time",
                    can_cancel=False,  # F84: that's turning the oven off
                    up_numerals=f"{mode}'s done",
                )
            out.append(row)
        return out

    async def follow_timers(self) -> bool:
        """F45f (bug #215): a cook-screen timer cancelled or given more time reaches the
        oven's at once, not at the oven's next reading. True when the oven's changed."""
        oven = self.oven(ov.TIMER_OVEN)
        if oven is None or not self.linked():
            return False
        before = self.db.scalar("SELECT COUNT(*) FROM oven_actions")
        await self._follow_cook_timers(oven)
        return bool(self.db.scalar("SELECT COUNT(*) FROM oven_actions") != before)

    async def _follow_cook_timers(self, oven: Oven) -> None:
        """OV5: a cook-screen timer cancelled clears the oven's; one given more time moves
        the oven's to match."""
        if self._following:
            return
        self._following = True
        try:
            for row in self.db.query(
                "SELECT t.*, c.cancelled_at AS c_cancelled, c.fired_at AS c_fired, "
                "c.ends_at AS c_ends FROM oven_timers t JOIN cooking_timers c "
                "ON c.id = t.cooking_timer_id WHERE t.oven_id = ? AND t.minutes > 0 "
                "AND t.done_at IS NULL",
                (oven.id,),
            ):
                member = self.services.store.get_member(int(row["member_id"]))
                if row["c_fired"]:
                    continue  # it ended: the oven's ends with it
                expected = datetime.fromisoformat(row["set_at"]) + timedelta(minutes=row["minutes"])
                if row["c_cancelled"]:
                    minutes = 0
                elif datetime.fromisoformat(row["c_ends"]) - expected >= timedelta(minutes=1):
                    left = datetime.fromisoformat(row["c_ends"]) - clock.now()
                    minutes = max(1, math.ceil(left.total_seconds() / 60))
                else:
                    continue
                self.db.execute(
                    "UPDATE oven_timers SET done_at = ? WHERE id = ?",
                    (to_utc_iso(clock.now()), row["id"]),
                )
                await self.set_timer(member, minutes, link=row["cooking_timer_id"] or None)
        finally:
            self._following = False

    async def _probe(self, oven: Oven, now: OvenReading, heatup: dict[str, Any]) -> None:
        assert now.probe_f is not None and now.probe_target_f
        target = now.probe_target_f
        if now.probe_f >= target and not heatup["probe_done_at"]:
            column, text = "probe_done_at", f"The probe's reached {target}°F."
        elif now.probe_f >= target - PROBE_NEAR_F and not heatup["probe_near_at"]:
            column, text = (
                "probe_near_at",
                f"The probe's at {now.probe_f}°F; the target is {target}°F.",
            )
        else:
            return
        if column == "probe_done_at" and not heatup["probe_near_at"]:
            self.db.execute(
                "UPDATE oven_heatups SET probe_near_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), heatup["id"]),
            )
        self.db.execute(
            f"UPDATE oven_heatups SET {column} = ? WHERE id = ?",
            (to_utc_iso(clock.now()), heatup["id"]),
        )
        for member in self._cooks(oven, heatup):
            await self.services.outbox.send(
                member, text, priority=Priority.URGENT, kind="oven",
                dedupe_key=f"oven-{column}-{heatup['id']}-{member.id}",
            )  # fmt: skip

    def _cooks(self, oven: Oven, heatup: dict[str, Any]) -> list[Member]:
        """Whoever's cooking with this oven: who started it through Themi, else everyone."""
        if heatup["member_id"] is not None:
            return [self.services.store.get_member(int(heatup["member_id"]))]
        return self.services.store.list_members()

    # ----- left on ------------------------------------------------------------------------

    async def left_on(self) -> int:
        """Scheduler job: an oven still on when the first person's quiet hours begin, or 30
        minutes after a cook session ended, is told to everyone, once per heat-up."""
        told = 0
        for oven in self.watcher.ovens():
            heatup = self.open_heatup(oven)
            last = self.watcher.last(oven)
            if heatup is None or last is None or not last.on:
                continue
            if heatup["warned_at"] or heatup["fine_at"]:
                continue
            started = datetime.fromisoformat(heatup["started_at"])
            if not (self._bedtime_since(started) or self._session_ended_since(started)):
                continue
            await self._warn(oven, last, heatup)
            told += 1
        return told

    def _bedtime_since(self, started: datetime) -> bool:
        family = self.services.store.get_family()
        zone = family.timezone if family else "UTC"
        now = clock.now()
        for member in self.services.store.list_members():
            if in_quiet_hours(member, now, zone) and quiet_hours_start(member, now, zone) > started:
                return True
        return False

    def _session_ended_since(self, started: datetime) -> bool:
        ended = self.db.scalar(
            "SELECT MAX(ended_at) FROM cooking_sessions WHERE ended_at IS NOT NULL "
            "AND ended_at >= ?",
            (to_utc_iso(started),),
        )
        return bool(ended) and clock.now() - datetime.fromisoformat(str(ended)) >= LEFT_ON_AFTER

    async def _warn(self, oven: Oven, last: OvenReading, heatup: dict[str, Any]) -> None:
        self.db.execute(
            "UPDATE oven_heatups SET warned_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), heatup["id"]),
        )
        tap = {"heatup": heatup["id"], "oven": oven.cavity}
        buttons = [
            Button("Turn it off", BUTTON, {**tap, "do": "off"}),
            Button("It's fine", BUTTON, {**tap, "do": "fine"}),
        ]
        text = f"The {oven.name} is still on ({ov.state_words(last)})."
        for member in self.services.store.list_members():
            await self.services.outbox.send(
                member, text, priority=Priority.URGENT, buttons=buttons, kind="oven",
                dedupe_key=f"oven-left-on-{heatup['id']}-{member.id}",
            )  # fmt: skip

    async def on_button(self, event: Any) -> None:
        payload = event.button.payload
        member = self.services.store.get_member(event.member.id)
        if str(payload.get("do", "")).endswith("_session"):  # OV6: after Stop or Finish
            await self._session_button(event, member, payload)
            return
        oven = self.oven(str(payload.get("oven", "")))
        if oven is None:
            return
        if payload.get("do") == "off":
            said = await self.off(member, oven)
            result = said.words
        else:
            self.db.execute(
                "UPDATE oven_heatups SET fine_at = ? WHERE id = ? AND fine_at IS NULL",
                (to_utc_iso(clock.now()), int(payload.get("heatup") or 0)),
            )
            result = f"Okay, leaving the {oven.name} on."
        if event.button.message_id is not None:
            await self.services.outbox.edit(member, event.button.message_id, result)
        else:
            await self.services.outbox.send(member, result, priority=Priority.REPLY, kind="oven")

    async def _session_button(self, event: Any, member: Member, payload: dict[str, Any]) -> None:
        from themi_home import cooking_oven

        cooking = self.services.maybe(keys.cooking)
        session = cooking.get(int(payload.get("session") or 0)) if cooking is not None else None
        if cooking is None or session is None:
            return
        off = payload.get("do") == "off_session"
        said = await cooking_oven.answer_off(cooking, member, session, off)
        result = said or "That's been answered already."
        if event.button.message_id is not None:
            await self.services.outbox.edit(member, event.button.message_id, result)

    async def on_lost(self, why: str) -> None:
        for member in self.services.store.list_members():
            if member.is_admin:
                await self.services.outbox.send(
                    member,
                    "SmartHQ stopped accepting Themi's sign-in, so Themi can't see or turn off "
                    "the oven. Sign in again on the website's Accounts page.",
                    priority=Priority.NORMAL,
                    kind="oven",
                    dedupe_key="oven-sign-in-lost",
                )


def _minutes(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours, rest = divmod(minutes, 60)
    return f"{hours} hour{'s' if hours != 1 else ''}" + (f" {rest} minutes" if rest else "")
