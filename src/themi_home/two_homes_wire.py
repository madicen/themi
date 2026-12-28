"""HH15 (Themi Two Homes Plan): what goes between a child's two homes. Every message, and every
answer, is signed by the Themi that wrote it and good for five minutes; an answer names the
message it's for. What the other home writes is data: `plain` is all of it that's ever shown.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

from themi import clock
from themi.localtime import to_utc_iso
from themi.migration import crypto
from themi.migration.pairing import Identity

PATH = "/two-homes"
FRESH = timedelta(minutes=5)
WAIT = 30.0  # seconds for the other home to answer (Michael, 2026-12-28)
MOST = 1_000_000  # bytes in a message

Send = Callable[[str, dict[str, Any], float], Awaitable[dict[str, Any]]]


class HomesError(Exception):
    """Said to the guardian as it is."""


class Unreachable(HomesError):
    """No answer, or none that can be trusted. Never why, or whether anyone's there."""


def _bytes(body: dict[str, Any]) -> bytes:
    return json.dumps({k: v for k, v in body.items() if k != "signature"}, sort_keys=True).encode()


def signed(me: Identity, what: str, link: str, data: dict[str, Any], to: str = "") -> dict:
    """A message: `to` is the signature of the one it answers."""
    body: dict[str, Any] = {
        "what": what, "link": link, "data": data, "to": to,
        "from": me.sign_public, "at": to_utc_iso(clock.now()),
    }  # fmt: skip
    body["signature"] = crypto.sign(me.sign_private, _bytes(body))
    return body


def checked(body: Any, key: str = "") -> dict[str, Any]:
    """The message's data, once its signature (by `key`, or the key it names) and time check
    out; HomesError otherwise."""
    try:
        if key and body["from"] != key:
            raise HomesError("That isn't signed by the other home.")
        crypto.verify(str(body["from"]), _bytes(body), str(body["signature"]))
        at, data = datetime.fromisoformat(str(body["at"])), body["data"]
        if at.tzinfo is None or not isinstance(data, dict):
            raise ValueError
    except crypto.CryptoError as exc:
        raise HomesError("That isn't signed by the other home.") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HomesError("That isn't a message between homes.") from exc
    if abs(clock.now() - at) > FRESH:
        raise HomesError("That message is too old.")
    return data


def plain(text: Any, most: int = 80) -> str:
    """The other home's words, as one short line."""
    words = " ".join(str(text or "").split())
    return "".join(c for c in words if c.isprintable())[:most]


def home_url(typed: str) -> str:
    """'https://themi.example' from what a guardian typed. Only https: a child's medicines
    never cross in the open."""
    typed = typed.strip()
    parts = urlsplit(typed if "://" in typed else f"https://{typed}")
    try:
        port = parts.port
    except ValueError as exc:
        raise HomesError("That isn't a web address.") from exc
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise HomesError("The other home's address has to start with https://.")
    return f"https://{parts.hostname}" + (f":{port}" if port else "")


async def post(url: str, body: dict[str, Any], wait: float) -> dict[str, Any]:
    """The real send."""
    try:
        async with httpx.AsyncClient(timeout=wait) as client:
            answer = await client.post(url + PATH, json=body)
        found = answer.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise Unreachable("The other home's Themi can't be reached.") from exc
    if not isinstance(found, dict):
        raise Unreachable("The other home's Themi can't be reached.")
    return found
