"""Noise emails in one message (F16b; ideas #61 and #63, bug #66).

Triage still stages each noise email as `email_archive_noise`, but approvals holds them:
no card each. Instead, at the time the person chose (`members.noise_emails`: once a day
at 6 pm by default, twice a day at noon and 6 pm, or every other day at 6 pm), one message
lists them, with [Archive all] and [Not now]:

    3 emails look like noise:
    - Shop: 20% off
    - ...
    Archive them all? You can also pick on the website, under Emails to archive.

- It's a normal message: the daily limit, quiet hours and pauses hold it like any other.
  A newer one replaces one still waiting to go.
- Before it goes, each email is looked up in Gmail. One no longer in the Primary inbox
  (archived, deleted, filed by hand, or in another of Gmail's tabs, F16d) is left out and
  its offer closed quietly. If Gmail can't be reached, it's listed anyway. A message the
  daily limit is holding is made again at most once an hour, so it stays true.
- [Archive all] (or a bare "yes" to it) archives every one still open and edits the
  message to say so. [Not now] leaves them for the next message.
- The website's "Emails to archive" page lists the same offers, to archive or keep each.

Automatic archiving (F16a: the person's own switch) still runs at once; this only changes
how the asking is done.

WS19: the page groups them by sender, and "Always archive from ..." on a sender is a standing
rule of theirs (`noise_senders`), staged through the trust tiers (`email_archive_sender`):
its mail that looks like noise is archived from then on, before the message is made. An
archive done on the page can be undone: each email goes back to the inbox (`email_keep`).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import field_validator

from themi import clock
from themi.accounts import LinkedAccount, Member
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.accounts.store import NOISE_EMAILS, NotFound
from themi.autonomy import Action, Decision, ExecutionContext
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.prompts import OpenItem, as_data
from themi.core.tools import ToolContext, ToolDeclined, tool
from themi.localtime import time_words, to_utc_iso
from themi_google import keys

if TYPE_CHECKING:
    from themi.accounts.moving import Move
    from themi.core.approvals import ApprovalsUI
    from themi.core.services import AwaitingItem, Services
    from themi.core.services import Decision as ChatDecision
    from themi.mail import MailHub
    from themi.storage.db import Database

log = logging.getLogger(__name__)

CATEGORY = "email_archive_noise"
SENDER_CATEGORY = "email_archive_sender"  # WS19: Always archive from ...
SENDER_EXECUTOR = "noise.always_archive"
NOON, EVENING = time(12), time(18)
SLOTS = {"daily": (EVENING,), "twice": (NOON, EVENING), "every_other_day": (EVENING,)}
SEND_WITHIN = timedelta(hours=3)  # a time missed by more than this (Themi was down) waits
REBUILD_AFTER = timedelta(hours=1)  # a message still held is made again this often (F16d)
IN_TABS_FOR = timedelta(days=7)  # noise in Gmail's tabs counted when nothing's waiting (#74)
MAX_LINES = 15
OPEN_ITEM_LINES = 10  # in the model's open items (#67)

HEADER_ONE = "One email looks like noise:"
HEADER_MANY = "{count} emails look like noise:"
ASK_ONE = "Archive it? You can also pick on the website, under Emails to archive."
ASK_MANY = "Archive them all? You can also pick on the website, under Emails to archive."
ARCHIVED_TEXT = "Archived {count}."
FAILED_TEXT = " {count} didn't go through; they're in /pending to try again."
LATER_TEXT = "Left for now. They'll be in the next one."
NOTHING_LEFT_TEXT = "Those are all taken care of already."


class NoisePreferences(Preferences):
    """CR7b1: when noise emails are offered for archiving, together (F16b)."""

    module: ClassVar[str] = "gmail"
    row: ClassVar[str] = "email"
    row_title: ClassVar[str] = "Emails that look like noise"
    row_intro: ClassVar[str] = (
        "One message lists them, with a button to archive them all. You can also pick on the "
        "Emails to archive page. Emails you've already moved out of your inbox are left out."
    )
    noise_emails: str = setting(
        "daily",
        "Ask me about them, all together,",
        choices={
            "daily": "once a day (6 pm)",
            "twice": "twice a day (noon and 6 pm)",
            "every_other_day": "every other day (6 pm)",
        },
    )

    def said(self) -> str:
        words = {"daily": "Once a day", "twice": "Twice a day"}
        return words.get(self.noise_emails, "Every other day")

    @field_validator("noise_emails")
    @classmethod
    def _noise_emails(cls, value: str) -> str:
        if value not in NOISE_EMAILS:
            raise ValueError("noise emails come once a day, twice a day or every other day")
        return value


@dataclass(frozen=True)
class Waiting:
    """WS19: one email waiting, as the page shows it."""

    action_id: int
    subject: str
    when: str  # "7:02 am" today, "Yesterday", "Fri", "12 Oct"


@dataclass
class Sender:
    """WS19: a sender's emails waiting, together on the page."""

    account_id: int
    address: str
    name: str
    emails: list[Waiting] = field(default_factory=list)


