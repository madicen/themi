"""SN3: the grown-ups' side of Christmas Eve (Themi Santa Plan): who does what, whether he
should wait, and the word that he's been.

It's kept in the grown-ups' own chats. Jobs are this module's rows and never tasks, and nothing
here is on the wall, in its talk sheet (`left_out`), in anyone's column or in a log. Every
change goes through the trust tiers under one category, and can be undone.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.ai.router import current_reply
from themi.autonomy import ExecutionContext
from themi.channels.events import InboundEvent
from themi.channels.outbox import Button, Priority
from themi.channels.surfaces import on_a_shared_screen
from themi.core.tools import (
    Proposal,
    ToolAsks,
    ToolContext,
    ToolFailed,
    in_their_words,
    staged_tool,
    tool,
)
from themi.core.wording import and_list
from themi.localtime import to_utc_iso
from themi.standard.lists import name_key
from themi_home import keys
from themi_home.santa_route import Word

if TYPE_CHECKING:
    from themi.accounts.models import LoggedMessage
    from themi_home.santa import Santa

CATEGORY = EXECUTOR = "santa_side"
SIDE_KIND = "santa_side"
WORD_KIND = "santa_word"
PARCELS_KIND = "parcels"  # the Parcels module's own messages
BUTTON = "santa"
EVENING = time(19)
ASK_FOR = timedelta(hours=1)  # after his time, it's too late in the night to ask
IN_CHAT = "I've answered in your chat."
ASKED = "He's nearly here. Shall he come?"
NOT_NOW = "That's for Christmas Eve."
NO_JOBS_NOW = "Santa's jobs are kept from December 1 to 25."
CHANGED = "Santa's side of the night is up to date."  # what the audit trail says of a job
MAX_JOB = 120
ARTICLE = re.compile(r"^(?:the|an?) ", re.IGNORECASE)  # a job may gain one
SHOWN = 8  # jobs with a button


@dataclass(frozen=True)
class Job:
    id: int
    what: str
    member_id: int | None
    done: bool


def _when(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def _low(text: str) -> str:
    return text[:1].lower() + text[1:] if text[1:2].islower() or text[1:2] == " " else text


class SantaSide:
    """`Santa.side`."""

    def __init__(self, santa: Santa) -> None:
        self.santa = santa
        self.services = santa.services
        self.store = santa.services.store
        self.db = santa.services.store.db
        # SN6 (`SantaChildren`): the child who's in on it, by name, for the one asking; a tap
        # on a choice for a child; and that choice, made
        self.lets_in: Callable[[str, Member], Member | None] | None = None
        self.on_child: Callable[[Member, dict[str, Any]], Awaitable[str]] | None = None
        self.child_change: Callable[[Member, int, str], str] | None = None
        self._turns: set[int] = set()  # replies being written that used a private tool

    def install(self) -> None:
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        self.services.outbox.refreshers[SIDE_KIND] = self._as_it_stands
        self.services.outbox.sent_listeners.append(self._sent)

    def grown_ups(self) -> list[Member]:
        return self.store.list_members()

    def year(self) -> int:
        return self.santa.today().year

    # ----- the night ----------------------------------------------------------------------

    def row(self) -> dict[str, Any]:
        found = self.db.one("SELECT * FROM santa_nights WHERE year = ?", (self.year(),))
        return found or {}

    def _set(self, **columns: Any) -> None:
        self.db.execute("INSERT OR IGNORE INTO santa_nights (year) VALUES (?)", (self.year(),))
        sets = ", ".join(f"{c} = ?" for c in columns)
        self.db.execute(
            f"UPDATE santa_nights SET {sets} WHERE year = ?", (*columns.values(), self.year())
        )

    def word(self) -> Word:
        return self._word(self.row())

    def _word(self, row: Mapping[str, Any]) -> Word:
        return Word(
            self.santa.settings().wait_for_word,
            _when(row.get("held_at")),
            _when(row.get("sent_at")),
            _when(row.get("been_at")),
        )

    def cannot(self, op: str) -> str:
        """Why that can't be said now, or nothing."""
        if not self.santa.is_on():
            return NOT_NOW
        row, now = self.row(), clock.now()
        night = self.santa.night(now)
        if op == "undo":
            return "" if row.get("before") else "There's nothing to take back."
        if row.get("been_at"):
            return f"He's been already, around {self._came()}."
        if op == "hold":
            if night.been is not None:
                return f"He's been already, around {self._came()}."
            if night.stays == night.home and night.here_since(now):
                return "He's at our house already."
            if row.get("held_at") and not row.get("sent_at"):
                return f"He's waiting already, {self._over()}."
        if op == "send_on" and row.get("sent_at"):
            return f"He's been sent on already. He's due at ours around {self._due()}."
        return ""

    def _would(self, op: str, by: Member) -> tuple[dict[str, Any], str]:
        """What saying that changes, and what Themi says of it."""
        row, now = self.row(), to_utc_iso(clock.now())
        said = ("held_at", "held_by", "sent_at", "sent_by", "been_at", "been_by")
        if op == "undo":
            to = {**json.loads(row["before"]), "before": None}
            return to, f"Taken back. {self._as_it_is({**row, **to})}"
        to = {"before": json.dumps({c: row.get(c) for c in said})}
        if op == "hold":
            to |= {"held_at": now, "held_by": by.id, "sent_at": None, "sent_by": None}
            return to, f"He'll wait, {self._over()}, till one of you sends him on."
        if op == "send_on":
            to |= {"sent_at": now, "sent_by": by.id}
            return to, self._as_it_is({**row, **to})
        to |= {"been_at": now, "been_by": by.id, "closed_at": None}
        words = self._as_it_is({**row, **to})
        return to, f"{words} The wall can say so in the morning."

    def would_say(self, op: str, by: Member) -> str:
        return self._would(op, by)[1]

    def _change(self, op: str, by: Member) -> str:
        why = self.cannot(op)
        if why:
            return why
        to, said = self._would(op, by)
        self._set(**to)
        return said

    def close_morning(self) -> None:
        """SN4: Close on Christmas morning's view, for every frame."""
        self._set(closed_at=to_utc_iso(clock.now()))

    def _over(self) -> str:
        night = self.santa.night()
        return f"circling {night.visits[night.home - 1].name}"

    def _due(self) -> str:
        night = self.santa.night()
        return self.santa.at(night.visits[night.home].at)

    def _came(self) -> str:
        night = self.santa.night()
        return self.santa.at(night.been or night.visits[night.home].at)

    def _as_it_is(self, row: Mapping[str, Any]) -> str:
        """Where his night stands with that said."""
        word = self._word(row)
        night = self.santa.night(word=word)
        due = self.santa.at(night.visits[night.home].at)
        last = night.visits[night.home - 1].name
        if word.been_at is not None:
            return f"He's been, around {self.santa.at(night.been or night.visits[night.home].at)}."
        if word.sent_at is not None and night.waited:
            return f"He's on his way from {last}. He'll be at ours around {due}."
        if word.sent_at is not None:
            return f"He'll come at his usual time, around {due}."
        if word.held_at is not None:
            return f"He's waiting, circling {last}, till one of you sends him on."
        return f"He's due at ours around {due}."

    # ----- his jobs -----------------------------------------------------------------------

    def jobs(self) -> list[Job]:
        """This December's, done ones last; none outside December 1 to 25."""
        if not self.in_december():
            return []
        rows = self.db.query(
            "SELECT * FROM santa_jobs WHERE year = ? AND removed_at IS NULL "
            "ORDER BY done_at IS NOT NULL, id",
            (self.year(),),
        )
        return [Job(r["id"], r["what"], r["member_id"], bool(r["done_at"])) for r in rows]

    def in_december(self) -> bool:
        day = self.santa.today()
        return day.month == 12 and day.day <= 25

    def find(self, words: str) -> list[Job]:
        """The jobs those words could mean: that very one, else every word of theirs in it,
        else any."""
        wanted = [w for w in name_key(words).split() if len(w) > 2]
        found = self.jobs()
        for fits in (
            lambda j: name_key(j.what) == name_key(words),
            lambda j: bool(wanted) and all(w in name_key(j.what).split() for w in wanted),
            lambda j: any(w in name_key(j.what).split() for w in wanted),
        ):
            if some := [j for j in found if fits(j)]:
                return some
        return []

    def removed(self, words: str) -> list[Job]:
        """The one last taken off that those words fit."""
        rows = self.db.query(
            "SELECT * FROM santa_jobs WHERE year = ? AND removed_at IS NOT NULL "
            "ORDER BY removed_at DESC, id DESC",
            (self.year(),),
        )
        wanted = {w for w in name_key(words).split() if len(w) > 2}
        fit = [r for r in rows if wanted & set(name_key(r["what"]).split())] or rows[:1]
        return [Job(r["id"], r["what"], r["member_id"], bool(r["done_at"])) for r in fit[:1]]

    def may_have(self, name: str, asker: Member) -> Member | None:
        """Who can have a job: a grown-up, by name, or a child of theirs who's in on it."""
        wanted = name.lower()
        found = next((m for m in self.grown_ups() if m.name.lower() == wanted), None)
        if found is None and self.lets_in is not None:
            return self.lets_in(name, asker)
        return found

    def _change_job(self, op: str, by: Member, payload: Mapping[str, Any]) -> None:
        now = to_utc_iso(clock.now())
        if op == "add":
            what = str(payload["what"])
            if any(name_key(j.what) == name_key(what) for j in self.jobs()):
                return  # the same action run twice
            self.db.execute(
                "INSERT INTO santa_jobs (year, what, member_id, made_by, made_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (self.year(), what, payload.get("to"), by.id, now),
            )
            return
        job = int(payload["job"])
        if op == "assign":
            self.db.execute(
                "UPDATE santa_jobs SET member_id = ? WHERE id = ?", (payload.get("to"), job)
            )
        elif op in ("done", "not_done"):
            self.db.execute(
                "UPDATE santa_jobs SET done_at = ? WHERE id = ?",
                (now if op == "done" else None, job),
            )
        else:  # remove, and put back
            self.db.execute(
                "UPDATE santa_jobs SET removed_at = ? WHERE id = ?",
                (now if op == "remove" else None, job),
            )

    def who(self, member_id: int | None) -> str:
        """A grown-up's name; what a child goes by."""
        if not member_id:
            return "nobody yet"
        member = self.store.get_member(member_id)
        return member.called if member.is_child else member.name

    def listed(self) -> str:
        lines = [
            f"• {j.what}: " + ("done" if j.done else self.who(j.member_id)) for j in self.jobs()
        ]
        return "\n".join(lines)

    def said_list(self) -> str:
        if not self.in_december():
            return NO_JOBS_NOW
        return f"On Santa's side:\n{self.listed()}" if self.jobs() else (
            "Nothing's on Santa's side yet. Tell me what he's bringing, or what there is to do."
        )  # fmt: skip

    # ----- the trust tiers ----------------------------------------------------------------

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        op = str(payload["op"])
        if op in NIGHT_OPS:
            return self._change(op, ctx.member)
        if op == "child" and self.child_change is not None:  # SN6
            return self.child_change(ctx.member, int(payload["child"]), str(payload["to"]))
        self._change_job(op, ctx.member, payload)
        await self.refresh()
        return CHANGED

    async def asked(self, member: Member, op: str, summary: str, **payload: Any) -> str:
        """A tap: their own yes. What to say of it."""
        outcome = await self.services.autonomy.stage(
            CATEGORY, member, summary, {"op": op, **payload}, EXECUTOR,
            interactive=True, requested=True,
        )  # fmt: skip
        return outcome.message

    # ----- the messages -------------------------------------------------------------------

    def _key(self, member: Member) -> str:
        return f"santa-jobs:{self.year()}:{member.id}"

    def evening_words(self, member: Member) -> tuple[str, list[Button]]:
        others = [m.name for m in self.grown_ups() if m.id != member.id]
        chats = f"your chat and {and_list(others)}'s" if others else "your chat"
        text = (
            f"Santa's due at ours around {self._due()}. On his side:\n{self.listed()}\n"
            f"This stays in {chats}, off the wall."
        )
        free = [j for j in self.jobs() if not j.done and j.member_id is None][:SHOWN]
        buttons = [
            Button(f"I've got: {j.what}"[:60], BUTTON, {"op": "take", "job": j.id}) for j in free
        ]
        return text, buttons

    async def evening(self) -> None:
        """The job: from 7 pm on the 24th, one message to each grown-up with what's open. None
        when there's nothing."""
        now = clock.now().astimezone(self.santa.zone())
        if (now.month, now.day) != (12, 24) or now.time() < EVENING or self.row().get("told_at"):
            return
        if not any(not j.done for j in self.jobs()):
            return
        self._set(told_at=to_utc_iso(clock.now()))
        ends = datetime.combine(now.date() + timedelta(days=1), time(0), self.santa.zone())
        for member in self.grown_ups():
            text, buttons = self.evening_words(member)
            await self.services.outbox.send(
                member, text, priority=Priority.NORMAL, kind=SIDE_KIND, buttons=buttons,
                dedupe_key=self._key(member), expires=ends,
            )  # fmt: skip

    def _as_it_stands(
        self, member: Member, row: dict[str, Any]
    ) -> str | tuple[str, Sequence[Button]] | None:
        """One held for a while goes as the jobs are now."""
        if row["dedupe_key"] != self._key(member):
            return str(row["text"])
        return self.evening_words(member) if any(not j.done for j in self.jobs()) else None

    async def refresh(self) -> None:
        """A job one takes goes from the other's buttons too."""
        for member in self.grown_ups():
            for row in self.services.outbox.find(key=self._key(member), status="sent"):
                if row["telegram_message_id"] is not None:
                    text, buttons = self.evening_words(member)
                    await self.services.outbox.edit(
                        member, row["telegram_message_id"], text, buttons
                    )

    async def ask(self) -> None:
        """The job: at his time, if nobody has said anything, whether he should come. Once."""
        row = self.row()
        if any(row.get(c) for c in ("asked_at", "held_at", "sent_at", "been_at")):
            return
        if not self.santa.is_on() or not self.santa.settings().wait_for_word:
            return
        night, now = self.santa.night(), clock.now()
        due = night.visits[night.home].at
        if not due <= now < due + ASK_FOR:
            return
        self._set(asked_at=to_utc_iso(now))
        for member in self.grown_ups():
            await self.services.outbox.send(
                member, ASKED, priority=Priority.NORMAL, kind=WORD_KIND,
                buttons=[self._button("Send him on", "send_on"), self._button("Not yet", "hold")],
                dedupe_key=f"santa-word:{self.year()}:{member.id}", expires=due + ASK_FOR,
            )  # fmt: skip

    @staticmethod
    def _button(label: str, op: str) -> Button:
        return Button(label, BUTTON, {"op": op})

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload, member = event.button.payload, event.member
        self.keep_off_the_wall(member, f"[tapped: {event.button.label}]")
        op = str(payload.get("op"))
        if op == "take":
            await self._take(member, int(payload["job"]))
            return
        if op == "child" and self.on_child is not None:  # SN6
            await self._say(member, await self.on_child(member, payload))
            return
        if op not in NIGHT_OPS:
            return
        why = self.cannot(op)
        said = why or await self.asked(member, op, NIGHT_OPS[op])
        after = []
        if not why and op != "undo":
            after = {
                "send_on": [self._button("He's been", "been")],
                "hold": [self._button("Send him on", "send_on")],
            }.get(op, [])
            after.append(self._button("Undo", "undo"))
        elif op == "send_on" and not self.row().get("been_at") and self.santa.is_on():
            after = [self._button("He's been", "been")]
        await self._say(member, said, after)

    async def _take(self, member: Member, job_id: int) -> None:
        job = next((j for j in self.jobs() if j.id == job_id), None)
        if job is None:
            said = "That one's gone from Santa's side."
        elif job.member_id is not None and job.member_id != member.id:
            said = f"{self.who(job.member_id)} has that one already."
        else:
            said = await self.asked(member, "assign", JOB_OPS["assign"], job=job_id, to=member.id)
            if said == CHANGED:
                said = f"Yours: {job.what}."
        await self._say(member, said)

    async def _say(self, member: Member, text: str, buttons: Sequence[Button] = ()) -> None:
        await self.services.outbox.send(
            member, text, priority=Priority.REPLY, kind=WORD_KIND, buttons=buttons
        )

    # ----- off the wall -------------------------------------------------------------------

    def keep_off_the_wall(self, member: Member, text: str) -> None:
        """This turn's lines, theirs and Themi's, are left out of the wall's talk sheet."""
        heard = [m for m in self.store.recent_messages(member.id, 30) if m.direction == "in"]
        same = [m for m in heard if m.text == text] or heard
        if same:
            self._private(member.id, "in", same[-1].id)
        reply = current_reply.get()
        if reply is not None:
            self._turns.add(reply)
            self.services.outbox.own_screen_replies.add(reply)  # CH3: said at the wall or not

    def _private(self, member_id: int, way: str, message_id: int) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO santa_private (member_id, way, message_id) VALUES (?, ?, ?)",
            (member_id, way, message_id),
        )

    def _sent(self, row: dict[str, Any], message_id: int | None) -> None:
        ours = row["kind"] in (SIDE_KIND, WORD_KIND)  # by its id: an edit is logged as one
        if (ours or row["reply_id"] in self._turns) and message_id is not None:
            self._private(row["member_id"], "out", message_id)

    def left_out(self, member: Member, said: Sequence[LoggedMessage]) -> dict[int, str]:
        """For the wall's talk sheet: the lines it leaves out, and what it says instead of one
        said at the wall itself."""
        rows = self.db.query(
            "SELECT way, message_id FROM santa_private WHERE member_id = ?", (member.id,)
        )
        private = {(r["way"], r["message_id"]) for r in rows}
        shops = self._shops()
        out: dict[int, str] = {}
        at_the_wall = False  # whether what they last said was said there
        for m in said:
            names = shops is not None and (
                m.kind == PARCELS_KIND or shops.search(m.text) is not None
            )
            if m.direction == "out":
                if m.kind in (SIDE_KIND, WORD_KIND) or ("out", m.telegram_message_id) in private:
                    out[m.id] = ""
                elif names:  # SN5: what the wall won't name, asked there or not
                    answers = at_the_wall and m.kind != PARCELS_KIND
                    out[m.id] = IN_CHAT if answers else ""
                continue
            at_the_wall = on_a_shared_screen(m.telegram_message_id)
            if ("in", m.id) in private:
                out[m.id] = IN_CHAT if at_the_wall else ""
            elif names:
                out[m.id] = ""
        return out

    def _shops(self) -> re.Pattern[str] | None:
        """SN5: the shops of the parcels Themi knows of, while the wall mustn't name them."""
        parcels = self.services.maybe(keys.deliveries)
        if parcels is None or not self.santa.hides_presents():
            return None
        names = sorted({p.shop for p in parcels.parcels() if p.shop}, key=len, reverse=True)
        either = "|".join(re.escape(n) for n in names) or r"(?!)"
        return re.compile(rf"(?<!\w)(?:{either})(?!\w)", re.IGNORECASE)


