"""Think it through (CV5-CV7, Erin's #30): a talk about a problem, not a job.

From the Themi Conversation Mode Plan. Erin asked (2026-10-27, the pacifiers) for "a
conversation with several suggested ideas, where I pick one and then at the end we decide if
it would be helpful to take any action", and for a record of it. A talk:

1. starts with /think, "help me think through…", or a tap on Themi's offer for a
   problem-shaped question (`offer_talk`);
2. understands (at most two short questions), offers three or four options as buttons
   (`talk_options`), takes her pick (`talk_pick`) and settles the details (`talk_note`);
3. ends with a checklist of actions (`talk_actions`, CV6): each ticked one runs through its
   own tool and trust tier, and "talk it over with the partner" sends them the summary;
4. is kept as a record (CV7): the summary, the Talks page, search_journal, and one signal to
   the energy model (the load she took on), under her "talks" switch.

While a talk is open its tools come with every message (`group_sources`) and a line in the
turn's context says its stage (`turn_lines`). Plain requests still work in a talk. A talk with
nothing said for a day is paused; /think or "back to the …" resumes the latest.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core import keys
from themi.core.tools import ToolContext, ToolFailed, ToolGroup, tool
from themi.localtime import to_utc_iso
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import YOUR_DAY
from themi.modules.prompt import PromptFragment

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

PAUSE_AFTER = timedelta(hours=24)
OPTIONS_KIND = "talk_options"  # outbox kinds (Energy: rows below)
ACTIONS_KIND = "talk_actions"
SUMMARY_KIND = "talk_summary"
SHARED_KIND = "talk_shared"
BUTTON_KIND = "talk"
SHARE_ACTION = "share"  # an action that sends the partner the summary
MAX_OPTIONS = 4
MAX_ACTIONS = 6

STARTED_TEXT = "Let's think it through: {topic}."
NONE_OPEN_TEXT = "There's no talk going on. /think and a topic starts one."
ENDED_TEXT = "That's the talk about {topic} kept. It's on your Talks page."
PAUSED_TEXT = "Paused the talk about {topic}. /think picks it back up."
NOTHING_TICKED_TEXT = "Nothing ticked yet: tick what you want, then Do these."
NONE_TEXT = "Nothing done from that talk."
SEEN_TEXT = "Seen."
TALK_LATER_TEXT = "{name} would like to talk it over."
USAGE_TEXT = (
    "/think and a topic starts a talk; /think alone picks up the last one; /think off ends it."
)

# A problem-shaped question: Themi offers a talk instead of a rule (#30's pacifiers).
PROBLEM = re.compile(
    r"\bhow (?:can|could|do|should|might) (?:we|i) (?:avoid|stop|keep|handle|deal|fix|get|"
    r"make|manage|figure)\b"
    r"|\bwhat (?:can|could|should) (?:we|i) do about (?!(?:that|this|it|them)\b)\w"
    r"|\bhelp me (?:think|figure|decide|work out)\b|\bthink (?:it|this|that) through\b"
    r"|\blet'?s think\b|\bback to the\b",
    re.IGNORECASE,
)

TALKS = ToolGroup(
    name="talks",
    description="thinking a problem through together: options, a pick, actions, a record",
    words=PROBLEM.pattern,
    examples=(
        "How can we avoid losing all our pacifiers?",
        "Help me think through the dentist situation",
        "Let's think it through",
        "Back to the pacifiers",
        "How do we stop the mail piling up on the counter?",
        "What should we do about the cat scratching the couch?",
        "Help me figure out the school pickup mess",
        "How can I keep the morning from getting so rushed?",
        "Let's think this through together",
        "How should we handle the in-laws visiting for a week?",
    ),
    tools=(
        "offer_talk",
        "start_talk",
        "talk_options",
        "talk_pick",
        "talk_note",
        "talk_actions",
        "talk_finish",
    ),
    order=95,
)

PROMPT_RULES = (
    PromptFragment(
        "talks.think-it-through",
        "act",
        230,
        """\