@dataclass(frozen=True)
class SenderRule:
    """WS19: a sender whose noise is always archived."""

    id: int
    account_id: int
    address: str
    name: str


class NoiseDigest:
    def __init__(self, services: Services, approvals: ApprovalsUI, mail: MailHub) -> None:
        self.services = services
        self.approvals = approvals
        self.mail = mail
        self.autonomy = services.autonomy
        self.db = services.store.db

    def install(self) -> None:
        self.services.get(keys.account_moves).carries(NoiseAlong(self.db))  # IN14
        self.approvals.held.add(CATEGORY)
        self.services.button_handlers["noise"] = self.on_button
        self.services.own_screen_buttons.add("noise")  # CH4
        self.services.awaiting_sources.append(self.awaiting_items)
        self.services.open_item_sources.append(self.open_items)
        self.services.tools.register(archive_noise_emails)
        self.services.provide(keys.noise, self)
        self.autonomy.executors.register(SENDER_EXECUTOR)(self._make_rule)

    # ----- what's waiting -------------------------------------------------------------

    def waiting(self, member: Member) -> list[Action]:
        """Their offers to archive that nobody has answered yet, oldest first."""
        return [
            a
            for a in self.autonomy.open_for(member)
            if a.category == CATEGORY and a.status in ("pending", "snoozed")
        ]

    def in_tabs(self, member: Member) -> int:
        """Noise from the last week still in their inbox, but in one of Gmail's other tabs
        (Promotions, Updates...): never offered (F16d), so worth saying when asked (#74)."""
        since = to_utc_iso(clock.now() - IN_TABS_FOR)
        rows = self.db.query(
            "SELECT e.tab, e.account_id FROM emails e "
            "JOIN linked_accounts a ON a.id = e.account_id "
            "WHERE a.member_id = ? AND e.category = 'noise' AND e.in_inbox = 1 "
            "AND e.received_at >= ?",
            (member.id, since),
        )
        return sum(r["tab"] in self.mail.tabs_shown(r["account_id"]) for r in rows)

    def line(self, action: Action) -> str:
        """'Shop: 20% off', from the email itself (the summary as a fallback)."""
        row = self.mail.email(int(action.payload.get("email_id", 0)))
        if row is None:
            return action.summary
        sender = row["from_name"] or row["from_address"]
        return f"{sender}: {row['subject'] or '(no subject)'}"

    async def still_in_inbox(self, actions: list[Action]) -> list[Action]:
        """Leave out (and close) offers for email that's no longer in the inbox (#66)."""
        kept = []
        for action in actions:
            row = self.mail.email(int(action.payload.get("email_id", 0)))
            if row is None:
                await self.autonomy.withdraw(action.id, "That email is gone.")
                continue
            try:
                still = await self.mail.still_in_main_inbox(row["id"])
            except Exception as exc:  # it can't be reached: list it anyway
                log.info("Couldn't check email %s in its inbox (%s)", row["id"], type(exc).__name__)
                kept.append(action)
                continue
            if not still:
                await self.autonomy.withdraw(action.id, "Already out of the inbox.")
                continue
            kept.append(action)
        return kept

    # ----- by sender (WS19) ----------------------------------------------------------

    def by_sender(self, member: Member) -> list[Sender]:
        """What's waiting, a group per sender: the one with the most first, then by name."""
        groups: dict[tuple[int, str], Sender] = {}
        tz = self._tz()
        for action in self.waiting(member):
            row = self.mail.email(int(action.payload.get("email_id", 0)))
            if row is None:
                continue
            key = (row["account_id"], str(row["from_address"]).lower())
            group = groups.setdefault(
                key, Sender(key[0], key[1], row["from_name"] or row["from_address"])
            )
            group.emails.append(
                Waiting(
                    action.id,
                    row["subject"] or "(no subject)",
                    when_words(datetime.fromisoformat(row["received_at"]), tz),
                )
            )
        return sorted(groups.values(), key=lambda g: (-len(g.emails), g.name.lower()))

    def of_sender(self, member: Member, account_id: int, address: str) -> list[int]:
        """Their waiting offers from this sender, in this account."""
        return [
            e.action_id
            for g in self.by_sender(member)
            if g.account_id == account_id and g.address == address.lower()
            for e in g.emails
        ]

    def rules(self, member: Member) -> list[SenderRule]:
        rows = self.db.query(
            "SELECT * FROM noise_senders WHERE member_id = ? ORDER BY name, address", (member.id,)
        )
        return [SenderRule(r["id"], r["account_id"], r["address"], r["name"]) for r in rows]

    async def always_archive(self, member: Member, account_id: int, address: str) -> str:
        """Ask, through the trust tiers, for this sender's noise always to be archived. A
        press on the page is their own decision, so it's made at once unless the tier holds
        it. Their waiting ones from it are archived then too. Returns what to say."""
        account = self._account(account_id)
        if account is None or account.member_id != member.id:
            return "That isn't one of your inboxes."
        address = address.strip().lower()
        row = self.db.one(
            "SELECT from_name FROM emails WHERE account_id = ? AND lower(from_address) = ? "
            "ORDER BY received_at DESC LIMIT 1",
            (account_id, address),
        )
        if row is None:
            return "No email from that sender is here."
        name = row["from_name"] or address
        outcome = await self.autonomy.stage(
            SENDER_CATEGORY,
            member,
            f"Always archive noise from {name} ({address}), in {account.address}",
            {"account_id": account_id, "address": address, "name": name},
            SENDER_EXECUTOR,
            interactive=True,
            requested=True,
        )
        if outcome.action.status != "done":
            return outcome.message
        await self.archive(member, self.of_sender(member, account_id, address))
        return f"Mail from {name} that looks like noise is archived from now on."

    async def _make_rule(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        account = self._account(int(payload["account_id"]))
        if account is None or account.member_id != ctx.member.id:
            raise PermissionError("that inbox belongs to someone else")
        self.db.execute(
            "INSERT OR IGNORE INTO noise_senders (member_id, account_id, address, name, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (
                ctx.member.id,
                account.id,
                str(payload["address"]).lower(),
                str(payload.get("name") or ""),
                to_utc_iso(clock.now()),
            ),
        )
        return f"Noise from {payload.get('name') or payload['address']} is archived from now on"

    def stop_rule(self, member: Member, rule_id: int) -> SenderRule | None:
        """Their rule taken away: that sender's noise is asked about again."""
        found = next((r for r in self.rules(member) if r.id == rule_id), None)
        if found is not None:
            self.db.execute("DELETE FROM noise_senders WHERE id = ?", (rule_id,))
        return found

    async def archive_ruled(self, member: Member) -> int:
        """Their waiting noise from a sender they always archive, archived. Returns how many."""
        ruled = {(r.account_id, r.address) for r in self.rules(member)}
        if not ruled:
            return 0
        ids = [
            e.action_id
            for g in self.by_sender(member)
            if (g.account_id, g.address) in ruled
            for e in g.emails
        ]
        done, _ = await self.archive(member, ids)
        return done

    async def unarchive(self, member: Member, action_ids: list[int]) -> int:
        """Undo on the page: each of these archived ones back in the inbox, through the tiers
        (`email_keep`, as keep_email does). Returns how many were asked for."""
        back = 0
        for action_id in action_ids:
            action = self.autonomy.action(action_id)
            if action.member_id != member.id or action.category != CATEGORY:
                continue
            if action.status != "done":
                continue
            email_id = int(action.payload.get("email_id", 0))
            row = self.mail.email(email_id)
            await self.autonomy.stage(
                "email_keep",
                member,
                f"Back to the inbox: {(row or {}).get('subject') or 'an email'}",
                {"email_id": email_id},
                "mail.unarchive",
                interactive=True,
                requested=True,
            )
            back += 1
        return back

    # ----- the message ------------------------------------------------------------------

    async def run(self) -> int:
        """Scheduler job: send each person's message when their time comes. Returns how many."""
        tz = self._tz()
        now = clock.now().astimezone(tz)
        sent = 0
        for member in self.services.store.list_members():
            await self.archive_ruled(member)  # WS19: Always archive from ...
            if not member.reachable:
                continue
            due = self._due(member, now) or self._stale(member, now)
            if due and await self.send(member):
                sent += 1
        return sent

    def _due(self, member: Member, now: datetime) -> bool:
        last = self._last(member)
        for at in SLOTS.get(
            self.services.store.preferences(member.id, NoisePreferences).noise_emails,
            SLOTS["daily"],
        ):
            due_at = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
            if not due_at <= now < due_at + SEND_WITHIN:
                continue
            if last is not None and last >= due_at:
                return False  # this one went already
            if (
                self.services.store.preferences(member.id, NoisePreferences).noise_emails
                == "every_other_day"
                and last is not None
            ):
                return (now.date() - last.astimezone(now.tzinfo).date()).days >= 2
            return True
        return False

    def _stale(self, member: Member, now: datetime) -> bool:
        """Their latest message is still waiting to go (the daily limit), and was made over
        an hour ago: make it again, so what it lists is still in the inbox."""
        row = self._latest(member)
        if row is None or not row["outbox_id"] or row["answer"] is not None:
            return False
        if datetime.fromisoformat(row["created_at"]) > now - REBUILD_AFTER:
            return False
        return self.services.outbox.is_waiting(row["outbox_id"])

    async def send(self, member: Member) -> bool:
        """List what's waiting, in one message. False (and nothing sent) if nothing is."""
        actions = await self.still_in_inbox(self.waiting(member))
        previous = self._latest(member)
        if previous is not None and previous["outbox_id"] and previous["answer"] is None:
            self.services.outbox.cancel(previous["outbox_id"])  # not gone yet: this replaces it
        now = to_utc_iso(clock.now())
        digest_id = self.db.execute(
            "INSERT INTO noise_digests (member_id, action_ids, created_at) VALUES (?, ?, ?)",
            (member.id, json.dumps([a.id for a in actions]), now),
        )
        if not actions:
            return False
        result = await self.services.outbox.send(
            member,
            self.text(actions),
            priority=Priority.NORMAL,
            kind="email",
            buttons=[
                Button("Archive all", "noise", {"digest": digest_id, "answer": "archive"}),
                Button("Not now", "noise", {"digest": digest_id, "answer": "later"}),
            ],
        )
        self.db.execute(
            "UPDATE noise_digests SET outbox_id = ? WHERE id = ?", (result.outbox_id, digest_id)
        )
        return True

    def text(self, actions: list[Action]) -> str:
        count = len(actions)
        lines = [f"- {self.line(a)}" for a in actions[:MAX_LINES]]
        if count > MAX_LINES:
            lines.append(f"- and {count - MAX_LINES} more")
        if count == 1:
            return "\n".join([HEADER_ONE, *lines, ASK_ONE])
        return "\n".join([HEADER_MANY.format(count=count), *lines, ASK_MANY])

    # ----- answering -----------------------------------------------------------------

    async def archive(self, member: Member, action_ids: list[int]) -> tuple[int, int]:
        """Archive these offers of theirs that are still open: (archived, failed)."""
        done = failed = 0
        for action_id in action_ids:
            action = self.autonomy.action(action_id)
            if action.member_id != member.id or action.status not in ("pending", "snoozed"):
                continue
            await self.approvals.resolve(action_id, Decision.APPROVE, member)
            if self.autonomy.action(action_id).status == "done":
                done += 1
            else:
                failed += 1
        return done, failed

    async def keep(self, member: Member, action_ids: list[int]) -> int:
        """Leave these in the inbox (a no to each). Returns how many."""
        kept = 0
        for action_id in action_ids:
            action = self.autonomy.action(action_id)
            if action.member_id != member.id or action.status not in ("pending", "snoozed"):
                continue
            await self.approvals.resolve(action_id, Decision.DECLINE, member)
            kept += 1
        return kept

    async def answer(self, member: Member, digest_id: int, answer: str) -> str:
        row = self.db.one(
            "SELECT * FROM noise_digests WHERE id = ? AND member_id = ?", (digest_id, member.id)
        )
        if row is None:
            return NOTHING_LEFT_TEXT
        action_ids = json.loads(row["action_ids"])
        listed = [self.autonomy.action(i) for i in action_ids]
        open_ids = [a.id for a in listed if a.status in ("pending", "snoozed")]
        if not open_ids:
            said = NOTHING_LEFT_TEXT
        elif answer == "archive":
            done, failed = await self.archive(member, open_ids)
            said = ARCHIVED_TEXT.format(count=done) + (
                FAILED_TEXT.format(count=failed) if failed else ""
            )
        else:
            said = LATER_TEXT
        self.db.execute(
            "UPDATE noise_digests SET answer = ? WHERE id = ?",
            ("archived" if answer == "archive" else "later", digest_id),
        )
        message_id = self.services.outbox.message_id(row["outbox_id"]) if row["outbox_id"] else None
        if message_id is not None:
            header = self.text(listed).split("\n", 1)[0]
            await self.services.outbox.edit(member, message_id, f"{header}\n{said}")
        return said

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        said = await self.answer(event.member, int(payload["digest"]), str(payload["answer"]))
        if said == NOTHING_LEFT_TEXT:
            await self.services.outbox.send(event.member, said, priority=Priority.REPLY)

    def awaiting_items(self, member: Member) -> list[AwaitingItem]:
        """The latest message, while it's unanswered: a bare "yes" archives them all."""
        from themi.core.services import AwaitingItem

        row = self._latest(member)
        if row is None or row["answer"] is not None or not row["outbox_id"]:
            return []
        message_id = self.services.outbox.message_id(row["outbox_id"])
        if message_id is None:
            return []
        open_ids = [
            i
            for i in json.loads(row["action_ids"])
            if self.autonomy.action(i).status in ("pending", "snoozed")
        ]
        if not open_ids:
            return []

        async def resolve(decision: ChatDecision) -> str:
            answer = "archive" if decision == "yes" else "later"
            return await self.answer(member, row["id"], answer)

        count = len(open_ids)
        return [
            AwaitingItem(
                f"noise:{row['id']}",
                f"Archive {count} email{'s' if count != 1 else ''} that look like noise",
                resolve,
                (message_id,),
            )
        ]

    def open_items(self, member: Member) -> list[OpenItem]:
        """Bug #67: asked "any messages to archive?", the model only saw a queued message
        cut off at 80 characters. The offers waiting, in full (the first few)."""
        actions = self.waiting(member)
        if not actions:
            return []
        lines = [f"- {self.line(a)}" for a in actions[:OPEN_ITEM_LINES]]
        if len(actions) > OPEN_ITEM_LINES:
            lines.append(f"- and {len(actions) - OPEN_ITEM_LINES} more")
        return [
            OpenItem(
                f"Emails that look like noise, {len(actions)} waiting for a yes to archive "
                "(archive_noise_emails archives or keeps them; the website's Emails to "
                "archive page lists them too):\n" + as_data("their inbox", "\n".join(lines))
            )
        ]

    def matching(self, member: Member, which: list[str]) -> list[Action]:
        """Their waiting offers whose sender or subject has any of these words; all, if none."""
        actions = self.waiting(member)
        words = [w.strip().lower() for w in which if w.strip()]
        if not words:
            return actions
        return [a for a in actions if any(w in self.line(a).lower() for w in words)]

    async def refresh(self, member: Member) -> None:
        """After answers from chat: a message still waiting to go is made again (or taken
        back, when nothing's left), so it never lists what's already settled."""
        row = self._latest(member)
        if row is None or not row["outbox_id"] or row["answer"] is not None:
            return
        if self.services.outbox.is_waiting(row["outbox_id"]):
            await self.send(member)

    # ----- small things ---------------------------------------------------------------

    def _account(self, account_id: int) -> LinkedAccount | None:
        try:
            return self.services.store.get_linked_account(account_id)
        except NotFound:
            return None

    def _latest(self, member: Member) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM noise_digests WHERE member_id = ? ORDER BY id DESC LIMIT 1",
            (member.id,),
        )

    def _last(self, member: Member) -> datetime | None:
        row = self._latest(member)
        return datetime.fromisoformat(row["created_at"]) if row else None

    def _tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


