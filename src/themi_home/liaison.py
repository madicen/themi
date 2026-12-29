"""Relays (34a): a note one partner asks Themi to pass on to the other.

"Tell him the vet called", "let Erin know the dog's been fed", "ask her if she wants
takeout": `relay_to_partner` keeps the note and sends it through the outbox, so it goes
with the recipient's own PDA shielding, phrasing, quiet hours and busy times. When:
- urgent: now, even in quiet hours (an urgent outbox message);
- today: at the recipient's next good window, and by early evening at the latest (a
  deadline at 6 pm; said after that, it goes at their next free moment);
- whenever: at the recipient's next good window.

A job for the other person to do ("ask him to take the bins out") isn't a note: it's a task
assigned to them, so it reaches them as a nudge. The person must have asked for something
to be passed on in their own words (`ASKS_TO_PASS_ON`); the model's say-so isn't enough.

Notes not passed on yet are open items for whoever asked. Each is recorded in
`liaison_items` and marked delivered when its message goes.

Alignment prompts (34b): when two expectations conflict (how full the feeders should be),
`flag_expectation_conflict` queues a short two-option question for everyone here, or the ones
it's between (HH10): each in their own chat at a moment that suits them, or, for those in a
linked family group, there when they're all free at once (`Outbox.send(to_group=True)`). Every
copy shows who picked what. It settles when they've all answered, or after a week.
Each person's tap is recorded (a change of mind counts until everyone has answered); when
they all pick the same, that choice is put forward as a household rule, to lock in with a
YES as any rule is. Different picks change nothing: it's theirs to talk over.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.accounts.at_home import at_home
from themi.accounts.together import together
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import OutboxResult, Priority
from themi.core.partner import EVERYONE, NotOne, people_in, who_is
from themi.core.prompts import OpenItem
from themi.core.tools import ToolContext, ToolDeclined, ToolFailed, tool
from themi.core.wording import and_list
from themi.localtime import in_quiet_hours, start_of_local_day, to_local, to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import TASKS
from themi.modules.prompt import PromptFragment
from themi.standard.tasks import clock_words
from themi_home import keys

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

KIND = "relay"  # the outbox kind; the "notes" pause topic holds it
URGENCIES = ("urgent", "today", "whenever")
RANK = {"whenever": 0, "today": 1, "urgent": 2}
SEND_NOW = "relay_now"  # the button kind: a held note sent now (idea #156)
SEND_NOW_LABEL = "Send now"
HURRIED_TEXT = "Sent it to {name} now."
GONE_TEXT = "Passed on to {name}."
EARLY_EVENING = time(18, 0)  # a "today" note goes by then at the latest
SAME_NOTE = timedelta(minutes=30)  # the same note asked for again this soon: already done
MAX_BODY = 1000
ALIGNMENT = "alignment"  # the liaison kind, the outbox kind and the button kind
ALIGNMENT_WAIT = timedelta(days=7)  # a question that hasn't found a moment by then is dropped
MAX_OPTION = 60  # characters: it's a button label
QUESTION_TEXT = "A quick one for {you_all}: {question}"
PICKED_TEXT = "{name} picked: {option}. Waiting on {waiting}."
AGREED_TEXT = "You both picked: {option}."  # words-ok: exactly two answered
AGREED_ALL_TEXT = "You all picked: {option}."
SO_FAR_TEXT = "So far: {picks}. Waiting on {waiting}."
WEEK_TEXT = "It's been a week{picks}, so this one's closed. Nothing changes for now."
RULE_TEXT = " I've put it forward as a household rule below; a YES locks it in."
DIFFERENT_TEXT = (
    "You picked differently ({picks}). Nothing changes for now; it's yours to talk over "
    "whenever suits."
)

# What the person must have said: a message to pass on, not a job for them ("ask him to
# take the bins out" is a task). "Tell Hundo I wuv u", "let Erin know...", "message him",
# "send her a note", "pass it on to him", "ask Erin if she wants takeout".
_NOT_THEM = r"(?!me\b|myself\b|us\b|you\b)"
ASKS_TO_PASS_ON = re.compile(
    rf"\btell\s+{_NOT_THEM}\w+"
    rf"|\blet\s+{_NOT_THEM}\w+\s+know\b"
    rf"|\b(?:message|text|ping)\s+{_NOT_THEM}\w+"
    rf"|\bsend\s+{_NOT_THEM}\w+\s+(?:a\s+)?(?:message|note|text)\b"
    r"|\bpass(?:\s+(?:it|this|that|these|a\s+message|a\s+note))?\s+(?:on|along)\b"
    rf"|\bask\s+{_NOT_THEM}\w+\s+(?:if|whether|what|when|where|how|why|who|which|about)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Relay:
    id: int
    from_member_id: int
    to_member_id: int
    body: str
    urgency: str
    outbox_id: int | None
    created_at: datetime
    delivered_at: datetime | None
    hurried: bool = False  # F29c: a note waiting to go, sent now when asked again sooner


def _relay(row: dict[str, Any]) -> Relay:
    return Relay(
        id=row["id"],
        from_member_id=row["from_member_id"],
        to_member_id=row["to_member_id"],
        body=row["body"],
        urgency=row["urgency"],
        outbox_id=row["outbox_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        delivered_at=datetime.fromisoformat(row["delivered_at"]) if row["delivered_at"] else None,
    )


def timing(urgency: str, now: datetime, timezone: str) -> tuple[Priority, datetime | None]:
    """The outbox priority and deadline for a note of this urgency, asked for at `now`."""
    if urgency == "urgent":
        return Priority.URGENT, None
    if urgency == "today":
        midnight = to_local(start_of_local_day(now, timezone), timezone)
        evening = midnight.replace(hour=EARLY_EVENING.hour, minute=EARLY_EVENING.minute)
        return Priority.NORMAL, max(now, evening)
    return Priority.NORMAL, None


def delivery_text(sender: Member, body: str, urgency: str) -> str:
    """What the recipient reads: who it's from and the note in the sender's words."""
    return f"{'Urgent, from' if urgency == 'urgent' else 'From'} {sender.name}: {body}"


class Liaison:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        self.outbox = services.outbox

    def install(self) -> None:
        self.services.provide(keys.liaison, self)
        self.services.tools.register(relay_to_partner)
        self.services.tools.register(flag_expectation_conflict)
        self.services.button_handlers[ALIGNMENT] = self.on_alignment_button
        self.services.button_handlers[SEND_NOW] = self.on_send_now
        self.outbox.after_sent.append(self.after_sent)
        self.services.add_command(
            "/familygroup",
            self.on_family_group_command,
            at_home(self.store, "Set up the family group"),
        )
        self.services.open_item_sources.append(self.open_items)
        self.outbox.sent_listeners.append(self.on_sent)

    @property
    def timezone(self) -> str:
        family = self.store.get_family()
        return family.timezone if family else "UTC"

    # ----- relaying -------------------------------------------------------------------

    def recipient(self, sender: Member, to: str) -> Member:
        """Who `to` names: a family member by name, or (with only one other person) the
        partner, by "partner", "him", or a nickname the notes explain."""
        others = [m for m in self.store.list_members() if m.id != sender.id]
        wanted = to.strip().lower()
        if wanted and wanted == sender.name.lower():
            raise ToolFailed("That's the person asking: there's no one to pass it on to.")
        for other in others:
            if wanted in (other.name.lower(), other.name.lower().split()[0]):
                return other
        try:
            meant = who_is(wanted or "partner", sender, self.store)
            if meant.id != sender.id:
                return meant
        except NotOne as exc:
            if "could be" in str(exc):  # HH8: more than one it fits
                raise ToolFailed(f"Not passed on: {exc}.") from exc
        if (nicknamed := self._nicknamed(sender, wanted, others)) is not None:
            return nicknamed
        names = ", ".join(m.name for m in others) or "no one else"
        raise ToolFailed(
            at_home(self.store, "Not passed on: Themi only passes notes between the family ")
            + f"({names}); say which of them it's for."
        )

    def _nicknamed(self, sender: Member, wanted: str, others: list[Member]) -> Member | None:
        """The one family member a note Themi keeps gives this nickname ('Erin calls
        Michael "Hundo"'), so "tell Mom" never goes to the partner by default."""
        if not wanted:
            return None
        word = re.compile(rf"\b{re.escape(wanted)}\b", re.IGNORECASE)
        rows = self.db.query(
            "SELECT fact FROM facts WHERE scope = 'family' OR member_id = ?", (sender.id,)
        )
        named = {
            other.id: other
            for row in rows
            if word.search(row["fact"])
            for other in others
            if re.search(rf"\b{re.escape(other.name)}\b", row["fact"], re.IGNORECASE)
        }
        return next(iter(named.values())) if len(named) == 1 else None

    async def relay(
        self, sender: Member, recipient: Member, body: str, urgency: str
    ) -> tuple[Relay, OutboxResult]:
        body = body.strip()[:MAX_BODY]
        if urgency not in URGENCIES:
            raise ToolFailed(f"The urgency is one of {', '.join(URGENCIES)}.")
        if not body:
            raise ToolFailed("Not passed on: the note was empty.")
        if not recipient.reachable:
            raise ToolFailed(f"Not passed on: {recipient.name} isn't on any of Themi's chats yet.")
        if (same := self._same_note(sender, recipient, body)) is not None:
            if same.delivered_at is None and RANK[urgency] > RANK[same.urgency]:
                # Bug #155: "Tell her urgently" after it was held for the morning
                hurried = await self.hurry(same, sender, recipient, urgency)
                if hurried is not None:
                    return hurried
            state = "already went" if self.get(same.id).delivered_at else "is already waiting to go"
            raise ToolDeclined(f"That note to {recipient.name} {state}; it wasn't sent twice.")
        now = clock.now()
        relay_id = self.db.execute(
            "INSERT INTO liaison_items (kind, from_member_id, to_member_id, body, urgency, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (KIND, sender.id, recipient.id, body, urgency, to_utc_iso(now)),
        )
        priority, deadline = timing(urgency, now, self.timezone)
        result = await self.outbox.send(
            recipient,
            delivery_text(sender, body, urgency),
            priority=priority,
            kind=KIND,
            deadline=deadline,
            dedupe_key=f"relay:{relay_id}",
        )
        self.db.execute(
            "UPDATE liaison_items SET outbox_id = ? WHERE id = ?", (result.outbox_id, relay_id)
        )
        if result.status == "sent":  # the listener ran before outbox_id was stored
            self._delivered(relay_id)
        log.info(
            "Relay %s from member %s to member %s (%s): %s",
            relay_id,
            sender.id,
            recipient.id,
            urgency,
            result.status,
        )
        return self.get(relay_id), result

    async def hurry(
        self,
        relay: Relay,
        sender: Member,
        recipient: Member,
        urgency: str,
        label: str | None = None,
    ) -> tuple[Relay, OutboxResult] | None:
        """A note still waiting goes sooner: its queued message is taken back and sent
        again at the new urgency (F29c). None if it went meanwhile. `label` is the urgency
        its words say, when that isn't the one it's sent with ("Send now", F31b)."""
        if relay.outbox_id is not None and not self.outbox.cancel(relay.outbox_id):
            self._delivered(relay.id)
            return None
        self.db.execute("UPDATE liaison_items SET urgency = ? WHERE id = ?", (urgency, relay.id))
        priority, deadline = timing(urgency, clock.now(), self.timezone)
        result = await self.outbox.send(
            recipient,
            delivery_text(sender, relay.body, label or urgency),
            priority=priority,
            kind=KIND,
            deadline=deadline,
            dedupe_key=f"relay:{relay.id}",
        )
        self.db.execute(
            "UPDATE liaison_items SET outbox_id = ? WHERE id = ?", (result.outbox_id, relay.id)
        )
        if result.status == "sent":
            self._delivered(relay.id)
        log.info("Relay %s sent sooner (%s): %s", relay.id, urgency, result.status)
        return replace(self.get(relay.id), hurried=True), result

    def held_because(self, recipient: Member) -> str | None:
        """Why a note for them waits, in a few words, when it's plain (F29c)."""
        now = clock.now()
        name = recipient.name
        if in_quiet_hours(recipient, now, self.timezone):
            return f"{name}'s in quiet hours until {clock_words(recipient.quiet_end)}"
        if self.outbox.sent_today(recipient.id, now) >= recipient.daily_limit:
            return f"{name} has had today's messages already"
        blocks = self.outbox.calendar_blocks
        if blocks is not None and blocks(recipient, now, now + timedelta(minutes=1)):
            return f"{name}'s busy right now"
        return None

    def can_send_now(self, recipient: Member) -> bool:
        """The button isn't offered in burnout mode, whose holds still apply (F22d)."""
        burnout = self.services.maybe(keys.burnout)
        return burnout is None or burnout.current(recipient) is None

    async def offer_send_now(self, sender: Member, relay: Relay, said: str) -> str:
        """The confirmation of a held note, with a "Send now" button (idea #156)."""
        result = await self.outbox.send(
            sender,
            said,
            priority=Priority.REPLY,
            buttons=[Button(SEND_NOW_LABEL, SEND_NOW, {"relay": relay.id})],
        )
        self.db.execute(
            "UPDATE liaison_items SET card_outbox_id = ? WHERE id = ?", (result.outbox_id, relay.id)
        )
        return said

    async def on_send_now(self, event: InboundEvent) -> None:
        assert event.button is not None
        row = self.db.one(
            "SELECT * FROM liaison_items WHERE id = ? AND kind = 'relay' AND from_member_id = ?",
            (int(event.button.payload.get("relay", 0)), event.member.id),
        )
        if row is None:
            return
        relay = _relay(row)
        recipient = self.store.get_member(relay.to_member_id)
        text = GONE_TEXT.format(name=recipient.name)
        if relay.delivered_at is None:
            hurried = await self.hurry(
                relay, event.member, recipient, "urgent", label=relay.urgency
            )
            if hurried is not None:
                text = HURRIED_TEXT.format(name=recipient.name)
        if event.button.message_id is not None:
            await self.outbox.edit(event.member, event.button.message_id, text)

    async def after_sent(self, row: dict[str, Any]) -> None:
        """A held note went: its confirmation loses the button."""
        if row["kind"] != KIND:
            return
        relay = self.db.one(
            "SELECT * FROM liaison_items WHERE outbox_id = ? AND card_outbox_id IS NOT NULL",
            (row["id"],),
        )
        if relay is None:
            return
        message_id = self.outbox.message_id(relay["card_outbox_id"])
        if message_id is not None:
            sender = self.store.get_member(relay["from_member_id"])
            recipient = self.store.get_member(relay["to_member_id"])
            await self.outbox.edit(sender, message_id, GONE_TEXT.format(name=recipient.name))
        self.db.execute(
            "UPDATE liaison_items SET card_outbox_id = NULL WHERE id = ?", (relay["id"],)
        )

    def said_back(self, recipient: Member, relay: Relay, result: OutboxResult) -> str:
        """What to tell whoever asked: when it goes, in plain words."""
        name = recipient.name
        if relay.hurried and result.status == "sent":
            return HURRIED_TEXT.format(name=name)
        if result.status == "sent":
            return f"Passed on to {name}."
        if result.status != "queued" or result.send_after is None or relay.urgency == "urgent":
            return f"I couldn't reach {name} just now; I'll keep trying."
        when = self._when(result.send_after)
        if relay.urgency == "today":
            _, deadline = timing("today", relay.created_at, self.timezone)
            if deadline is not None and result.send_after <= deadline:
                return (
                    f"I'll pass that on to {name} at a good moment today, by "
                    f"{clock_words(EARLY_EVENING)} at the latest."
                )
        why = self.held_because(recipient)
        if why is not None:  # F29c: said once, why it waits
            return f"I'll pass that on to {name} when I can: {why} (likely {when})."
        return f"I'll pass that on to {name} at a good moment for them (likely {when})."

    def _when(self, moment: datetime) -> str:
        local = to_local(moment, self.timezone)
        today = to_local(clock.now(), self.timezone).date()
        if local.date() == today:
            day = "today"
        elif local.date() == today + timedelta(days=1):
            day = "tomorrow"
        else:
            day = f"{local:%a}"
        return f"{day} around {clock_words(local)}"

    def _same_note(self, sender: Member, recipient: Member, body: str) -> Relay | None:
        row = self.db.one(
            "SELECT * FROM liaison_items WHERE from_member_id = ? AND to_member_id = ? "
            "AND lower(body) = lower(?) AND (delivered_at IS NULL OR created_at >= ?) "
            "ORDER BY id DESC LIMIT 1",
            (sender.id, recipient.id, body, to_utc_iso(clock.now() - SAME_NOTE)),
        )
        return _relay(row) if row else None

    # ----- keeping track --------------------------------------------------------------

    def get(self, relay_id: int) -> Relay:
        row = self.db.one("SELECT * FROM liaison_items WHERE id = ?", (relay_id,))
        assert row is not None
        return _relay(row)

    def waiting_from(self, member: Member) -> list[Relay]:
        """Notes this person asked to pass on that haven't gone yet."""
        rows = self.db.query(
            "SELECT * FROM liaison_items WHERE from_member_id = ? AND kind = 'relay' "
            "AND delivered_at IS NULL ORDER BY id",
            (member.id,),
        )
        return [_relay(r) for r in rows if self.outbox.is_waiting(r["outbox_id"])]

    def on_sent(self, row: dict[str, Any], message_id: int | None) -> None:
        """Outbox listener: a note went out."""
        if row["kind"] not in (KIND, ALIGNMENT):
            return
        found = self.db.one(
            "SELECT id FROM liaison_items WHERE outbox_id = ? "
            "UNION SELECT item_id FROM alignment_asked WHERE outbox_id = ?",
            (row["id"], row["id"]),
        )
        if found is not None:
            self._delivered(found["id"])

    def _delivered(self, relay_id: int) -> None:
        self.db.execute(
            "UPDATE liaison_items SET delivered_at = ? WHERE id = ? AND delivered_at IS NULL",
            (to_utc_iso(clock.now()), relay_id),
        )

    def open_items(self, member: Member) -> list[OpenItem]:
        items = []
        for relay in self.waiting_from(member):
            recipient = self.store.get_member(relay.to_member_id)
            latest = clock_words(EARLY_EVENING)
            by = f" (by {latest} at the latest)" if relay.urgency == "today" else ""
            items.append(
                OpenItem(f"A note for {recipient.name}, not passed on yet{by}: {relay.body[:80]}")
            )
        for row in self._alignments_waiting(member):
            items.append(
                OpenItem(
                    f"A question for {together(self.store).you_all} in {self.group_words}, not "
                    "asked yet: " + row["body"][:80]
                )
            )
        return items

    # ----- alignment prompts (34b) ------------------------------------------------------

    async def on_family_group_command(self, member: Member, argument: str) -> None:
        """/familygroup in someone's own chat: how to set the group up (the command itself
        works in the group, where the channel handles it)."""
        group = self.outbox.family_group.get()
        setups = self.services.channels.group_setups()
        named = f" ({group.title})" if group is not None and group.title else ""
        if self.outbox.group_is_off():  # IN20a
            text = (
                f"The family group{named} is on a chat app I'm not connected to now, so nothing "
                "goes there. Questions for the family come to each of you in your own chat."
            )
        elif group is not None:
            text = (
                f"The family group is linked{named}. "
                "To change it, an admin sends /familygroup in the new group "
                "(or /familygroup off in the linked group to unlink it)."
            )
        elif not setups:
            text = (
                "None of the chats I'm on has groups. Questions for the family come to each of "
                "you in your own chat."
            )
        else:
            text = f"To set up a family group: {', or '.join(setups)} " + (
                "send /familygroup there."
                if member.is_admin
                else "ask an admin to send /familygroup there."
            )
        await self.outbox.send(member, at_home(self.store, text), priority=Priority.REPLY)

    @property
    def group_words(self) -> str:
        return at_home(self.store, "the family group")

    def _alignments_waiting(self, member: Member) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM liaison_items WHERE from_member_id = ? AND kind = 'alignment' "
            "AND delivered_at IS NULL ORDER BY id",
            (member.id,),
        )
        return [r for r in rows if self.outbox.is_waiting(r["outbox_id"])]

    async def flag_conflict(
        self,
        member: Member,
        topic: str,
        question: str,
        options: tuple[str, str],
        people: Collection[int] | None = None,
    ) -> tuple[int, OutboxResult]:
        """Ask everyone here, or only `people` (HH10). Those in the linked family group are
        asked together there, unless someone in it isn't asked; each of the others in their
        own chat, at a moment that suits them."""
        topic, question = topic.strip()[:120], question.strip()[:MAX_BODY]
        choices = tuple(o.strip()[:MAX_OPTION] for o in options)
        if not topic or not question:
            raise ToolFailed("Not asked: it needs a topic and a question.")
        if not all(choices) or choices[0].lower() == choices[1].lower():
            raise ToolFailed("Not asked: it needs two different options.")
        asked = [
            m
            for m in self.store.list_members()
            if (not people or m.id in people) and (m.reachable or m.id == member.id)
        ]
        if len(asked) < 2:
            raise ToolFailed("Not asked: it takes two people here who use Themi.")
        you_all = together(self.store, [m.id for m in asked]).you_all
        if self._open_alignment(topic) is not None:
            raise ToolDeclined(f"There's already a question for {you_all} about {topic}.")
        now = clock.now()
        item_id = self.db.execute(
            "INSERT INTO liaison_items (kind, from_member_id, body, urgency, topic, options, "
            "created_at) VALUES ('alignment', ?, ?, 'whenever', ?, ?, ?)",
            (member.id, question, topic, json.dumps(choices), to_utc_iso(now)),
        )
        ids = {m.id for m in asked}
        there = self.outbox.group_people()
        in_group = there if there <= ids and len(there) > 1 else frozenset()
        text = QUESTION_TEXT.format(you_all=you_all, question=question)
        results: list[OutboxResult] = []
        for one in [None, *(m for m in asked if m.id not in in_group)]:
            if one is None and not in_group:
                continue
            result = await self.outbox.send(
                one or member,
                text,
                priority=Priority.NORMAL,
                kind=ALIGNMENT,
                buttons=self._choices(item_id, choices),
                dedupe_key=f"alignment:{item_id}:{one.id if one else 'group'}",
                expires=now + ALIGNMENT_WAIT,
                to_group=one is None,
            )
            results.append(result)
            for person_id in [one.id] if one else in_group:
                self.db.execute(
                    "INSERT INTO alignment_asked (item_id, member_id, outbox_id) VALUES (?, ?, ?)",
                    (item_id, person_id, result.outbox_id if one else None),
                )
            if one is None or (one.id == member.id and not in_group):
                self.db.execute(
                    "UPDATE liaison_items SET outbox_id = ? WHERE id = ?",
                    (result.outbox_id, item_id),
                )
            if result.status == "sent":
                self._delivered(item_id)
        reached = [r for r in results if r.status in ("sent", "queued")]
        if not reached or (len(reached) < 2 and not in_group):
            self.outbox.withdraw(f"alignment:{item_id}:")
            self.db.execute("DELETE FROM liaison_items WHERE id = ?", (item_id,))
            raise ToolFailed("Not asked: they couldn't be reached.")
        result = max(reached, key=lambda r: r.send_after or now)  # when the last one hears
        log.info("Alignment question %s from member %s: %s", item_id, member.id, result.status)
        return item_id, result

    def _open_alignment(self, topic: str) -> dict[str, Any] | None:
        """An unsettled question on this topic (still waiting to go, or not answered yet)."""
        since = to_utc_iso(clock.now() - ALIGNMENT_WAIT)
        for row in self.db.query(
            "SELECT * FROM liaison_items WHERE kind = 'alignment' AND resolved_at IS NULL "
            "AND lower(topic) = lower(?) AND created_at >= ? ORDER BY id",
            (topic, since),
        ):
            if row["delivered_at"] is not None or self.outbox.is_waiting(row["outbox_id"]):
                return row
        return None

    def asked(self, item_id: int) -> list[Member]:
        """Who a question is for."""
        rows = self.db.query("SELECT member_id FROM alignment_asked WHERE item_id = ?", (item_id,))
        ids = {r["member_id"] for r in rows}
        if not rows:  # asked before HH10
            return self.outbox.group_members()
        return [m for m in self.store.list_members() if m.id in ids]

    @staticmethod
    def _choices(item_id: int, options: Sequence[str]) -> list[Button]:
        return [Button(o, ALIGNMENT, {"item": item_id, "choice": i}) for i, o in enumerate(options)]

    async def _show(self, item: dict[str, Any], text: str, buttons: Sequence[Button] = ()) -> None:
        """What's been answered, on every copy of the question."""
        owner = self.store.get_member(item["from_member_id"])
        own = self.db.query(
            "SELECT member_id, outbox_id FROM alignment_asked "
            "WHERE item_id = ? AND outbox_id IS NOT NULL",
            (item["id"],),
        )
        copies = [(self.store.get_member(r["member_id"]), r["outbox_id"], False) for r in own]
        if item["outbox_id"] not in {r["outbox_id"] for r in own}:
            copies.append((owner, item["outbox_id"], True))
        for reader, outbox_id, in_group in copies:
            if outbox_id is None:
                continue
            number = self.outbox.message_id(outbox_id)
            if number is None:  # not gone yet: it says so when it does
                self.outbox.reword(outbox_id, text)
                continue
            await self.outbox.edit(
                reader, number, text, buttons, in_group=in_group, anyone=in_group
            )

    def alignment_said_back(self, item_id: int, result: OutboxResult) -> str:
        asked = [m.id for m in self.asked(item_id)]
        you_all = together(self.store, asked).you_all
        own = self.db.scalar(
            "SELECT COUNT(*) FROM alignment_asked WHERE item_id = ? AND outbox_id IS NOT NULL",
            (item_id,),
        )
        if own:  # HH10: each in their own chat
            if result.send_after is None:
                return f"I've asked {you_all}, each in your own chat."
            return f"I'll ask {you_all}, each in your own chat at a moment that suits."
        if result.status == "sent":
            return f"I've asked {you_all} in {self.group_words}."
        if result.send_after is not None:
            return (
                f"I'll ask {you_all} in {self.group_words} when it's a good moment for {you_all} "
                f"(likely {self._when(result.send_after)})."
            )
        return f"I'll ask {you_all} in {self.group_words} when it's a good moment for {you_all}."

    def answers(self, item_id: int) -> dict[int, int]:
        rows = self.db.query(
            "SELECT member_id, choice FROM alignment_answers WHERE item_id = ?", (item_id,)
        )
        return {r["member_id"]: r["choice"] for r in rows}

    async def on_alignment_button(self, event: InboundEvent) -> None:
        """Someone tapped an option on an alignment question in the group."""
        assert event.button is not None
        payload = event.button.payload
        item = self.db.one(
            "SELECT * FROM liaison_items WHERE id = ? AND kind = 'alignment'",
            (int(payload.get("item", 0)),),
        )
        if item is None or item["resolved_at"] is not None:
            return
        choice = int(payload.get("choice", 0))
        member = event.member
        if all(m.id != member.id for m in self.asked(item["id"])):
            return
        self.db.execute(
            "INSERT INTO alignment_answers (item_id, member_id, choice, answered_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT(item_id, member_id) DO UPDATE SET "
            "choice = excluded.choice, answered_at = excluded.answered_at",
            (item["id"], member.id, choice, to_utc_iso(clock.now())),
        )
        options: list[str] = json.loads(item["options"])
        everyone = self.asked(item["id"])
        answers = self.answers(item["id"])
        question = self._question(item, everyone)
        waiting = [m for m in everyone if m.id not in answers]
        if waiting:
            picked = PICKED_TEXT.format(
                name=member.name,
                option=options[choice],
                waiting=and_list([m.name for m in waiting]),
            )
            if len(everyone) > 2:  # everyone's so far, not only the last tap
                so_far = [m for m in everyone if m.id in answers]
                picked = SO_FAR_TEXT.format(
                    picks="; ".join(f"{m.name}: {options[answers[m.id]]}" for m in so_far),
                    waiting=and_list([m.name for m in waiting]),
                )
            await self._show(item, f"{question}\n\n{picked}", self._choices(item["id"], options))
            return
        picks = {answers[m.id] for m in everyone}
        now = to_utc_iso(clock.now())
        if len(picks) == 1:
            agreed = options[picks.pop()]
            words = (AGREED_TEXT if len(everyone) == 2 else AGREED_ALL_TEXT).format(option=agreed)
            rule_id = await self._propose_rule(member, item["topic"], agreed)
            self.db.execute(
                "UPDATE liaison_items SET resolved_at = ?, outcome = 'agreed', rule_id = ? "
                "WHERE id = ?",
                (now, rule_id, item["id"]),
            )
            if rule_id is not None:
                words += RULE_TEXT
        else:
            listed = "; ".join(f"{m.name}: {options[answers[m.id]]}" for m in everyone)
            words = DIFFERENT_TEXT.format(picks=listed)
            self.db.execute(
                "UPDATE liaison_items SET resolved_at = ?, outcome = 'different' WHERE id = ?",
                (now, item["id"]),
            )
        log.info("Alignment question %s settled", item["id"])
        await self._show(item, f"{question}\n\n{words}")

    def _question(self, item: dict[str, Any], asked: Sequence[Member]) -> str:
        you_all = together(self.store, [m.id for m in asked]).you_all
        return QUESTION_TEXT.format(you_all=you_all, question=item["body"])

    async def settle_old(self) -> int:
        """The daily job: a question a week old settles with the answers it has. Nothing
        changes without everyone's (HH10)."""
        rows = self.db.query(
            "SELECT * FROM liaison_items WHERE kind = 'alignment' AND resolved_at IS NULL "
            "AND created_at < ?",
            (to_utc_iso(clock.now() - ALIGNMENT_WAIT),),
        )
        for item in rows:
            everyone, answers = self.asked(item["id"]), self.answers(item["id"])
            options: list[str] = json.loads(item["options"])
            self.db.execute(
                "UPDATE liaison_items SET resolved_at = ?, outcome = 'different' WHERE id = ?",
                (to_utc_iso(clock.now()), item["id"]),
            )
            picks = "; ".join(
                f"{m.name}: {options[answers[m.id]]}" for m in everyone if m.id in answers
            )
            words = WEEK_TEXT.format(picks=f" ({picks})" if picks else "")
            await self._show(item, f"{self._question(item, everyone)}\n\n{words}")
        return len(rows)

    async def _propose_rule(self, member: Member, topic: str, agreed: str) -> int | None:
        """The agreed choice as a household rule draft, its card to the person whose tap
        settled it (in the group, answering their tap), who can lock it in."""
        from themi.core.rules import RuleError

        rulebook = self.services.rulebook
        if rulebook is None:
            return None
        summary = f"{topic.rstrip('.?')}: {agreed}"
        text = f"{summary} (agreed by everyone asked)"
        try:
            rule = await rulebook.propose(member, summary, text, priority=Priority.REPLY)
        except RuleError as exc:
            log.info("An agreed alignment couldn't become a rule (%s)", exc)
            return None
        return rule.id


