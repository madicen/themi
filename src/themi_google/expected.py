"""Expected emails and anomalies: the Tier 3 override for email.

An expected email is a recurring message someone counts on (the PG&E payment
confirmation each month): a sender pattern, an optional subject pattern, a
cadence and some grace days, on one linked inbox.

- Every synced email that matches updates its `last_seen_at` (first-sync mail
  too, so the baseline starts right).
- The `email.expected` job flags one that is overdue past its grace period:
  one alert per missed period, and its category escalates.
- Other anomalies escalate too:
    - an unknown sender inside a trusted pattern: mail that matches an
      expected email, from an address in its domain never seen for it;
    - an unusually large amount in a confirmation, against that sender's
      earlier confirmations, when those are steady (a bill's, not a shop's).
      Amounts are parsed from the text, not taken from the model.
- Escalating only changes an automatic (Tier 2) category: it asks first again
  until someone taps [Resume automatic] (admins) or resumes it on the website.

People set these up in chat ("tell me if the PG&E confirmation doesn't show
up", via `expect_email`) or on the website's My accounts page.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock, region
from themi.accounts import (
    AccountsError,
    Actor,
    InvalidValue,
    LinkedAccount,
    Member,
    NotFound,
    PermissionDenied,
    sender_matches,
    sender_pattern,
)
from themi.accounts.moving import Move
from themi.accounts.store import SystemActor
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.localtime import to_local, to_utc_iso
from themi.mail import EmailReceived, Emails, MailHub
from themi.standard.currency import Money, about, find_money
from themi.storage.db import Database
from themi_google import keys
from themi_google.email_buttons import notice_buttons

if TYPE_CHECKING:
    from themi_google.triage import Verdict

log = logging.getLogger(__name__)

DEFAULT_CATEGORY = "email_mark_read"
AMOUNT_HISTORY = 6  # earlier confirmations compared against
AMOUNT_MIN_HISTORY = 3
AMOUNT_STEADY = 2  # F103f: compared only when the largest of them is at most 2x the smallest
AMOUNT_FACTOR = 1.5  # unusual: above 1.5x the usual amount...
AMOUNT_MIN_JUMP_CENTS = 2000  # ...and at least $20 more
RECHECK = "recheck"  # F50b: an amount stored as dollars that looks foreign, to read again

OVERDUE_TEXT = (
    "{name} hasn't shown up in {address} yet. It usually comes every {cadence}; "
    "the last one arrived {last}."
)
UNKNOWN_SENDER_TEXT = (
    "An email that looks like {name} came from an address not seen for it before: {sender}, "
    '"{subject}". Worth a look that it\'s genuine before trusting it.'
)
AMOUNT_TEXT = (
    'A confirmation from {sender} shows {amount}, well above the usual {usual}: "{subject}".'
)
PAUSED_TEXT = ' "{label}" is back to asking first until it\'s resumed.'
PAUSED_NOT_ADMIN_TEXT = (
    ' "{label}" is back to asking first; an admin can resume it from the website\'s Trust page.'
)
RESUMED_TEXT = '"{label}" is automatic again.'
ALREADY_RESUMED_TEXT = '"{label}" was already resumed.'

_AMOUNT_WORDS = re.compile(
    r"\b(total|amount|paid|payment|charged|balance|due|your pledge|you pledged)\b", re.I
)
# Said after a figure, it's a project's or someone else's: "$336,444 pledged", "$2,000
# goal" (bug #145, Kickstarter's emails list other projects' totals like that).
_NOT_PAID_AFTER = re.compile(r"^[\W_]{0,25}(pledged|goal|raised|funded|backers)\b", re.I)


@dataclass(frozen=True)
class ExpectedEmail:
    id: int
    account_id: int
    name: str
    sender_pattern: str
    subject_pattern: str
    cadence_days: int
    grace_days: int
    category: str
    known_senders: tuple[str, ...]
    last_seen_at: datetime | None
    last_alerted_at: datetime | None
    created_at: datetime

    def matches(self, address: str, subject: str) -> bool:
        if not sender_matches(self.sender_pattern, address):
            return False
        return self.subject_pattern.lower() in subject.lower()

    def missed_period(self, now: datetime) -> datetime | None:
        """When the current missed period began (due date plus grace), or None if on time."""
        cadence = timedelta(days=self.cadence_days)
        first_miss = (
            (self.last_seen_at or self.created_at) + cadence + timedelta(days=self.grace_days)
        )
        if now < first_miss:
            return None
        return first_miss + cadence * ((now - first_miss) // cadence)


def _expected_from_row(row: dict[str, Any]) -> ExpectedEmail:
    def when(value: str | None) -> datetime | None:
        return datetime.fromisoformat(value) if value else None

    return ExpectedEmail(
        id=row["id"],
        account_id=row["account_id"],
        name=row["name"],
        sender_pattern=row["sender_pattern"],
        subject_pattern=row["subject_pattern"],
        cadence_days=row["cadence_days"],
        grace_days=row["grace_days"],
        category=row["category"],
        known_senders=tuple(json.loads(row["known_senders"])),
        last_seen_at=when(row["last_seen_at"]),
        last_alerted_at=when(row["last_alerted_at"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _amounts(text: str) -> list[tuple[bool, Money]]:
    """Every amount in the text, with its currency (F50b), and whether a payment word comes
    just before it. A figure followed by "pledged" or "goal" isn't counted."""
    found: list[tuple[bool, Money]] = []
    for amount in find_money(text):
        before = text[max(0, amount.start - 40) : amount.start]
        if _NOT_PAID_AFTER.search(text[amount.end : amount.end + 40]):
            continue
        found.append((bool(_AMOUNT_WORDS.search(before)), amount.money))
    return found


