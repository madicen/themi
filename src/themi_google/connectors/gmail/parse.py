"""Turn a Gmail API message (format=full) into Themi's (`themi.mail.message`).

- Headers: From (address and name), To and Cc, Subject, Message-ID.
- Body: the first text/plain part and the first text/html part; `readable` picks.
- Attachments: listed (name, type, size) but never downloaded.
- Labels: INBOX and UNREAD become `in_inbox` and `unread`, and a category label the name
  of its tab.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from email.utils import getaddresses, parseaddr
from typing import Any

from themi.mail.message import Attachment, Message, readable

# Gmail's tabs other than Primary, by their label. Mail there is already out of the way: only
# Primary counts as the inbox (F16d, Michael: "Gmail's primary inbox is the only one that
# counts").
TABS = {
    "CATEGORY_PROMOTIONS": "promotions",
    "CATEGORY_SOCIAL": "social",
    "CATEGORY_UPDATES": "updates",
    "CATEGORY_FORUMS": "forums",
}


def tab_of(labels: Iterable[str]) -> str:
    """The tab these labels put a message in; empty for Primary."""
    labels = set(labels)
    return next((tab for label, tab in TABS.items() if label in labels), "")


def web_link(address: str, message_id: str) -> str:
    """The email in Gmail on the web, signed in as `address`."""
    return f"https://mail.google.com/mail/u/{address}/#all/{message_id}"


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    return {h["name"].lower(): h.get("value", "") for h in payload.get("headers", [])}


def _decode(data: str | None, charset: str = "utf-8") -> str:
    if not data:
        return ""
    try:
        raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        return ""
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:  # an unknown charset name
        return raw.decode("utf-8", errors="replace")


def _charset(part: dict[str, Any]) -> str:
    content_type = _headers(part).get("content-type", "")
    match = re.search(r'charset="?([\w.-]+)"?', content_type, re.IGNORECASE)
    return match.group(1) if match else "utf-8"


def _walk(part: dict[str, Any]) -> list[dict[str, Any]]:
    parts = [part]
    for child in part.get("parts", []) or []:
        parts.extend(_walk(child))
    return parts


def parse_message(message: dict[str, Any]) -> Message:
    payload = message.get("payload", {})
    headers = _headers(payload)
    name, address = parseaddr(headers.get("from", ""))
    recipients = getaddresses([headers.get("to", ""), headers.get("cc", "")])
    plain = html = ""
    attachments: list[Attachment] = []
    for part in _walk(payload):
        mime = part.get("mimeType", "")
        body = part.get("body", {}) or {}
        if part.get("filename"):
            attachments.append(Attachment(part["filename"], mime, int(body.get("size", 0))))
            continue
        if mime == "text/plain" and not plain:
            plain = _decode(body.get("data"), _charset(part))
        elif mime == "text/html" and not html:
            html = _decode(body.get("data"), _charset(part))
    snippet = message.get("snippet", "")
    labels = tuple(message.get("labelIds", []))
    text, tracking = readable(plain, html, snippet, address.lower())
    internal = int(message.get("internalDate", "0") or 0)
    return Message(
        id=message["id"],
        thread_id=message.get("threadId", message["id"]),
        from_address=address.lower(),
        from_name=name,
        to=tuple(a.lower() for _, a in recipients if a),
        subject=headers.get("subject", ""),
        snippet=snippet,
        text=text,
        attachments=tuple(attachments),
        received_at=datetime.fromtimestamp(internal / 1000, UTC),
        message_id_header=headers.get("message-id", ""),
        tracking=tracking,
        in_inbox="INBOX" in labels,
        unread="UNREAD" in labels,
        tab=tab_of(labels),
        labels=labels,
    )
