"""NY4: the grown-ups' side of New Year's Eve (Themi New Year Plan): when the children's ball
drops, holding it, and sending it down.

It's kept in the grown-ups' own chats: the real time, a hold and anything said about them are
never on the wall or in its talk sheet (`OffTheWall`). Every change goes through the trust tiers
under one category, and can be undone; sending it down, until it lands.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.channels.events import InboundEvent
from themi.channels.outbox import Button, Priority
from themi.core.tools import Proposal, ToolAsks, ToolContext, ToolFailed, staged_tool
from themi.core.wording import and_list
from themi.localtime import time_words, to_utc_iso
from themi_home import keys
from themi_home.new_year_drop import CHILDREN, OPENS_BEFORE, Drop, Word, midnight, state
from themi_home.off_the_wall import OffTheWall

if TYPE_CHECKING:
    from themi_home.new_year import NewYear

CATEGORY = EXECUTOR = "new_year_side"
WORD_KIND = "new_year_word"
BUTTON = "new_year"
TELL = timedelta(minutes=10)  # before it lands
TELL_BEFORE = timedelta(minutes=5)  # and at least this long before it starts down
HOLD = 10  # minutes, unless they say
LONGEST_HOLD = 180
NOT_NOW = "That's for New Year's Eve, December 31."
NONE_SET = "There's no early ball drop tonight."
COMING_DOWN = "It's on its way down already."
NEAR_MIDNIGHT = "That's too near midnight, when the ball drops anyway."
GONE_BY = "That's gone by already. Give me a later time, or tell me to send it down."
ASKS = ("new-year-ask:", "new-year-tell:")  # how the keys of the messages with an answer start
MINUTES = {1: "One minute", 2: "Two minutes", 5: "Five minutes", 10: "Ten minutes"}
STILL_GOING = "The fireworks are still going. Ask me again once they're done."
NIGHT = ("held_at", "held_from", "sent_at", "lands_at", "off_at", "said_by", "told_at",
         "lands_from", "landed_first", "again")  # fmt: skip
SETTINGS = ("early_drop", "drops_at")


def _when(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def _minutes(n: int) -> str:
    return MINUTES.get(n, f"{n} minutes" if n != 1 else "1 minute")


class NewYearSide:
    """`NewYear.side`."""

    def __init__(self, new_year: NewYear) -> None:
        self.new_year = new_year
        self.services = new_year.services
        self.store = new_year.services.store
        self.db = new_year.services.store.db
        self.private = OffTheWall(self.services, "new_year_private", (WORD_KIND, "new_year_asked"))

    def install(self) -> None:
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        self.services.outbox.refreshers[WORD_KIND] = self._still_so
        self.private.install()

    def grown_ups(self) -> list[Member]:
        return self.store.list_members()

    # ----- the night's row ------------------------------------------------------------------

    def year(self) -> int:
        """The night's, or this year's on any other day."""
        return self.new_year.year() or self.new_year.today().year

    def row(self) -> dict[str, Any]:
        found = self.db.one("SELECT * FROM new_year_nights WHERE year = ?", (self.year(),))
        return found or {}

    def _set(self, **columns: Any) -> None:
        self.db.execute("INSERT OR IGNORE INTO new_year_nights (year) VALUES (?)", (self.year(),))
        sets = ", ".join(f"{c} = ?" for c in columns)
        self.db.execute(
            f"UPDATE new_year_nights SET {sets} WHERE year = ?", (*columns.values(), self.year())
        )

    def close_morning(self) -> None:
        """NY6: Close on New Year's morning."""
        self._set(closed_at=to_utc_iso(clock.now()))

    def word(self) -> Word:
        row = self.row()
        held = row.get("held_at") if row.get("held_from") == self._set_for() else None
        return Word(_when(held), _when(row.get("lands_at")), bool(row.get("off_at")))

    def _set_for(self) -> str:
        return self.new_year.settings().drops_at

    def drop(self) -> Drop | None:
        """Tonight's children's one, as it stands."""
        return next((d for d in self.new_year.drops() if d.kind == CHILDREN), None)

    def clock_hides_from(self) -> datetime | None:
        """NY5: an hour before the time that's set, or before it landed if that was sooner;
        None on a night it isn't hidden. A drop that was let go still was one."""
        settings, year = self.new_year.settings(), self.new_year.year()
        word = self.word()
        if year is None or not settings.early_drop or not settings.hide_clock or word.off:
            return None
        moment = self._on_the_eve(settings.drops_at)
        if self._too_late(moment):
            return None
        first = _when(self.row().get("landed_first"))  # a second one doesn't bring it back
        return min(moment, word.lands or moment, first or moment) - timedelta(hours=1)

    def _on_the_eve(self, at: str) -> datetime:
        return datetime.combine(date(self.year(), 12, 31), time.fromisoformat(at),
                                self.new_year.zone())  # fmt: skip

    # ----- what can be said, and what it does -------------------------------------------------

    def cannot(self, op: str, minutes: int = HOLD, at: str = "") -> str:
        """Why that can't be said now, or nothing."""
        now, drop = clock.now(), self.drop()
        phase = state(drop, now).phase if drop else ""
        if op == "undo":
            row = self.row()
            if not row.get("before"):
                return "There's nothing to take back."
            lands = _when(row.get("lands_at"))
            return "It's down already." if lands is not None and now >= lands else ""
        if op == "set" and phase == "landed":
            return STILL_GOING
        if phase == "landed" or (phase == "over" and op != "set"):
            return "It's down already."
        if op == "set":
            return COMING_DOWN if phase == "falling" else self._cannot_be(at)
        if not self._is_the_eve():
            return NOT_NOW
        if drop is None or phase == "gone":
            return NONE_SET
        if phase == "falling":
            return COMING_DOWN
        if op == "hold" and self._too_late(self._held_to(drop, minutes)):
            return "That would run into midnight. I can hold it for less, or send it down."
        return ""

    def _is_the_eve(self) -> bool:
        return self.new_year.year() is not None and self.new_year.today().month == 12

    def _cannot_be(self, at: str) -> str:
        moment = self._on_the_eve(at)
        if time.fromisoformat(at) == time(0) or self._too_late(moment):
            return NEAR_MIDNIGHT
        return GONE_BY if moment <= clock.now() else ""

    def _too_late(self, lands: datetime) -> bool:
        """It would still be coming down, or waiting to, when midnight's opens."""
        plan = self.new_year.settings().plan()
        ours = midnight(self.year(), self.new_year.zone()) - plan.fall
        return lands - plan.fall >= (ours - OPENS_BEFORE if plan.midnight else ours)

    def _held_to(self, drop: Drop, minutes: int) -> datetime:
        lands = drop.lands(clock.now()) + timedelta(minutes=minutes)
        return lands.replace(second=0, microsecond=0)

    def _would(self, op: str, minutes: int = HOLD, at: str = "") -> dict[str, Any]:
        """The night's columns and the settings (`settings`) as that would make them."""
        if op == "undo":
            return {**json.loads(self.row()["before"]), "asked_for": None}
        if op == "hold":
            drop = self.drop()
            assert drop is not None
            held = to_utc_iso(self._held_to(drop, minutes))
            return {"held_at": held, "held_from": self._set_for()}
        if op == "send_down":
            now, fall = clock.now(), self.new_year.settings().plan().fall
            return {"sent_at": to_utc_iso(now), "lands_at": to_utc_iso(now + fall),
                    "lands_from": self._set_for()}  # fmt: skip
        if op == "call_off":
            return {"off_at": to_utc_iso(clock.now())}
        return {
            **dict.fromkeys(("held_at", "held_from", "off_at", "told_at", "asked_for")),
            **self._another(),
            "settings": {"early_drop": True, "drops_at": at},
        }

    def _another(self) -> dict[str, Any]:
        """The columns as they are for a drop after one that has landed tonight, if one has."""
        row = self.row()
        lands = row.get("lands_at")
        if lands is None:
            return {}
        return {
            **dict.fromkeys(("sent_at", "lands_at", "lands_from")),
            "landed_first": row.get("landed_first") or lands,
            "again": int(row.get("again") or 0) + 1,
        }

    def _set_again(self) -> bool:
        """Another time, still to come, set on the page since tonight's landed."""
        was, at = self.row().get("lands_from"), self._set_for()
        return was is not None and was != at and not self._cannot_be(at)

    def would_say(self, op: str, minutes: int = HOLD, at: str = "") -> str:
        """What Themi says once that's done."""
        would = self._would(op, minutes, at)
        chosen = {**self.new_year.settings().model_dump(), **would.pop("settings", {})}
        settings = type(self.new_year.settings())(**chosen)
        row = {**self.row(), **would}
        held = row.get("held_at") if row.get("held_from") == settings.drops_at else None
        word = Word(_when(held), _when(row.get("lands_at")), bool(row.get("off_at")))
        found = self.new_year.drops(settings.plan(), word)
        drop = next((d for d in found if d.kind == CHILDREN), None)
        if op == "undo" and word.lands is not None and word.lands <= clock.now():
            return "Taken back. The early ball doesn't drop again tonight."
        if op == "call_off" or (drop is None and self._is_the_eve()):
            taken = "Taken back." if op == "undo" else "Called off."
            still = " The one at midnight still does." if settings.midnight_drop else ""
            return f"{taken} The early ball doesn't drop tonight.{still}"
        if drop is None:  # another day: only the time is said
            when = f"at {time_words(time.fromisoformat(settings.drops_at))} on December 31"
            return f"Taken back. {self._ball()} drops {when}." if op == "undo" else (
                f"Yes. {self._ball()} drops on the wall {when}."
            )  # fmt: skip
        at_time = self.new_year.at(drop.lands(clock.now()))
        city = drop.city(clock.now())
        if op == "send_down":
            return f"Down it comes. It lands at {at_time}."
        if op == "hold":
            wall = f"midnight in {city.name}" if city else "our own midnight"
            return f"Held. It drops at {at_time} now, and the wall says it's {wall}."
        whose = f" That's midnight in {city.name}." if city else ""
        if op == "undo":
            return f"Taken back. It drops at {at_time}.{whose}"
        hour = self.new_year.at(drop.at - timedelta(hours=1))
        hides = f" The wall's clock hides from {hour}." if settings.hide_clock else ""
        return f"Yes. {self._ball()} drops on the wall at {at_time}.{whose}{hides}"

    def _ball(self) -> str:
        """ "June's ball", "The children's ball"."""
        names = self.new_year.children_here()
        return f"{and_list(names)}'s ball" if names else "The children's ball"

    def change(self, op: str, by: Member, minutes: int = HOLD, at: str = "") -> str:
        if why := self.cannot(op, minutes, at):
            return why
        said, would = self.would_say(op, minutes, at), self._would(op, minutes, at)
        row, settings = self.row(), self.new_year.settings()
        chosen = would.pop("settings", {})
        before = {c: row.get(c) for c in NIGHT}
        if chosen:
            before["settings"] = {name: getattr(settings, name) for name in SETTINGS}
        for name, value in chosen.items():
            self.store.set_household_value("new_year", name, value)
        self._set(**{"said_by": by.id, **would,
                     "before": None if op == "undo" else json.dumps(before)})  # fmt: skip
        return said

    # ----- the trust tiers ----------------------------------------------------------------

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        op = str(payload["op"])
        why = self.cannot(op, int(payload.get("minutes", HOLD)), str(payload.get("at", "")))
        if why:
            return why
        said = self.change(
            op, ctx.member, int(payload.get("minutes", HOLD)), str(payload.get("at", ""))
        )
        await self._tell_the_others(op, ctx.member)
        return said

    async def asked(self, member: Member, op: str) -> str:
        """A tap: their own yes. What to say of it."""
        outcome = await self.services.autonomy.stage(
            CATEGORY, member, OPS[op], {"op": op}, EXECUTOR, interactive=True, requested=True
        )
        return outcome.message

    # ----- the messages -------------------------------------------------------------------

    def _key(self, what: str, lands: datetime, member: Member) -> str:
        """Asked again for the same time after an undo, it's a message of its own."""
        return f"new-year-{what}:{to_utc_iso(lands)}:{clock.now().timestamp():.0f}:{member.id}"

    async def watch(self) -> None:
        """The job, every few seconds on the night: ten minutes to go, and the ball waiting.
        Each is sent once for the time it's about."""
        if not self._is_the_eve():
            return
        now, drop = clock.now(), self.drop()
        if drop is None:
            return
        here, row = state(drop, now), self.row()
        if here.phase in ("falling", "landed"):
            if row.get("lands_at") is None:  # by the clock: nothing set from now on moves it
                self._set(lands_at=to_utc_iso(drop.at), lands_from=self._set_for())
            return
        if here.phase == "over" and self._set_again():
            self._set(**dict.fromkeys(("held_at", "held_from", "told_at", "asked_for", "before")),
                      **self._another())  # fmt: skip
            return
        if here.phase == "waiting" and row.get("asked_for") != to_utc_iso(drop.at):
            self._set(asked_for=to_utc_iso(drop.at), told_at=row.get("told_at") or to_utc_iso(now))
            to_go = _minutes(round(drop.fall / timedelta(minutes=1)))
            text = f"{to_go} to go. The ball's waiting at the top until {self._one()} sends it."
            assert drop.lets_go is not None
            await self._send(
                "ask", text, drop, drop.lets_go, [("Send it down", "send_down"),
                                                  (f"Hold {HOLD} min", "hold")],
            )  # fmt: skip
        soon = min(drop.at - TELL, drop.starts - TELL_BEFORE)
        if here.phase == "before" and now >= soon and not row.get("told_at"):
            self._set(told_at=to_utc_iso(now))
            left = _minutes(max(round(here.left / timedelta(minutes=1)), 1))
            ball = self._ball().replace("The ", "the ", 1)
            text = f"{left} to {ball} drop. If you need longer, I can hold it."
            await self._send(
                "tell", text, drop, drop.starts, [(f"Hold {HOLD} min", "hold"),
                                                  ("Leave it", "leave")],
            )  # fmt: skip

    def _one(self) -> str:
        return "one of you" if len(self.grown_ups()) > 1 else "you"

    async def _send(
        self, what: str, text: str, drop: Drop, until: datetime, answers: list[tuple[str, str]]
    ) -> None:
        if what == "ask" and self._one() == "you":
            text = text.replace("you sends", "you send")
        lands = to_utc_iso(drop.at)
        for member in self.grown_ups():
            await self.services.outbox.send(
                member, text, priority=Priority.NORMAL, kind=WORD_KIND,
                buttons=[Button(label, BUTTON, {"op": op, "for": lands}) for label, op in answers],
                dedupe_key=self._key(what, drop.at, member), expires=until,
            )  # fmt: skip

    def _still_so(
        self, member: Member, row: dict[str, Any]
    ) -> str | tuple[str, Sequence[Button]] | None:
        """One that was kept back isn't sent once somebody has answered."""
        key = str(row["dedupe_key"] or "")
        if not key.startswith(ASKS):
            return str(row["text"])
        drop = self.drop()
        waiting = drop is not None and key.split(":", 1)[1].startswith(to_utc_iso(drop.at))
        return str(row["text"]) if waiting else None

    async def _tell_the_others(self, op: str, by: Member) -> None:
        """The first answer decides: the messages that asked say what happened, with no buttons."""
        drop = self.drop()
        at = self.new_year.at(drop.lands(clock.now())) if drop else ""
        said = {
            "hold": f"{by.name} held it. It drops at {at} now.",
            "send_down": f"{by.name} sent it down.",
            "call_off": f"{by.name} called it off.",
            "set": f"{by.name} set it for {at}.",
            "undo": f"{by.name} took that back. It drops at {at}." if at else
                    f"{by.name} took that back.",
        }[op]  # fmt: skip
        for member in self.grown_ups():
            text = said if member.id != by.id else None
            await self._answered(member, text)

    async def _answered(self, member: Member, instead: str | None) -> None:
        """Their open messages lose their buttons (and say `instead`)."""
        found = self.services.outbox.find(kind=WORD_KIND, member_id=member.id, status="sent")
        asked = [r for r in found if str(r["dedupe_key"] or "").startswith(ASKS)]
        for row in asked[-1:]:
            if row["telegram_message_id"] is not None:
                await self.services.outbox.edit(
                    member, row["telegram_message_id"], instead or row["text"], ()
                )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload, member = event.button.payload, event.member
        self.private.keep(member, f"[tapped: {event.button.label}]")
        op, about = str(payload.get("op")), payload.get("for")
        drop = self.drop()
        if op == "leave":
            await self._answered(member, None)
            waits = drop is not None and drop.waits
            said = "I'll ask before it starts down." if waits else "It drops on time, then."
            await self._say(member, said)
            return
        if op not in OPS:
            return
        why = self.cannot(op)
        if not why and about and drop is not None and to_utc_iso(drop.at) != about:
            why = f"That's been answered already: it drops at {self.new_year.at(drop.at)}."
        said = why or await self.asked(member, op)
        undo = [] if why or op == "undo" else [Button("Undo", BUTTON, {"op": "undo"})]
        await self._say(member, said, undo)

    async def _say(self, member: Member, text: str, buttons: Sequence[Button] = ()) -> None:
        await self.services.outbox.send(
            member, text, priority=Priority.REPLY, kind=WORD_KIND, buttons=buttons
        )