def parse_money(text: str) -> Money | None:
    """The amount an email says was paid, with its currency: the largest one next to a word
    like "total" or "paid". None without one: the largest figure in an email was a
    project's total pledged, not the reader's pledge (bug #145)."""
    labelled = [money for near, money in _amounts(text) if near]
    return max(labelled, key=lambda m: m.value, default=None)


def paid_money(said: str, text: str) -> Money | None:
    """The amount triage read as paid ("HK$ 816.00"), kept only when that figure is in the
    email in the same currency: the model can't make one up."""
    given = find_money(said)
    if not given:
        return None
    money = given[0].money
    return money if money in {f.money for f in find_money(text)} else None


def parse_amount(text: str) -> int | None:
    """`parse_money`, in cents, for an amount in the household's currency; None for any other."""
    money = parse_money(text)
    return money.cents if money is not None and not money.foreign else None


def paid_amount(said: str, text: str) -> int | None:
    """`paid_money`, in cents, for an amount in the household's currency; None for any other."""
    money = paid_money(said, text)
    return money.cents if money is not None and not money.foreign else None


def in_home(cents: int) -> str:
    return region.money(cents)


def cadence_words(days: int) -> str:
    named = {1: "day", 7: "week", 14: "two weeks", 30: "month", 31: "month", 90: "three months"}
    if days in named:
        return named[days]
    if days in (365, 366):
        return "year"
    return f"{days} days"