- A problem to solve, not a job to do ("how can we avoid losing all our pacifiers?") gets
  offer_talk, never a rule: one line on it, then the offer. When they ask to think it
  through, start_talk. In a talk ("A talk is going on" in the context): at most two short
  questions to understand; then three or four distinct options with talk_options (one line
  each; look things up when facts help); their pick with talk_pick; settle the details
  (talk_note each one decided); when they're done ("that's it"), propose next steps with
  talk_actions (a rule only if they pick one), then talk_finish with a short summary.
  Plain requests in a talk are done as usual.""",
    ),
)

TALK_LINE = (
    "A talk is going on (think it through) about: {topic}. Stage: {stage}.{chosen}{options}"
    "{details} Next: {next}"
)
NEXT = {
    "understand": "ask at most two short questions, or offer options with talk_options",
    "options": "wait for their pick (talk_pick), or other options if they ask",
    "details": "settle the details (talk_note); when they're done, talk_actions",
    "actions": "once they've chosen on the card, talk_finish with a short summary",
}


@dataclass(frozen=True)
class Talk:
    id: int
    member_id: int
    topic: str
    stage: str
    options: tuple[str, ...]
    chosen: str
    details: tuple[str, ...]
    actions: tuple[dict[str, Any], ...]
    summary: str
    status: str
    actions_message_id: int | None
    started_at: datetime
    updated_at: datetime

    def words(self) -> str:
        """The record in a line, for search_journal (CV7)."""
        when = f"{self.started_at:%a %d %b}"
        kept = self.summary or (f"chose {self.chosen}" if self.chosen else "nothing chosen")
        return f"{when}, a talk about {self.topic}: {kept}"


def _talk(row: Any) -> Talk:
    return Talk(
        row["id"],
        row["member_id"],
        row["topic"],
        row["stage"],
        tuple(json.loads(row["options"])),
        row["chosen"],
        tuple(json.loads(row["details"])),
        tuple(json.loads(row["actions"])),
        row["summary"],
        row["status"],
        row["actions_message_id"],
        datetime.fromisoformat(row["started_at"]),
        datetime.fromisoformat(row["updated_at"]),
    )


class Talks:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db

    def install(self) -> None:
        s = self.services
        s.provide(keys.talks, self)
        for t in (
            offer_talk,
            start_talk,
            talk_options,
            talk_pick,
            talk_note,
            talk_actions,
            talk_finish,
        ):
            s.tools.register(t)
        s.group_sources.append(self._groups)
        s.turn_lines.append(self.line)
        s.journal_extras.append(self.found)
        s.button_handlers[BUTTON_KIND] = self.on_button

    # ----- the record -------------------------------------------------------------------

    def get(self, talk_id: int) -> Talk:
        row = self.db.one("SELECT * FROM talks WHERE id = ?", (talk_id,))
        if row is None:
            raise ToolFailed("There's no such talk.")
        return _talk(row)

    def current(self, member: Member) -> Talk | None:
        row = self.db.one(
            "SELECT * FROM talks WHERE member_id = ? AND status = 'open' ORDER BY id DESC",
            (member.id,),
        )
        return _talk(row) if row else None

    def latest_paused(self, member: Member) -> Talk | None:
        row = self.db.one(
            "SELECT * FROM talks WHERE member_id = ? AND status = 'paused' ORDER BY id DESC",
            (member.id,),
        )
        return _talk(row) if row else None

    def of(self, member: Member) -> list[Talk]:
        """CV7: their own talks, newest first (the Talks page)."""
        rows = self.db.query(
            "SELECT * FROM talks WHERE member_id = ? ORDER BY id DESC", (member.id,)
        )
        return [_talk(r) for r in rows]

    def found(self, member: Member, query: str) -> list[str]:
        """CV7: their talks whose topic or summary has the query's words."""
        words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2]
        return [
            t.words()
            for t in self.of(member)
            if words and any(w in f"{t.topic} {t.summary} {t.chosen}".lower() for w in words)
        ]

    def save(self, talk_id: int, **changes: Any) -> Talk:
        changes["updated_at"] = to_utc_iso(clock.now())
        for key in ("options", "details", "actions"):
            if key in changes:
                changes[key] = json.dumps(list(changes[key]))
        sets = ", ".join(f"{k} = :{k}" for k in changes)
        self.db.execute(f"UPDATE talks SET {sets} WHERE id = :id", {**changes, "id": talk_id})
        return self.get(talk_id)

    # ----- starting, pausing, ending ------------------------------------------------------

    def start(self, member: Member, topic: str) -> Talk:
        """One open talk at a time: a new topic pauses the one going on."""
        topic = " ".join(topic.split()).strip(" .?!")[:200] or "something"
        open_now = self.current(member)
        if open_now is not None:
            if open_now.topic.lower() == topic.lower():
                return open_now
            self.save(open_now.id, status="paused")
        now = to_utc_iso(clock.now())
        talk_id = self.db.execute(
            "INSERT INTO talks (member_id, topic, started_at, updated_at) VALUES (?, ?, ?, ?)",
            (member.id, topic, now, now),
        )
        log.info("Talk %s started for member %s", talk_id, member.id)
        return self.get(talk_id)

    def resume(self, member: Member, topic: str = "") -> Talk | None:
        open_now = self.current(member)
        if open_now is not None and not topic:
            return open_now
        rows = self.db.query(
            "SELECT * FROM talks WHERE member_id = ? AND status = 'paused' ORDER BY id DESC",
            (member.id,),
        )
        paused = [_talk(r) for r in rows]
        words = [w for w in re.findall(r"\w+", topic.lower()) if len(w) > 2]
        found = next(
            (t for t in paused if words and any(w in t.topic.lower() for w in words)), None
        )
        talk = found or (paused[0] if paused and not topic else None)
        if talk is None:
            return None
        if open_now is not None:
            self.save(open_now.id, status="paused")
        return self.save(talk.id, status="open")

    async def pause_quiet(self) -> int:
        """Scheduler job: a talk with nothing said for a day is paused."""
        since = to_utc_iso(clock.now() - PAUSE_AFTER)
        return self.db.update(
            "UPDATE talks SET status = 'paused' WHERE status = 'open' AND updated_at < ?",
            (since,),
        )

    def touch(self, member: Member) -> None:
        talk = self.current(member)
        if talk is not None:
            self.save(talk.id)

    async def finish(self, member: Member, summary: str, talk: Talk | None = None) -> Talk:
        """CV7: the talk ends with its summary, sent to them and kept; one energy signal.
        `talk`: one of theirs that isn't the one going on (WS7's "Mark it done")."""
        talk = talk or self.current(member)
        if talk is None:
            raise ToolFailed("There's no talk going on to finish.")
        summary = " ".join(summary.split())[:1000] or self._plain_summary(talk)
        talk = self.save(talk.id, summary=summary, stage="done", status="done")
        await self.services.outbox.send(
            member,
            f"{summary}\n\n{ENDED_TEXT.format(topic=talk.topic)}",
            priority=Priority.REPLY,
            kind=SUMMARY_KIND,
        )
        self._signal(member, talk)
        return talk

    def _plain_summary(self, talk: Talk) -> str:
        parts = [f"Talked about {talk.topic}."]
        if talk.chosen:
            parts.append(f"Chose: {talk.chosen}.")
        if talk.details:
            parts.append("Settled: " + "; ".join(talk.details) + ".")
        done = [a["label"] for a in talk.actions if a.get("outcome") == "ok"]
        if done:
            parts.append("Done: " + "; ".join(done) + ".")
        return " ".join(parts)

    def _signal(self, member: Member, talk: Talk) -> None:
        """CV7 (decided 2026-12-02): the load she took on, as an indirect signal weighted
        below her own words (`declare_input`'s weight). The topic is its note."""
        taken = [
            a for a in talk.actions if a.get("outcome") == "ok" and a.get("kind") != SHARE_ACTION
        ]
        if not taken:
            return
        value = -min(3.0, 0.5 * len(taken))
        self.services.energy.record(member, "talk", value, f"talk:{talk.id} {talk.topic}"[:200])

    # ----- the turn ---------------------------------------------------------------------

    def _groups(self, member: Member) -> set[str]:
        return {TALKS.name} if self.current(member) is not None else set()

    def line(self, member: Member) -> str:
        talk = self.current(member)
        if talk is None:
            return ""
        self.touch(member)
        options = " Options offered: " + "; ".join(talk.options) + "." if talk.options else ""
        chosen = f" Chosen: {talk.chosen}." if talk.chosen else ""
        details = " Settled: " + "; ".join(talk.details) + "." if talk.details else ""
        return TALK_LINE.format(
            topic=talk.topic,
            stage=talk.stage,
            chosen=chosen,
            options=options,
            details=details,
            next=NEXT.get(talk.stage, ""),
        )

    # ----- the command ------------------------------------------------------------------

    async def on_command(self, member: Member, argument: str) -> None:
        word = argument.strip()
        out = self.services.outbox
        if word.lower() in ("off", "stop", "end", "done"):
            talk = self.current(member)
            if talk is None:
                text = NONE_OPEN_TEXT
            elif talk.chosen or talk.details:
                await self.finish(member, self._plain_summary(talk))
                return
            else:
                self.save(talk.id, status="paused")
                text = PAUSED_TEXT.format(topic=talk.topic)
        elif not word:
            talk = self.resume(member)
            if talk is None:
                text = USAGE_TEXT
            elif talk.chosen:
                text = f"Back to {talk.topic}. You'd picked: {talk.chosen}."
            else:
                text = f"Back to {talk.topic}. Where were we?"
        else:
            talk = self.start(member, word)
            text = STARTED_TEXT.format(topic=talk.topic) + " What's going on with it?"
        await out.send(member, text, priority=Priority.REPLY)

    # ----- buttons ----------------------------------------------------------------------

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        member = self.services.store.get_member(event.member.id)
        payload = event.button.payload
        action = payload.get("action")
        if action == "toggle":
            await self._toggle(member, int(payload["talk"]), int(payload["n"]), event)
        elif action == "do":
            await self._do(member, int(payload["talk"]), event)
        elif action == "none":
            talk = self.get(int(payload["talk"]))
            await self.services.outbox.send(member, NONE_TEXT, priority=Priority.REPLY)
            if talk.status == "open":
                await self.finish(member, self._plain_summary(talk))
        elif action == "seen":
            await self.services.outbox.send(member, SEEN_TEXT, priority=Priority.REPLY)
        elif action == "talk_later":
            owner = self.services.store.get_member(int(payload["owner"]))
            await self.services.outbox.send(
                owner, TALK_LATER_TEXT.format(name=member.name), priority=Priority.NORMAL
            )
            await self.services.outbox.send(member, f"Told {owner.name}.", priority=Priority.REPLY)

    def _card(self, talk: Talk) -> tuple[str, list[Button]]:
        lines = ["Next steps from the talk about " + talk.topic + ":"]
        buttons = []
        for n, action in enumerate(talk.actions):
            mark = "☑" if action.get("ticked") else "☐"
            lines.append(f"- {mark} {action['label']}")  # a list line: the shield keeps it
            buttons.append(
                Button(
                    f"{mark} {action['label'][:40]}",
                    BUTTON_KIND,
                    {"action": "toggle", "talk": talk.id, "n": n},
                )
            )
        buttons.append(Button("Do these", BUTTON_KIND, {"action": "do", "talk": talk.id}))
        buttons.append(Button("None", BUTTON_KIND, {"action": "none", "talk": talk.id}))
        return "\n".join(lines), buttons

    async def send_actions(self, member: Member, talk: Talk) -> None:
        text, buttons = self._card(talk)
        sent = await self.services.outbox.send(
            member, text, priority=Priority.REPLY, buttons=buttons, kind=ACTIONS_KIND
        )
        self.save(talk.id, actions_message_id=sent.message_id, stage="actions")

    async def _toggle(self, member: Member, talk_id: int, n: int, event: InboundEvent) -> None:
        await self.tick_step(member, talk_id, n)

    async def tick_step(self, member: Member, talk_id: int, n: int) -> bool:
        """A next step ticked or unticked (the card's button, or WS7's page): kept on the talk,
        and the card in chat follows. False when it isn't one of theirs."""
        talk = self.get(talk_id)
        if talk.member_id != member.id or not 0 <= n < len(talk.actions):
            return False
        if "outcome" in talk.actions[n]:
            return False  # already done: nothing to tick
        actions = [dict(a) for a in talk.actions]
        actions[n]["ticked"] = not actions[n].get("ticked")
        talk = self.save(talk.id, actions=actions)
        text, buttons = self._card(talk)
        if talk.actions_message_id is not None:
            await self.services.outbox.edit(member, talk.actions_message_id, text, buttons)
        return True

    async def pick_up(self, member: Member, talk_id: int) -> Talk | None:
        """WS7: back to this talk in chat, as /think picks up the last one: the one going on
        is paused, and Themi says where it was. None when it isn't theirs or it's done."""
        talk = self.get(talk_id)
        if talk.member_id != member.id or talk.status == "done":
            return None
        open_now = self.current(member)
        if open_now is not None and open_now.id != talk.id:
            self.save(open_now.id, status="paused")
        talk = self.save(talk.id, status="open")
        text = (
            f"Back to {talk.topic}. You'd picked: {talk.chosen}."
            if talk.chosen
            else f"Back to {talk.topic}. Where were we?"
        )
        await self.services.outbox.send(member, text, priority=Priority.REPLY)
        return talk

    async def mark_done(self, member: Member, talk_id: int) -> Talk | None:
        """WS7: a talk ended from the page, with its summary, as one ended in chat."""
        talk = self.get(talk_id)
        if talk.member_id != member.id or talk.status == "done":
            return None
        return await self.finish(member, self._plain_summary(talk), talk)

    async def _do(self, member: Member, talk_id: int, event: InboundEvent) -> None:
        """CV6: each ticked action is the tool call it names, run through its own tier. She
        ticked it, so its words are hers (the list adds and tasks count as asked for)."""
        talk = self.get(talk_id)
        if talk.member_id != member.id:
            return
        ticked = [a for a in talk.actions if a.get("ticked")]
        if not ticked:
            await self.services.outbox.send(member, NOTHING_TICKED_TEXT, priority=Priority.REPLY)
            return
        from themi.ai.types import ToolCall

        actions, said = [], []
        for n, action in enumerate(talk.actions):
            action = dict(action)
            if action.get("ticked") and "outcome" not in action:
                if action.get("kind") == SHARE_ACTION:
                    action["outcome"] = await self._share(member, talk)
                    said.append(f"Sent to {self._partner_name(member)}: the talk's summary.")
                else:
                    ctx = ToolContext(member, self.services, request_text=action["label"])
                    call = ToolCall(f"talk_{talk.id}_{n}", action["tool"], action["arguments"])
                    result = await self.services.tools.run(call, ctx)
                    action["outcome"] = (
                        ctx.outcomes[-1]
                        if ctx.outcomes
                        else ("failed" if result.is_error else "ok")
                    )
                    made = [line for _, line in ctx.made if isinstance(line, str)]
                    said += [*made, *ctx.done] or ctx.replies or [action["label"] + "."]
            actions.append(action)
        talk = self.save(talk.id, actions=actions)
        if said:
            await self.services.outbox.send(member, "\n".join(said), priority=Priority.REPLY)
        await self.finish(member, self._plain_summary(talk))

    def _partner_name(self, member: Member) -> str:
        partner = self._partner(member)
        return partner.name if partner else "the others"

    def _partner(self, member: Member) -> Member | None:
        return next((m for m in self.services.store.list_members() if m.id != member.id), None)

    async def _share(self, member: Member, talk: Talk) -> str:
        partner = self._partner(member)
        if partner is None:
            return "failed"
        await self.services.outbox.send(
            partner,
            f"From {member.name}'s talk about {talk.topic}:\n{self._plain_summary(talk)}",
            priority=Priority.NORMAL,
            kind=SHARED_KIND,
            buttons=[
                Button("Seen", BUTTON_KIND, {"action": "seen", "talk": talk.id}),
                Button(
                    "Let's talk",
                    BUTTON_KIND,
                    {"action": "talk_later", "talk": talk.id, "owner": member.id},
                ),
            ],
        )
        return "ok"