def _liaison(ctx: ToolContext) -> Liaison:
    liaison = ctx.services.maybe(keys.liaison)
    assert liaison is not None
    return liaison


@tool(
    "relay_to_partner",
    "Pass a message on to another family member when someone asks ('tell my husband I'll be "
    "home late', 'let Dana know the dog's been fed', 'ask Eli if he wants takeout'). to: "
    "their name from the family list (for a nickname, the name the notes say it's for), or "
    "their own word ('partner') when it could be more than one: the result says who, so you "
    "can ask which. message: the note as they'll read it, with the sender's facts and words "
    "('I'll be home late tonight'; a question stays a question: 'Do you want takeout "
    "tonight?'). urgency: 'urgent' only when they say it's urgent or it can't wait (goes now, "
    "even at night); 'today' when it matters today (goes by early evening); otherwise "
    "'whenever' (their next good moment). A job for the other person ('ask him to take the "
    "bins out') is create_task assigned to them, not this.",
    {
        "to": {"type": "string"},
        "message": {"type": "string"},
        "urgency": {"type": "string", "enum": list(URGENCIES)},
    },
)
async def relay_to_partner(ctx: ToolContext, args: dict[str, Any]) -> str:
    if not ASKS_TO_PASS_ON.search(ctx.request_text.replace("\u2019", "'")):
        raise ToolFailed(
            "Not passed on: their message doesn't ask Themi to pass anything on. Ask them "
            "whether they'd like it passed on."
        )
    liaison = _liaison(ctx)
    recipient = liaison.recipient(ctx.member, args["to"])
    relay, result = await liaison.relay(ctx.member, recipient, args["message"], args["urgency"])
    said = liaison.said_back(recipient, relay, result)
    if result.status == "queued" and relay.urgency != "urgent" and liaison.can_send_now(recipient):
        ctx.cards.append(await liaison.offer_send_now(ctx.member, relay, said))
        return f"{said} They have a Send now button on that message. (note {relay.id})"
    ctx.replies.append(said)
    return f"{said} (note {relay.id})"