class ExpectedEmails:
    def __init__(self, services: Services, mail: MailHub) -> None:
        self.services = services
        self.mail = mail
        self.store = services.store
        self.db = services.store.db
        self.moves = services.get(keys.account_moves)

    def install(self) -> None:
        s = self.services
        s.provide(keys.expected, self)
        self.moves.carries(ExpectedAlong(self.db))  # IN14
        s.store.money_kept.append(Emails(self.db).any_amount)  # HH12
        self.mail.listeners.append(self.on_email)
        if s.maybe(keys.triage) is not None:
            s.get(keys.triage).verdict_listeners.append(self.on_triaged)
        s.button_handlers["resume_automatic"] = self.on_resume_button
        s.own_screen_buttons.add("resume_automatic")  # CH4
        s.tools.register(expect_email)
        s.tools.register(list_expected_emails)
        s.tools.register(forget_expected_email)

    # ----- managing them -----------------------------------------------------

    def get(self, expected_id: int) -> ExpectedEmail:
        row = self.db.one("SELECT * FROM expected_emails WHERE id = ?", (expected_id,))
        if row is None:
            raise NotFound(f"no expected email {expected_id}")
        return _expected_from_row(row)

    def for_account(self, account_id: int) -> list[ExpectedEmail]:
        rows = self.db.query(
            "SELECT * FROM expected_emails WHERE account_id = ? ORDER BY name", (account_id,)
        )
        return [_expected_from_row(r) for r in rows]

    def for_member(self, member: Member) -> list[ExpectedEmail]:
        rows = self.db.query(
            "SELECT x.* FROM expected_emails x JOIN linked_accounts a ON a.id = x.account_id "
            "WHERE a.member_id = ? ORDER BY x.name",
            (member.id,),
        )
        return [_expected_from_row(r) for r in rows]

    def _own_account(self, actor: Actor, account_id: int) -> LinkedAccount:
        account = self.store.get_linked_account(account_id)
        if not isinstance(actor, SystemActor) and actor.id != account.member_id:
            raise PermissionDenied("expected emails can only be set on their own inboxes")
        return account

    def add(
        self,
        actor: Actor,
        account_id: int,
        *,
        name: str,
        sender: str,
        subject: str = "",
        cadence_days: int = 30,
        grace_days: int = 3,
        category: str = DEFAULT_CATEGORY,
    ) -> ExpectedEmail:
        self._own_account(actor, account_id)
        line = self.moves.together(account_id)  # IN14: where that inbox's mail comes now
        account_id = line[0]
        name = " ".join(name.split())
        if not name:
            raise InvalidValue("an expected email needs a name")
        if not 1 <= cadence_days <= 400:
            raise InvalidValue("how often it comes should be between 1 and 400 days")
        if not 0 <= grace_days <= 60:
            raise InvalidValue("the grace period should be between 0 and 60 days")
        if self.services.autonomy.category(category).capped:
            raise InvalidValue("that category always asks first, so it has nothing to protect")
        pattern = sender_pattern(sender)
        subject = " ".join(subject.split())
        if self.db.one(
            "SELECT 1 FROM expected_emails WHERE account_id = ? AND name = ?", (account_id, name)
        ):
            raise InvalidValue(f"{name!r} is already expected in that inbox")
        expected_id = self.db.execute(
            "INSERT INTO expected_emails (account_id, name, sender_pattern, subject_pattern, "
            "cadence_days, grace_days, category, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                account_id,
                name,
                pattern,
                subject,
                cadence_days,
                grace_days,
                category,
                to_utc_iso(clock.now()),
            ),
        )
        expected = self.get(expected_id)
        # Mail already here (a first sync, say) sets the baseline.
        for row in self.db.query(
            "SELECT from_address, subject, received_at FROM emails WHERE account_id "
            f"IN ({', '.join('?' for _ in line)}) ORDER BY received_at",
            tuple(line),
        ):
            if expected.matches(row["from_address"], row["subject"]):
                expected = self._seen(expected, row["from_address"], row["received_at"])
        return expected

    def remove(self, actor: Actor, expected_id: int) -> ExpectedEmail:
        expected = self.get(expected_id)
        self._own_account(actor, expected.account_id)
        self.db.execute("DELETE FROM expected_emails WHERE id = ?", (expected_id,))
        return expected

    def _seen(self, expected: ExpectedEmail, address: str, received_at: str) -> ExpectedEmail:
        known = list(expected.known_senders)
        if address.lower() not in known:
            known.append(address.lower())
        received = datetime.fromisoformat(received_at)
        last_seen = max(filter(None, [expected.last_seen_at, received]))
        self.db.execute(
            "UPDATE expected_emails SET known_senders = ?, last_seen_at = ? WHERE id = ?",
            (json.dumps(known), to_utc_iso(last_seen), expected.id),
        )
        return self.get(expected.id)

    def _came_as_a_copy(self, expected: ExpectedEmail) -> ExpectedEmail:
        """IN3b: `on_email` hears of a message once, for the first inbox it reached. This is
        the one it's expected in, if that was the second."""
        for row in self.db.query(
            "SELECT from_address, subject, received_at FROM emails WHERE account_id = ? "
            "AND copy_of IS NOT NULL ORDER BY received_at",
            (expected.account_id,),
        ):
            if expected.matches(row["from_address"], row["subject"]):
                expected = self._seen(expected, row["from_address"], row["received_at"])
        return expected

    # ----- incoming mail -------------------------------------------------------

    async def on_email(self, event: EmailReceived) -> None:
        row = self.db.one(
            "SELECT from_name, from_address, subject, received_at FROM emails WHERE id = ?",
            (event.email_id,),
        )
        if row is None:
            return
        address = row["from_address"].lower()
        # IN14: what's expected at an inbox they're moving away from is expected at the new one
        for expected in self.for_account(self.moves.now_at(event.account.id)):
            if not expected.matches(address, row["subject"]):
                continue
            unknown = (
                expected.sender_pattern.startswith("@")
                and bool(expected.known_senders)
                and address not in expected.known_senders
            )
            self._seen(expected, address, row["received_at"])
            if unknown and not event.initial:
                sender = f"{row['from_name']} <{address}>" if row["from_name"] else address
                await self._anomaly(
                    event.account,
                    expected.category,
                    f"{expected.name} came from a new address ({address})",
                    UNKNOWN_SENDER_TEXT.format(
                        name=expected.name, sender=sender, subject=row["subject"]
                    ),
                    dedupe_key=f"expected-sender:{event.email_id}",
                )

    async def on_triaged(
        self, member: Member, account: LinkedAccount, row: dict[str, Any], verdict: Verdict
    ) -> None:
        """Confirmations: record the amount, and flag one far above that sender's usual."""
        if verdict.category != "confirmation":
            return
        text = f"{row['subject']}\n{row['body_text']}"
        # Triage's figure for what the reader paid, if it's in the email; "" is none (a
        # project reaching its goal, bug #145). Without one, the labelled amount.
        said = verdict.amount_paid
        money = paid_money(said, text) if said else None
        if money is None and (said is None or said.strip()):
            money = parse_money(text)
        if money is None:
            return
        amount = await self._record(row, money)
        if row["initial"] or amount is None:
            return
        line = self.moves.together(account.id)
        earlier = [
            r["amount_cents"]
            for r in self.db.query(
                "SELECT amount_cents FROM emails WHERE account_id "
                f"IN ({', '.join('?' for _ in line)}) AND from_address = ? AND copy_of IS NULL "
                "AND category = 'confirmation' AND amount_cents > 0 AND id != ? "
                "AND (currency IS NULL OR currency != ?) "
                "ORDER BY received_at DESC LIMIT ?",
                (*line, row["from_address"], row["id"], RECHECK, AMOUNT_HISTORY),
            )
        ]
        if len(earlier) < AMOUNT_MIN_HISTORY:
            return
        if max(earlier) > min(earlier) * AMOUNT_STEADY:
            return  # F103f (bug #357): a shop's totals vary, so none of them is unusual
        usual = int(statistics.median(earlier))
        if amount <= max(usual * AMOUNT_FACTOR, usual + AMOUNT_MIN_JUMP_CENTS):
            return
        shown = f"{money.words()} (about {about(amount)})" if money.foreign else in_home(amount)
        await self._anomaly(
            account,
            DEFAULT_CATEGORY,
            f"an unusually large amount ({shown}) from {row['from_address']}",
            AMOUNT_TEXT.format(
                sender=row["from_name"] or row["from_address"],
                amount=shown,
                usual=in_home(usual),
                subject=row["subject"],
            ),
            dedupe_key=f"expected-amount:{row['id']}",
            email=row,
        )

    async def _record(self, row: dict[str, Any], money: Money) -> int | None:
        """Keep an email's amount: in the household's currency, converted at its day's rate
        when it's in another (F50b), or None (and not compared) when there's no rate."""
        amount: int | None = money.cents
        if money.foreign:
            converter = self.services.maybe(keys.currency)
            day = datetime.fromisoformat(row["received_at"]).date()
            amount = await converter.to_home(money, day) if converter else None
        Emails(self.db).set_amount(
            row["id"], amount, money.currency if money.foreign else None,
            money.words() if money.foreign else None,
        )  # fmt: skip
        return amount

    async def recheck_amounts(self) -> int:
        """F50b's migration marked the confirmations whose amount was read as dollars but
        looks foreign: read again, with the currency. Returns how many were read."""
        rows = self.db.query("SELECT * FROM emails WHERE currency = ? ORDER BY id", (RECHECK,))
        for row in rows:
            text = f"{row['subject']}\n{row['body_text']}"
            money = paid_money(row["summary"] or "", text) or parse_money(text)
            if money is None:
                Emails(self.db).no_amount(row["id"])
                continue
            await self._record(row, money)
        return len(rows)

    # ----- overdue ---------------------------------------------------------------

    async def check_overdue(self) -> int:
        """Scheduler job: alert once per missed period. Returns how many were flagged."""
        now = clock.now()
        family = self.store.get_family()
        timezone = family.timezone if family else "UTC"
        flagged = 0
        for row in self.db.query("SELECT * FROM expected_emails ORDER BY id"):
            expected = _expected_from_row(row)
            if self.moves.now_at(expected.account_id) != expected.account_id:
                continue  # IN14: one of the same name is expected at the new inbox
            since = expected.missed_period(now)
            if since is None or self._came_as_a_copy(expected).missed_period(now) is None:
                continue
            if expected.last_alerted_at is not None and expected.last_alerted_at >= since:
                continue
            account = self.store.get_linked_account(expected.account_id)
            last = (
                to_local(expected.last_seen_at, timezone).strftime("on %B %-d")
                if expected.last_seen_at
                else "before Themi started watching"
            )
            self.db.execute(
                "UPDATE expected_emails SET last_alerted_at = ? WHERE id = ?",
                (to_utc_iso(now), expected.id),
            )
            await self._anomaly(
                account,
                expected.category,
                f"{expected.name} is overdue",
                OVERDUE_TEXT.format(
                    name=expected.name[:1].upper() + expected.name[1:],
                    address=account.address,
                    cadence=cadence_words(expected.cadence_days),
                    last=last,
                ),
                dedupe_key=f"expected-overdue:{expected.id}:{to_utc_iso(since)}",
            )
            flagged += 1
        return flagged

    # ----- escalating ------------------------------------------------------------

    async def _anomaly(
        self,
        account: LinkedAccount,
        category: str,
        reason: str,
        text: str,
        *,
        dedupe_key: str,
        email: dict[str, Any] | None = None,
    ) -> None:
        autonomy = self.services.autonomy
        member = self.store.get_member(account.member_id)
        current = autonomy.category(category)
        buttons: list[Button] = []
        if autonomy.granted(category, member):
            if not current.escalated:
                autonomy.escalate(category, reason)
            if member.is_admin:
                text += PAUSED_TEXT.format(label=current.label)
                buttons.append(
                    Button("Resume automatic", "resume_automatic", {"category": category})
                )
            else:
                text += PAUSED_NOT_ADMIN_TEXT.format(label=current.label)
        if email is not None:  # F50c: the email's own buttons, then these
            buttons = notice_buttons(self.services, email, text, keep=buttons)
        await self.services.outbox.send(
            member,
            text,
            priority=Priority.NORMAL,
            kind="email",
            buttons=buttons,
            dedupe_key=dedupe_key,
        )

    async def on_resume_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        autonomy = self.services.autonomy
        try:
            category = autonomy.category(str(event.button.payload["category"]))
        except AccountsError:
            return
        if not category.escalated:
            text = ALREADY_RESUMED_TEXT.format(label=category.label)
        else:
            try:
                autonomy.resume(category.name, by=event.member)
            except PermissionDenied:
                await self.services.outbox.send(
                    event.member,
                    "Only an admin can resume an automatic category.",
                    priority=Priority.REPLY,
                )
                return
            text = RESUMED_TEXT.format(label=category.label)
        if event.button.message_id is not None:
            await self.services.outbox.edit(event.member, event.button.message_id, text)