def when_words(moment: datetime, tz: ZoneInfo) -> str:
    """WS19: when an email came, short: "7:02 am" today, "Yesterday", "Fri" this week,
    "12 Oct" before that."""
    local = moment.astimezone(tz)
    today = clock.now().astimezone(tz).date()
    days = (today - local.date()).days
    if days <= 0:
        return time_words(local.time())
    if days == 1:
        return "Yesterday"
    if days < 7:
        return f"{local:%a}"
    return f"{local.day} {local:%b}"


# Michael, 18 Dec (EV7): "Are there any messages to archive?" asks which; it doesn't say to
ASKS_WHICH = re.compile(
    r"^\W*(?:are there|is there|any(?:thing)?|what|which|how many|do (?:i|we) have)\b", re.I
)
TOLD_TO = re.compile(
    r"\b(?:archive|clear|get rid of|bin|delete) (?:them|those|these|it|all|everything|the)\b"
    r"|\b(?:yes|go ahead|please do)\b",
    re.IGNORECASE,
)


@tool(
    "archive_noise_emails",
    "Answer the emails that look like noise (in the open items) from chat: archive them in "
    "Gmail, or keep them in the inbox. which: words from the senders or subjects they mean "
    "('the Kickstarter ones', 'LOFT'); empty for all of them.",
    {
        "answer": {"type": "string", "enum": ["archive", "keep"]},
        "which": {"type": "array", "items": {"type": "string"}},
    },
)
async def archive_noise_emails(ctx: ToolContext, args: dict[str, Any]) -> str:
    noise = ctx.services.maybe(keys.noise)
    if noise is None:
        raise ToolDeclined("No emails are waiting to be archived as noise.")
    if not noise.waiting(ctx.member):
        tabs = noise.in_tabs(ctx.member)
        raise ToolDeclined(
            "No emails are waiting to be archived as noise."
            + (
                f" {tabs} that {'looks' if tabs == 1 else 'look'} like noise "
                f"{'is' if tabs == 1 else 'are'} in Gmail's other tabs (Promotions, Updates "
                "and the like), which Themi leaves alone: only the Primary inbox counts. Say "
                "so, so they know why."
                if tabs
                else ""
            )
        )
    actions = noise.matching(ctx.member, list(args["which"]))
    if not actions:
        raise ToolDeclined(
            "None of the emails waiting to be archived match that. Say which ones from the "
            "open items, or all of them."
        )
    said = ctx.request_text  # Michael, 18 Dec (EV7): a question asks first
    if args["answer"] == "archive" and ASKS_WHICH.search(said) and not TOLD_TO.search(said):
        listed = "; ".join(noise.line(a) for a in actions)
        raise ToolDeclined(
            f"Nothing was archived: they asked which are waiting. Name them ({listed}) and "
            "ask whether to archive them; archive only once they say so."
        )
    ids = [a.id for a in actions]
    which = "; ".join(noise.line(a) for a in actions)  # EV7: "Both have been archived": which?
    if args["answer"] == "keep":
        kept = await noise.keep(ctx.member, ids)
        said = f"Kept {kept} in the inbox."
    else:
        done, failed = await noise.archive(ctx.member, ids)
        said = ARCHIVED_TEXT.format(count=done) + (
            FAILED_TEXT.format(count=failed) if failed else ""
        )
    first, rest = said.split(".", 1)  # our own "Archived 2." or "Kept 1 in the inbox."
    senders = " ".join(line.split(": ", 1)[0] for line in which.split("; "))
    ctx.made.append((senders, f"{first}: {which}.{rest}"))  # said unless the reply names them
    await noise.refresh(ctx.member)
    left = len(noise.waiting(ctx.member))
    return said + (f" {left} still waiting." if left else " None left waiting.")


