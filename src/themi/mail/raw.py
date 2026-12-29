"""Turn an email as it was sent (RFC 5322) into Themi's (IN8a). For every service that hands
over the original: IMAP now, Outlook next.

Mail in the wild breaks the rules, so nothing in here raises for what an email says: a header
that can't be read is empty, and an unknown alphabet is read as UTF-8.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.message import Message as AnyMessage
from email.utils import getaddresses, parseaddr
from typing import Any

from themi.mail.message import Attachment, Message, readable

SNIPPET = 200
_ID = re.compile(r"<[^<>\s]+>")


def _header(message: AnyMessage[Any, Any], name: str) -> str:
    try:
        value = message.get(name)
        return " ".join(str(value).split()) if value is not None else ""
    except Exception:  # the parser's own, for a header it can't take apart
        raw = next((v for k, v in message.raw_items() if k.lower() == name.lower()), "")
        return " ".join(str(raw).encode("utf-8", "replace").decode().split())


def _walk(part: AnyMessage[Any, Any]) -> Iterator[AnyMessage[Any, Any]]:
    """The parts, but not those of a message attached to this one."""
    yield part
    if part.is_multipart() and part.get_content_type() != "message/rfc822":
        for child in part.iter_parts() if isinstance(part, EmailMessage) else []:
            yield from _walk(child)


def _bytes(part: AnyMessage[Any, Any]) -> bytes:
    try:
        found = part.get_payload(decode=True)
    except Exception:
        return b""
    return found if isinstance(found, bytes) else b""


def _text(part: AnyMessage[Any, Any]) -> str:
    raw = _bytes(part)
    try:
        return raw.decode(part.get_content_charset() or "utf-8", errors="replace")
    except LookupError:  # an unknown charset name
        return raw.decode("utf-8", errors="replace")


def _filename(part: AnyMessage[Any, Any]) -> str:
    try:
        return part.get_filename() or ""
    except Exception:
        return "attachment"


def read_raw(
    raw: bytes, *, id: str, received_at: datetime, in_inbox: bool, unread: bool
) -> Message:
    message = message_from_bytes(raw, policy=policy.default)
    name, address = parseaddr(_header(message, "From"))
    recipients = getaddresses([_header(message, "To"), _header(message, "Cc")])
    plain = html = ""
    attachments: list[Attachment] = []
    for part in _walk(message):
        kind, filename = part.get_content_type(), _filename(part)
        if filename or kind == "message/rfc822":
            size = len(_bytes(part)) if not part.is_multipart() else len(bytes(part))
            attachments.append(Attachment(filename or "message.eml", kind, size))
        elif kind == "text/plain" and not plain:
            plain = _text(part)
        elif kind == "text/html" and not html:
            html = _text(part)
    text, tracking = readable(plain, html, "", address.lower())
    message_id = _header(message, "Message-ID")
    # The first message it follows names the conversation, for services that have none
    before = _ID.findall(_header(message, "References") or _header(message, "In-Reply-To"))
    return Message(
        id=id,
        thread_id=before[0] if before else message_id or id,
        from_address=address.lower(),
        from_name=name,
        to=tuple(a.lower() for _, a in recipients if a),
        subject=_header(message, "Subject"),
        snippet=" ".join(text.split())[:SNIPPET],
        text=text,
        attachments=tuple(attachments),
        received_at=received_at,
        message_id_header=message_id,
        tracking=tracking,
        in_inbox=in_inbox,
        unread=unread,
    )