# ----- tools ------------------------------------------------------------------------------


def _talks(ctx: ToolContext) -> Talks:
    talks = ctx.services.maybe(keys.talks)
    if talks is None:
        raise ToolFailed("Thinking things through isn't set up.")
    return talks


def _open(ctx: ToolContext) -> Talk:
    talk = _talks(ctx).current(ctx.member)
    if talk is None:
        raise ToolFailed("There's no talk going on: start_talk first, if they want one.")
    return talk


@tool(
    "offer_talk",
    "Offer to think a problem through together, for a problem-shaped question ('how can we "
    "avoid losing all our pacifiers?'), never a rule. topic: the problem in a few words. "
    "Sends the offer with two buttons; say nothing more after it.",
    {"topic": {"type": "string"}},
)
async def offer_talk(ctx: ToolContext, args: dict[str, Any]) -> str:
    topic = " ".join(str(args["topic"]).split()).strip(" .?!")[:120] or "this"
    text = f"Want to think it through: {topic}?"
    await ctx.services.outbox.send(
        ctx.member,
        text,
        priority=Priority.REPLY,
        buttons=[
            Button("Think it through", "reply", {"text": f"Let's think it through: {topic}"}),
            Button(
                "Just a quick idea", "reply", {"text": f"Just a quick idea or two for: {topic}"}
            ),
        ],
    )
    ctx.cards.append(text)
    return "Offered with buttons. Say nothing more."