NIGHT_OPS = {
    "hold": "Ask Santa to wait",
    "send_on": "Send Santa on",
    "been": "Say Santa's been",
    "undo": "Take back the last word about Santa",
}
# What the tiers and the audit trail say of a job: never what it is
JOB_OPS = {
    "add": "Add a job to Santa's side",
    "assign": "Change who has one of Santa's jobs",
    "done": "Mark one of Santa's jobs done",
    "not_done": "Open one of Santa's jobs again",
    "remove": "Take a job off Santa's side",
}
THEIRS = {  # the words that ask for each, in what they wrote: else it waits for their yes
    "hold": r"\b(?:late|later|wait|hold|yet|still up|awake|slow|delay|circl\w*|longer)\b",
    "send_on": r"\b(?:send|sent|let him|come|ready|asleep|good to go|go ahead)\b",
    "been": r"\b(?:been|came|come and gone|gone|done|finished|visited)\b",
    "undo": r"\b(?:undo|back|oops|mistake|actually|wrong|not yet|hasn'?t|didn'?t)\b",
}


def _side(ctx: ToolContext) -> SantaSide:
    side = ctx.services.get(keys.santa).side
    if ctx.member.is_child:
        raise ToolFailed("Santa's side is for the grown-ups.")
    side.keep_off_the_wall(ctx.member, ctx.request_text)
    return side