@tool(
    "flag_expectation_conflict",
    "When two family members' expectations about the same household thing conflict (one "
    "wants the feeders topped up when half empty, the other only when nearly empty), ask "
    "them all a short two-option question, in the family group or each in their own chat. It "
    "goes when it's a good moment for them. who: the names it's between ('Ada and Cal'), or '' "
    "for everyone here. topic: what it settles, a few words ('How full the feeders should "
    "be'). question: one short, neutral line to all of them. option_a, option_b: the two "
    "choices, a few words each (button labels). Only for a real conflict between them, "
    "never to settle something one person can decide alone.",
    {
        "topic": {"type": "string"},
        "question": {"type": "string"},
        "option_a": {"type": "string"},
        "option_b": {"type": "string"},
        "who": {"type": "string", "default": ""},
    },
)
async def flag_expectation_conflict(ctx: ToolContext, args: dict[str, Any]) -> str:
    liaison = _liaison(ctx)
    who = str(args.get("who") or "").strip()
    people = None
    if who and who.lower() not in EVERYONE:
        named = people_in(who, ctx.member, ctx.services.store)
        if named is None:
            raise ToolFailed(f"Not asked: {who} isn't two or more of the people here.")
        people = {m.id for m in named}
    item_id, result = await liaison.flag_conflict(
        ctx.member,
        args["topic"],
        args["question"],
        (args["option_a"], args["option_b"]),
        people,
    )
    said = liaison.alignment_said_back(item_id, result)
    ctx.replies.append(said)
    return f"{said} (question {item_id})"