class NoiseAlong:
    """IN14: the senders whose noise is always archived, for the inbox they move to too."""

    use = "mail"
    name = "noise_senders"
    title = "Senders you don't want to hear about"

    def __init__(self, db: Database) -> None:
        self.db = db

    def count(self, account: LinkedAccount) -> int:
        return int(
            self.db.scalar("SELECT COUNT(*) FROM noise_senders WHERE account_id = ?", (account.id,))
        )

    def carry(self, old: LinkedAccount, new: LinkedAccount, since: datetime | None) -> list[Any]:
        rows = self.db.query(
            "SELECT address, name FROM noise_senders WHERE account_id = ? AND created_at >= ? "
            "AND address NOT IN (SELECT address FROM noise_senders WHERE account_id = ?)",
            (old.id, to_utc_iso(since) if since else "", new.id),
        )
        for row in rows:
            self.db.execute(
                "INSERT INTO noise_senders (member_id, account_id, address, name, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (new.member_id, new.id, row["address"], row["name"], to_utc_iso(clock.now())),
            )
        return [row["address"] for row in rows]

    def put_back(self, move: Move, old: LinkedAccount, new: LinkedAccount) -> None:
        for address in move.carried(self):
            self.db.execute(
                "DELETE FROM noise_senders WHERE account_id = ? AND address = ?", (new.id, address)
            )