class ExpectedAlong:
    """IN14: what's expected at an inbox goes with it, with when it last came."""

    use = "mail"
    name = "expected_emails"
    title = "Expected emails"

    def __init__(self, db: Database) -> None:
        self.db = db

    def count(self, account: LinkedAccount) -> int:
        return int(
            self.db.scalar(
                "SELECT COUNT(*) FROM expected_emails WHERE account_id = ?", (account.id,)
            )
        )

    def carry(self, old: LinkedAccount, new: LinkedAccount, since: datetime | None) -> list[Any]:
        rows = self.db.query(
            "SELECT id FROM expected_emails WHERE account_id = ? AND name NOT IN "
            "(SELECT name FROM expected_emails WHERE account_id = ?)",
            (old.id, new.id),
        )
        return self._move([r["id"] for r in rows], new)

    def put_back(self, move: Move, old: LinkedAccount, new: LinkedAccount) -> None:
        ids = move.carried(self)
        if not move.was_on:  # and any added while they were moving: nothing else reads there
            rows = self.db.query("SELECT id FROM expected_emails WHERE account_id = ?", (new.id,))
            ids = [r["id"] for r in rows]
        self._move(ids, old)

    def _move(self, ids: list[int], to: LinkedAccount) -> list[int]:
        for expected_id in ids:
            self.db.execute(
                "UPDATE OR IGNORE expected_emails SET account_id = ? WHERE id = ?",
                (to.id, expected_id),
            )
        return ids