# What the tiers and the audit trail say of each
OPS = {
    "set": "Set the children's ball drop",
    "hold": "Hold the children's ball drop",
    "send_down": "Send the children's ball down",
    "call_off": "Call off the children's ball drop",
    "undo": "Take back the last word about the ball drop",
}
THEIRS = {  # the words that ask for each, in what they wrote: else it waits for their yes
    "set": r"\d|\b(?:drop|ball|noon|o'?clock|half|quarter|one|two|three|four|five|six|seven|eight"
    r"|nine|ten|eleven)\b",
    "hold": r"\b(?:hold|wait|late|later|longer|more|yet|still|delay|push|slow|back)\b",
    "send_down": r"\b(?:send|sent|drop|let it|start|go|ready|down|now)\b",
    "call_off": r"\b(?:call|cancel|off|skip|stop|no|not|without|forget)\b",
    "undo": r"\b(?:undo|back|oops|mistake|actually|wrong|not yet|didn'?t)\b",
}


@staged_tool(
    "ball_drop",
    "For the grown-ups, about the children's New Year's Eve ball drop on the wall. action: 'set' "
    "(when it drops, any day: \"can the ball drop at 7 for June?\", with at), 'hold' (tonight it "
    "should wait: \"hold it, still in the bath\", with minutes if they say how many), 'send_down' "
    "(start it now: \"send it down\", \"we're ready\"), 'call_off' (no early drop tonight), 'undo' "
    "(take the last of these back). at: 24-hour HH:MM, for 'set' alone (evening unless they say "
    "otherwise). Themi says what happened itself. When it drops is when_ball_drops.",
    {
        "action": {"type": "string", "enum": ["set", "hold", "send_down", "call_off", "undo"]},
        "at": {"type": "string", "default": ""},
        "minutes": {"type": "integer", "default": HOLD, "minimum": 1, "maximum": LONGEST_HOLD},
    },
)
async def ball_drop(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    side, op = ctx.services.get(keys.new_year).side, str(args["action"])
    if ctx.member.is_child:
        raise ToolFailed("The ball drop's time is for the grown-ups.")
    side.private.keep(ctx.member, ctx.request_text)
    minutes = min(max(int(args.get("minutes") or HOLD), 1), LONGEST_HOLD)
    payload: dict[str, Any] = {"op": op}
    at = ""
    if op == "set":
        at = _at(str(args.get("at") or ""))
        payload["at"] = at
    if op == "hold":
        payload["minutes"] = minutes
    if why := side.cannot(op, minutes, at):
        raise ToolFailed(why, reply=why)
    asked = re.search(THEIRS[op], ctx.request_text, re.IGNORECASE) is not None
    return Proposal(
        CATEGORY, OPS[op], EXECUTOR, payload, requested=asked,
        said=side.would_say(op, minutes, at),
    )  # fmt: skip


def _at(text: str) -> str:
    try:
        return f"{time.fromisoformat(text.strip().zfill(5)):%H:%M}"
    except ValueError as exc:
        raise ToolAsks("The time is missing.", "What time should the ball drop?") from exc