def _failed(why: str) -> ToolFailed:
    return ToolFailed(why, reply=why)


@staged_tool(
    "santa_night",
    "For the grown-ups on Christmas Eve, about Santa himself. action: 'hold' (he should wait or "
    'be late: "she\'s still up, can he be late?"), \'send_on\' (he can come now: "send him on", '
    "\"she's asleep\"), 'been' (only when they say he's been, or that everything's out: \"he's "
    "been\"), 'undo' (take the last of these back). Themi says what happened itself. Where he is "
    "now is where_is_santa.",
    {"action": {"type": "string", "enum": ["hold", "send_on", "been", "undo"]}},
)
async def santa_night(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    side, op = _side(ctx), str(args["action"])
    if why := side.cannot(op):
        raise _failed(why)
    asked = re.search(THEIRS[op], ctx.request_text, re.IGNORECASE) is not None
    return Proposal(
        CATEGORY, NIGHT_OPS[op], EXECUTOR, {"op": op}, requested=asked,
        said=side.would_say(op, ctx.member),
    )  # fmt: skip


@staged_tool(
    "santa_job",
    "For the grown-ups, December 1 to 25: a job on Santa's side (presents, stockings, the "
    "cookie), kept off the wall. Never a task, a list item or a note. action: 'add' (what: the "
    "job in a few of their words, with where it is: 'the train set, in the garage'), 'assign' "
    "(who has it), 'done', 'not_done', 'remove', and 'put_back' (one just removed). what: the job, "
    "in their words. who: a name, 'me', or '' for nobody. Themi says what happened itself.",
    {
        "action": {
            "type": "string",
            "enum": ["add", "assign", "done", "not_done", "remove", "put_back"],
        },
        "what": {"type": "string"},
        "who": {"type": "string", "default": ""},
    },
)
async def santa_job(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    side, op = _side(ctx), str(args["action"])
    if not side.in_december():
        raise _failed(NO_JOBS_NOW)
    what = " ".join(str(args["what"]).split()).strip(" .")[:MAX_JOB]
    to = _person(side, ctx.member, str(args.get("who") or ""))
    if op == "add":
        if not what:
            raise ToolAsks("The job is missing.", "What's the job for Santa's side?")
        whose = f"{side.who(to)} has it." if to else "Nobody has it yet."
        return _proposal(
            op, {"what": what, "to": to}, f"On Santa's side: {_low(what)}. {whose}",
            asked=in_their_words(ctx, ARTICLE.sub("", what)),
        )  # fmt: skip
    found = side.removed(what) if op == "put_back" else side.find(what)
    if not found:
        raise _failed("That one isn't on Santa's side.")
    if len(found) > 1:
        names = [j.what for j in found]
        raise ToolAsks(
            f"More than one fits: {'; '.join(names)}.", f"Which one: {' or '.join(names[:4])}?"
        )
    [job] = found
    said = {
        "assign": f"{job.what}: {side.who(to)}.",
        "done": f"Done: {job.what}.",
        "not_done": f"Open again: {job.what}.",
        "remove": f"Off Santa's side: {job.what}.",
        "put_back": f"Back on Santa's side: {job.what}.",
    }[op]
    return _proposal(op, {"job": job.id, "to": to}, said[0].upper() + said[1:], asked=True)


def _proposal(op: str, payload: dict[str, Any], said: str, *, asked: bool) -> Proposal:
    summary = JOB_OPS.get(op, "Put back one of Santa's jobs")
    return Proposal(CATEGORY, summary, EXECUTOR, {"op": op, **payload}, requested=asked, said=said)


def _person(side: SantaSide, member: Member, who: str) -> int | None:
    who = who.strip()
    if not who or who.lower() in ("nobody", "no one", "none"):
        return None
    if who.lower() in ("me", "myself", "i"):
        return member.id
    found = side.may_have(who, member)
    if found is None:
        raise ToolFailed(f"There's no grown-up called {who} here, nor a child who's in on it.")
    return found.id


@tool(
    "santa_jobs",
    "The jobs on Santa's side and who has each, for the grown-ups ('what's left for Santa?', "
    "'who's got the stockings?'). Themi says the list itself.",
    {},
)
async def santa_jobs(ctx: ToolContext, args: dict[str, Any]) -> str:
    said = _side(ctx).said_list()
    ctx.replies.append(said)
    ctx.asked.append(said)
    return said