# ----- tools: expected emails in conversation --------------------------------------


def _account_for(ctx: ToolContext, inbox: str) -> LinkedAccount | str:
    accounts = [
        a for a in ctx.services.store.linked_accounts(ctx.member.id) if a.enabled and a.has_mail
    ]
    if inbox.strip():
        match = [a for a in accounts if a.address == inbox.strip().lower()]
        return match[0] if match else "That isn't one of this person's linked inboxes."
    accounts = [a for a in accounts if a.watched] or accounts  # IN14: not one moved away from
    if len(accounts) == 1:
        return accounts[0]
    if not accounts:
        return "This person has no linked inbox yet; /link gmail links one."
    return "Which inbox? This person has " + ", ".join(a.address for a in accounts) + "."


def _sender_from(ctx: ToolContext, account: LinkedAccount, sender: str) -> str | None:
    """An address or domain as given, or the domain of recent mail from a sender named so."""
    if "@" in sender or "." in sender:
        return sender
    row = ctx.services.store.db.one(
        "SELECT from_address FROM emails WHERE account_id = ? AND lower(from_name) LIKE ? "
        "ORDER BY received_at DESC LIMIT 1",
        (account.id, f"%{sender.strip().lower()}%"),
    )
    return "@" + row["from_address"].split("@", 1)[1] if row else None