@tool(
    "start_talk",
    "Start thinking a problem through together, when they ask to ('let's think it through', "
    "'help me think through…', /think), or pick back up a paused one ('back to the "
    "pacifiers'). topic: the problem in a few words.",
    {"topic": {"type": "string"}},
)
async def start_talk(ctx: ToolContext, args: dict[str, Any]) -> str:
    talks = _talks(ctx)
    topic = str(args["topic"])
    back = re.search(r"\bback to\b", ctx.request_text, re.IGNORECASE)
    talk = talks.resume(ctx.member, topic) if back else None
    talk = talk or talks.start(ctx.member, topic)
    return (
        f"Talk {talk.id} about {talk.topic} is going on (stage: {talk.stage}). "
        + NEXT.get(talk.stage, "")
        + "."
    )


@tool(
    "talk_options",
    "In a talk: three or four distinct options for the problem, each one short line. They "
    "go to them as buttons to pick from; say nothing more after it.",
    {"options": {"type": "array", "items": {"type": "string"}}},
)
async def talk_options(ctx: ToolContext, args: dict[str, Any]) -> str:
    talk = _open(ctx)
    options = [" ".join(str(o).split())[:160] for o in args["options"] if str(o).strip()]
    options = options[:MAX_OPTIONS]
    if len(options) < 2:
        raise ToolFailed("Offer at least two options.")
    talks = _talks(ctx)
    talks.save(talk.id, options=options, stage="options")
    lines = [f"{n}. {o}" for n, o in enumerate(options, 1)]
    text = "Some ways to go about it:\n" + "\n".join(lines)
    buttons = [
        Button(f"{n}", "reply", {"text": f"Let's go with {n}: {o}"})
        for n, o in enumerate(options, 1)
    ] + [Button("Others", "reply", {"text": "Other options, please"})]
    await ctx.services.outbox.send(
        ctx.member, text, priority=Priority.REPLY, buttons=buttons, kind=OPTIONS_KIND
    )
    ctx.cards.append(text)
    return "The options went as buttons. Say nothing more."