# CR8a: the system prompt's rules about this module's feature.
PROMPT_RULES = (
    PromptFragment(
        "liaison.when-someone-asks-how",
        "act",
        150,
        """\
- When someone asks how to deal with a household problem ("how can we stop losing the
  pacifiers?"), talk it through: offer two to four short ideas and let them pick, then ask
  whether any action would help (buying something, a task or routine, raising it with their
  partner) and do only what they agree to. Advice for the family is never a rule for Themi.
  When it's settled, keep a short summary with remember_fact.""",
    ),
    PromptFragment(
        "liaison.nicknames-are-household-notes",
        "act",
        170,
        """\
- Nicknames are household notes that say who calls whom ('Dana calls Eli "Bean"'), so
  everyone's conversations know them; read a nickname from the speaker's side.""",
    ),
    PromptFragment(
        "liaison.asking-themi-to-have",
        "act",
        200,
        """\
- Asking Themi to have someone else here do something ("can you have my husband get the
  pacifier under the ottoman?", "ask him to take the bins out") is a task for them:
  create_task with assign_to their name, so it reaches them as a nudge.""",
    ),
    PromptFragment(
        "liaison.passing-a-message-on",
        "act",
        210,
        """\
- Passing a message on ("tell Bean I love him", "let my husband know I'm running late",
  "ask Dana if they want takeout") is relay_to_partner, never a note. Its reply says when
  it'll reach them; don't promise a time of your own.""",
    ),
)


class LiaisonModule(Module):
    """Passing notes between partners."""

    name = "liaison"
    message_kinds = (
        MessageKind("relay", "receptivity", held_by=("notes",), private=True),
        MessageKind("alignment", "receptivity", held_by=("notes", "burnout"), private=True),
    )
    migrations = Path(__file__).parent / "liaison_schema"
    ownership = own.tables({"alignment_asked": own.member()})
    title = "Passing notes"
    group = TASKS
    icon = icons.MOVE
    summary = "Passes a note from one person here to another, at a good moment."
    outside = STAYS_HOME
    sample = (
        Said("tell Sam I'll be late, it's not urgent", me=True),
        Said("I'll pass that on to Sam at a good moment today, by 6 pm at the latest."),
        Said("Passed on to Sam."),
    )

    def install(self, ctx: ModuleContext) -> None:
        ctx.prompt(*PROMPT_RULES)
        liaison = ctx.provide(Liaison(ctx.services))
        liaison.install()
        ctx.periodic("liaison.settle", timedelta(days=1), liaison.settle_old)