def _describe(expected: ExpectedEmail, address: str) -> str:
    subject = (
        f' with "{expected.subject_pattern}" in the subject' if expected.subject_pattern else ""
    )
    seen = (
        f"last seen {expected.last_seen_at.date().isoformat()}"
        if expected.last_seen_at
        else "not seen yet"
    )
    return (
        f"{expected.name} in {address}: from {expected.sender_pattern}{subject}, every "
        f"{expected.cadence_days} days with {expected.grace_days} days' grace ({seen})"
    )


@tool(
    "expect_email",
    "Watch for a recurring email (like a bill confirmation) and say so if it doesn't show up "
    "on time. Use when someone asks to be told if an email doesn't arrive.",
    {
        "name": {"type": "string", "description": "What it is, e.g. 'the PG&E confirmation'."},
        "sender": {
            "type": "string",
            "description": "The sender's address or domain, or their name as it appears "
            "on earlier mail (e.g. 'PG&E') to look it up.",
        },
        "subject": {
            "type": "string",
            "description": "Words its subject always has, or '' for any subject.",
        },
        "cadence_days": {"type": "integer", "description": "How often it comes: 30 for monthly."},
        "grace_days": {
            "type": "integer",
            "description": "Days of slack after it's due; 3 if unsure.",
        },
        "inbox": {
            "type": "string",
            "description": "The linked Gmail address, or '' if they have only one.",
        },
    },
)
async def expect_email(ctx: ToolContext, args: dict[str, Any]) -> str:
    expected_emails = ctx.services.maybe(keys.expected)
    if expected_emails is None:
        return "Email isn't set up on this server."
    account = _account_for(ctx, str(args.get("inbox") or ""))
    if isinstance(account, str):  # EV: a no is a failure, so the turn knows nothing's watched
        raise ToolFailed(account)
    sender = _sender_from(ctx, account, str(args["sender"]))
    if sender is None:
        raise ToolFailed(
            f"No mail from {args['sender']!r} found in {account.address}; ask for their address."
        )
    try:
        expected = expected_emails.add(
            ctx.member,
            account.id,
            name=str(args["name"]),
            sender=sender,
            subject=str(args.get("subject") or ""),
            cadence_days=int(args["cadence_days"]),
            grace_days=int(args["grace_days"]),
        )
    except AccountsError as exc:
        raise ToolFailed(f"Not saved: {exc}") from exc
    return "Watching for " + _describe(expected, account.address) + "."


@tool("list_expected_emails", "List the recurring emails Themi watches for, for this person.", {})
async def list_expected_emails(ctx: ToolContext, args: dict[str, Any]) -> str:
    expected_emails = ctx.services.maybe(keys.expected)
    if expected_emails is None:
        return "Email isn't set up on this server."
    addresses = {a.id: a.address for a in ctx.services.store.linked_accounts(ctx.member.id)}
    items = expected_emails.for_member(ctx.member)
    if not items:
        return "No expected emails yet."
    return "\n".join("- " + _describe(x, addresses[x.account_id]) for x in items)


@tool(
    "forget_expected_email",
    "Stop watching for one of this person's expected emails.",
    {"name": {"type": "string", "description": "Its name, as list_expected_emails shows it."}},
)
async def forget_expected_email(ctx: ToolContext, args: dict[str, Any]) -> str:
    expected_emails = ctx.services.maybe(keys.expected)
    if expected_emails is None:
        return "Email isn't set up on this server."
    wanted = " ".join(str(args["name"]).split()).lower()
    for expected in expected_emails.for_member(ctx.member):
        if expected.name.lower() == wanted:
            expected_emails.remove(ctx.member, expected.id)
            return f"No longer watching for {expected.name}."
    return "No expected email by that name."
