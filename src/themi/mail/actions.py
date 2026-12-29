"""What the trust tiers run for email actions (staged by triage, prompt 23).

Payloads name the email by its row in `emails` ({"email_id": ...}), so an
action can only touch mail Themi has seen in one of the member's accounts.

- `mail.mark_read`: no longer unread.
- `mail.archive`: out of the inbox (nothing is deleted).
- `mail.unarchive`: back in the inbox (bug #53: an email that shouldn't have gone).
- `mail.label`: add a label by name, creating it if needed.
- `mail.send_reply`: reply in the thread to the sender. A retry never sends
  twice: `MailHub.send` notes each message under its action's key.
- `mail.forward` (F31d, idea #168): the email, forwarded from the account it came to, as
  Gmail forwards (their note, the "Forwarded message" block, the original's text and
  attachments). The same idempotency as replies.

The rest can be repeated, so a retry is harmless.
"""

from __future__ import annotations

import html
from collections.abc import Callable
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

from themi.autonomy import ExecutionContext, Executor, ExecutorRegistry
from themi.mail.hub import EmailNotFound, MailHub

# IN4: what they were called when mail was only Gmail. A card already waiting, a rule already
# saved or an Undo keeps the name it was made with, so both are there.
NAMES = ("mail.", "gmail.")


def install_actions(executors: ExecutorRegistry, hub: MailHub) -> None:
    def action(name: str) -> Callable[[Executor], Executor]:
        def register(run: Executor) -> Executor:
            for prefix in NAMES:
                executors.register(prefix + name)(run)
            return run

        return register

    def email_for(payload: dict[str, Any], ctx: ExecutionContext) -> dict[str, Any]:
        row = hub.email(int(payload["email_id"]))
        if row is None:
            raise EmailNotFound(f"email {payload['email_id']} is gone (account unlinked?)")
        account = hub.store.get_linked_account(row["account_id"])
        if account.member_id != ctx.member.id:
            raise PermissionError("that email belongs to someone else's account")
        return row

    @action("mark_read")
    async def mark_read(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        row = email_for(payload, ctx)
        await hub.mark_read(row["id"])
        return f"Marked read: {row['subject'] or 'an email'}"

    @action("archive")
    async def archive(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        row = email_for(payload, ctx)
        await hub.archive(row["id"])
        return f"Archived: {row['subject'] or 'an email'}"

    @action("unarchive")
    async def unarchive(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        row = email_for(payload, ctx)
        await hub.put_back(row["id"])
        return f"Back in the inbox: {row['subject'] or 'an email'}"

    @action("label")
    async def label(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        row = email_for(payload, ctx)
        name = str(payload["label"]).strip()
        await hub.label(row["id"], name)
        return f"Labelled {name}: {row['subject'] or 'an email'}"

    @action("send_reply")
    async def send_reply(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        row = email_for(payload, ctx)
        if hub.sent(ctx.idempotency_key):
            return f"Reply already sent to {row['from_address']}"
        account = hub.store.get_linked_account(row["account_id"])
        message = reply_message(row, account.address, str(payload["body"]))
        await hub.send(ctx.idempotency_key, account.id, message, row["thread_id"])
        return f"Reply sent to {row['from_address']}"

    @action("forward")
    async def forward(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        row = email_for(payload, ctx)
        subject = row["subject"] or "an email"
        who = str(payload.get("to_name") or payload["to"])
        if hub.sent(ctx.idempotency_key):
            return f"Forwarded to {who}: {subject}."
        account = hub.store.get_linked_account(row["account_id"])
        raw = await hub.original(row["id"])
        if raw is None:
            title = hub.service_of(account).title
            raise EmailNotFound(f"that email isn't in {title} any more")
        message, left_out = forward_message(
            raw, account.address, str(payload["to"]), str(payload.get("note") or "")
        )
        await hub.send(ctx.idempotency_key, account.id, message)
        dropped = f" Left out, too big to send: {', '.join(left_out)}." if left_out else ""
        return f"Forwarded to {who}: {subject}.{dropped}"


MAX_ATTACHMENTS = 24 * 1024 * 1024  # under Gmail's 25 MB for the whole message
FORWARDED = "---------- Forwarded message ---------"


def forward_message(
    raw: bytes, from_address: str, to: str, note: str
) -> tuple[EmailMessage, list[str]]:
    """The forward of an original (as it was sent), and the names of any
    attachments left out for size."""
    original = message_from_bytes(raw, policy=policy.default)
    assert isinstance(original, EmailMessage)
    subject = str(original.get("Subject") or "")
    header = [FORWARDED]
    for name in ("From", "Date", "Subject", "To", "Cc"):
        if original.get(name):
            header.append(f"{name}: {original[name]}")
    plain = original.get_body(preferencelist=("plain",))
    rich = original.get_body(preferencelist=("html",))
    text = plain.get_content() if plain is not None else ""
    lead = f"{note.strip()}\n\n" if note.strip() else ""
    message = EmailMessage()
    message["From"] = from_address
    message["To"] = to
    message["Subject"] = subject if subject.lower().startswith("fwd:") else f"Fwd: {subject}"
    message.set_content(lead + "\n".join(header) + "\n\n" + text)
    if rich is not None:
        top = (html.escape(note.strip()) + "<br><br>") if note.strip() else ""
        block = "<br>".join(html.escape(line) for line in header)
        message.add_alternative(
            f"<div>{top}{block}<br><br></div>{rich.get_content()}", subtype="html"
        )
    left_out: list[str] = []
    total = 0
    for part in original.iter_attachments():
        data = part.get_payload(decode=True)
        name = part.get_filename() or "attachment"
        if not isinstance(data, bytes):
            continue
        if total + len(data) > MAX_ATTACHMENTS:
            left_out.append(name)
            continue
        total += len(data)
        main, sub = part.get_content_type().split("/", 1)
        message.add_attachment(data, maintype=main, subtype=sub, filename=name)
    return message, left_out


def reply_message(row: dict[str, Any], from_address: str, body: str) -> EmailMessage:
    subject = row["subject"] or ""
    message = EmailMessage()
    message["From"] = from_address
    message["To"] = formataddr((row["from_name"], row["from_address"]))
    message["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    if row["message_id_header"]:
        message["In-Reply-To"] = row["message_id_header"]
        message["References"] = row["message_id_header"]
    message.set_content(body)
    return message