@tool(
    "talk_pick",
    "In a talk: the option they picked, or the mix of them, in their words.",
    {"choice": {"type": "string"}},
)
async def talk_pick(ctx: ToolContext, args: dict[str, Any]) -> str:
    talk = _open(ctx)
    choice = " ".join(str(args["choice"]).split())[:300]
    _talks(ctx).save(talk.id, chosen=choice, stage="details")
    return f"Chosen: {choice}. Now settle the details with them (talk_note each one)."


@tool(
    "talk_note",
    "In a talk: one detail they've settled ('a basket with a lid, by the front door').",
    {"detail": {"type": "string"}},
)
async def talk_note(ctx: ToolContext, args: dict[str, Any]) -> str:
    talk = _open(ctx)
    detail = " ".join(str(args["detail"]).split())[:300]
    _talks(ctx).save(talk.id, details=[*talk.details, detail], stage="details")
    return f"Noted on the talk: {detail}."


@tool(
    "talk_actions",
    "In a talk, when they're done deciding: the next steps to offer, as a checklist they "
    "tick. Each: label (one short line they read), tool (the tool that does it: create_task, "
    "add_to_things_to_buy, add_to_list, add_routine_item, propose_rule only if they picked a "
    "rule, or 'share' to send the partner the talk's summary) and arguments (that tool's "
    "arguments as JSON text; '{}' for share). Sends the card; say nothing more after it.",
    {
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "tool": {"type": "string"},
                    "arguments": {"type": "string"},
                },
                "required": ["label", "tool", "arguments"],
                "additionalProperties": False,
            },
        }
    },
)
async def talk_actions(ctx: ToolContext, args: dict[str, Any]) -> str:
    talk = _open(ctx)
    actions = []
    for a in args["actions"][:MAX_ACTIONS]:
        name = str(a.get("tool", "")).strip()
        if name == SHARE_ACTION:
            actions.append({"label": str(a["label"])[:120], "kind": SHARE_ACTION})
            continue
        if ctx.services.tools.get(name) is None:
            continue  # a tool Themi doesn't have is never offered
        try:
            arguments = json.loads(a.get("arguments") or "{}")
        except json.JSONDecodeError:
            continue
        actions.append({"label": str(a["label"])[:120], "tool": name, "arguments": arguments})
    if not actions:
        raise ToolFailed("None of those are steps Themi can take; offer ones with real tools.")
    talks = _talks(ctx)
    talk = talks.save(talk.id, actions=actions)
    await talks.send_actions(ctx.member, talk)
    ctx.cards.append("actions")
    return "The checklist went to them. Say nothing more."


