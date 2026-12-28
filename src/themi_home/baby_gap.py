"""KB17: a message when it's been a long time since a dirty diaper: how long is a setting on
the Baby settings, 48 hours to begin with, 0 for never. Once for each gap, to both of her
guardians, by day; either one's answer settles it for both. It says only what's logged: no
cause, no advice, no alarm.

Hours away aren't counted. Nothing goes while she's away, when nothing at all was logged for a
day (they've stopped logging, not she), or before a first dirty diaper is ever logged.

Energy: none (`baby_gap`, "neither"). It says nothing about a parent, and waits like any other
normal message."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import Child, Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.localtime import to_utc_iso
from themi_home.baby import BabyLogs, BabySettings, ChildLog
from themi_home.baby_away import hours_in, spans
from themi_home.baby_stats import wall_time

KIND = "baby_gap"  # the outbox kind and the buttons' kind
STILL_LOGGING = timedelta(hours=24)
WHEN_TEXT = 'About when was it? Or tell me the time, like "dirty diaper at 4pm".'
WHENS = ((0, "Just now"), (1, "1 hour ago"), (3, "3 hours ago"), (6, "6 hours ago"),
         (12, "12 hours ago"))  # fmt: skip


def about(child_id: int, since: str) -> str:
    """What the messages about one gap share (the outbox's dedupe key)."""
    return f"dirty-gap:{child_id}:{since}"


class DirtyGaps:
    def __init__(self, logs: BabyLogs) -> None:
        self.logs = logs
        self.services = logs.services
        self.store = logs.store
        self.db = logs.db
        self.services.outbox.refreshers[KIND] = self._as_it_stands

    # ----- the gap --------------------------------------------------------------------

    def long_gap(self, child_id: int, now: datetime) -> ChildLog | None:
        """The last dirty diaper, when it's been too long since; None when there's nothing
        to say."""
        hours = self.store.household(BabySettings).dirty_gap_hours
        latest = self.logs.last(child_id, before=now)
        if not hours or latest is None or now - latest.at > STILL_LOGGING:
            return None
        dirty = self.logs.last_dirty(child_id, now)
        if dirty is None or self.logs.away(child_id, now) is not None:
            return None
        if not self.logs.children.with_us(child_id, now):  # HH19
            return None
        gap = now - dirty.at - self._away(child_id, dirty.at, now)
        return dirty if gap >= timedelta(hours=hours) else None

    def _away(self, child_id: int, start: datetime, end: datetime) -> timedelta:
        return hours_in(spans(self.logs, child_id, start, end), start, end)

    def text(self, child: Child, dirty: ChildLog, now: datetime) -> str:
        """'No dirty diaper logged for Allie since Saturday at 1:40 pm.'"""
        local = dirty.at.astimezone(self.logs.tz())
        today = now.astimezone(self.logs.tz()).date()
        day = f"{local:%A}" if (today - local.date()).days < 7 else f"{local:%B} {local.day}"
        when = f"{day} at {wall_time(dirty.at, self.logs.tz())}"
        if dirty.kind == "home":  # KB13: they said there was one while she was away
            when = child.spoken(f"she came home {when}")
        line = f"No dirty diaper logged for {child.called} since {when}"
        if self._away(child.id, dirty.at, now):
            line += child.spoken(", not counting her time away")
        return f"{line}."

    # ----- telling them ----------------------------------------------------------------

    async def tell_due(self) -> None:
        """The periodic job: each long gap, once. Never at night: it's looked at again in the
        morning, and quiet hours hold it for whoever's still asleep."""
        now = clock.now()
        if self.logs.is_night():
            return
        for child in self.logs.babies():
            dirty = self.long_gap(child.id, now)
            if dirty is None or self._told(child.id, since := to_utc_iso(dirty.at)):
                continue
            self.db.execute(
                "INSERT INTO child_dirty_gaps (child_id, since, told_at) VALUES (?, ?, ?)",
                (child.id, since, to_utc_iso(now)),
            )
            await self.services.outbox.send_about(
                child.id,
                self.text(child, dirty, now),
                priority=Priority.NORMAL,
                kind=KIND,
                buttons=self._buttons(child.id, since),
                dedupe_key=about(child.id, since),
            )

    def _told(self, child_id: int, since: str) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM child_dirty_gaps WHERE child_id = ? AND since = ?", (child_id, since)
        )

    def _buttons(self, child_id: int, since: str) -> list[Button]:
        gap = {"child": child_id, "since": since}
        return [
            Button("There was one", KIND, {**gap, "answer": "one"}),
            Button("Got it", KIND, {**gap, "answer": "got"}),
        ]

    def _as_it_stands(self, member: Member, row: dict[str, Any]) -> tuple[str, list[Button]] | None:
        """One that waited: only if it's still so, and nobody has answered."""
        _, child, since = str(row["dedupe_key"]).split(":", 2)
        child_id, now = int(child), clock.now()
        told, dirty = self._told(child_id, since), self.long_gap(child_id, now)
        if told is None or told["settled_at"] or dirty is None or to_utc_iso(dirty.at) != since:
            return None
        text = self.text(self.store.get_child(child_id), dirty, now)
        return text, self._buttons(child_id, since)

    # ----- their answer ----------------------------------------------------------------

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload: dict[str, Any] = event.button.payload
        member, number = event.member, event.button.message_id
        child_id, since, answer = int(payload["child"]), str(payload["since"]), payload["answer"]
        if not self.logs.children.can_act_for(member.id, child_id):
            await self.services.outbox.send(
                member, "That button isn't yours to use.", priority=Priority.REPLY
            )
            return
        if answer == "one":
            gap = {"child": child_id, "since": since, "answer": "when"}
            whens = [Button(words, KIND, {**gap, "hours": hours}) for hours, words in WHENS]
            await self._say(member, number, WHEN_TEXT, whens)
            return
        if answer == "when":
            at = clock.now() - timedelta(hours=int(payload["hours"]))
            entry = self.logs.log(child_id, "diaper", {"diaper": "dirty"}, at=at, by=member)
            line = await self._settle(child_id, since, f"{member.called} logged one.", number)
            await self._say(member, number, f"{line} There was one.".strip())
            await self.logs.say_logged(member, entry)
            return
        line = await self._settle(child_id, since, f"{member.called} has seen this.", number)
        await self._say(member, number, f"{line} Got it.".strip())

    async def _say(
        self, member: Member, number: int | None, text: str, buttons: list[Button] | None = None
    ) -> None:
        """In the message's place, or as a new one where it can't be changed."""
        outbox, buttons = self.services.outbox, buttons or []
        if number is None or not await outbox.edit(member, number, text, buttons):
            await outbox.send(member, text, priority=Priority.REPLY, kind=KIND, buttons=buttons)

    async def _settle(self, child_id: int, since: str, words: str, number: int | None) -> str:
        """For both: the other's message stops asking and says who answered, and one still
        waiting never goes. Returns what the message said."""
        gap = about(child_id, since)
        said = next((str(row["text"]) for row in self.services.outbox.find(about=gap)), "")
        self.db.execute(
            "UPDATE child_dirty_gaps SET settled_at = ? WHERE child_id = ? AND since = ? "
            "AND settled_at IS NULL",
            (to_utc_iso(clock.now()), child_id, since),
        )
        await self.services.outbox.settle(gap, f"{said} {words}".strip(), but=number)
        return said