@tool(
    "talk_finish",
    "End the talk with a short summary: the problem, what was chosen, the steps decided. Use "
    "it after talk_actions' card is answered, or when they end the talk.",
    {"summary": {"type": "string"}},
)
async def talk_finish(ctx: ToolContext, args: dict[str, Any]) -> str:
    talk = await _talks(ctx).finish(ctx.member, str(args["summary"]))
    ctx.cards.append("summary")
    return f"The talk about {talk.topic} is kept, and its summary went to them."


class TalksModule(Module):
    """CV5-CV7: thinking a problem through together, and the record of it."""

    name = "talks"
    title = "Think it through"
    group = YOUR_DAY
    icon = icons.TALKS
    summary = "Talk a problem through: options, a pick, next steps, and a record kept."
    outside = STAYS_HOME
    sample = (
        Said("how do we stop the mail piling up on the counter?", me=True),
        Said(
            "Want to think it through? There are a few ways to go: a tray by the door, "
            "a Sunday sort, or less of it arriving."
        ),
        Said("the tray", me=True),
        Said("A tray by the door it is. Shall I put one on Things to Buy?"),
    )
    tool_groups = (TALKS,)
    # Energy (CV5-CV7): replies she asked for teach nothing; one sent to the partner is read
    # as a message from the family is.
    message_kinds = (
        MessageKind(OPTIONS_KIND, "neither", private=True),
        MessageKind(ACTIONS_KIND, "neither", private=True),
        MessageKind(SUMMARY_KIND, "neither", private=True),
        MessageKind(SHARED_KIND, "receptivity", held_by=("notes",), private=True),
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi.web import talk_pages

        ctx.services.energy.declare_input(
            "talks",
            "What you think through with Themi: the steps you take on from a talk",
            "talks",
            ("talk",),
            weight=0.5,  # CV7: below their own words about energy
        )
        talks = ctx.provide(Talks(ctx.services))
        talks.install()
        ctx.prompt(*PROMPT_RULES)
        ctx.command("/think", talks.on_command, "Think something through: /think and a topic")
        ctx.periodic("talks.pause", timedelta(hours=1), talks.pause_quiet)
        ctx.web(
            talk_pages.routes,
            MenuEntry("/talks", "Talks", "What you've thought through", 30, icons.TALKS),
        )
