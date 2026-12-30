"""AP8b: the website's chat as notifications on someone's own phone or computer (web push).

The browser gives Themi an address on its maker's push server (Apple's, Google's, Mozilla's,
Microsoft's) and two keys. What Themi sends there is encrypted for that browser alone (RFC 8291),
so the server passes it on without being able to read it. It does see when something is sent,
roughly how long it is, and which phone it's for.

A notification is a message in the website's chat, once the outbox has sent it there: quiet
hours, daily limits and pauses have already been kept. It isn't sent while the person is
writing in the chat. With Private on this is the one thing that goes outside (Michael,
2026-12-29), for whoever turned it on, and only the push itself (`guard.letting_out`)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from themi import clock
from themi.accounts import AccountStore, Member
from themi.http import tls
from themi.localtime import to_utc_iso
from themi.outside import guard
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

# The push servers of the browsers there are. An address anywhere else is refused, so nobody
# can have Themi post to a server of their choosing.
SERVERS = re.compile(
    r"(?:[a-z0-9-]+\.)*(?:push\.apple\.com|push\.services\.mozilla\.com|notify\.windows\.com)"
    r"|fcm\.googleapis\.com"
)
CONTACT = "https://github.com/madicen/themi"  # who a push server's owner could write to
RECORD = 4096
ROOM = 3_900  # bytes of words: a push is 4096 at most, all told
SHOWN = 1_500  # letters; a phone shows a few lines
KEPT_FOR = timedelta(days=1)  # a phone that's off gets it when it's next on, within this
TOKEN_FOR = timedelta(hours=12)  # push servers allow a day at most
TRY_AGAIN_FOR = timedelta(hours=1)
WRITING = timedelta(minutes=2)  # they've just written in the chat, so they're reading it
PHONES = 10  # a person's, at most

Outcome = str  # "sent", "gone", "refused" or "later"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def _derive(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt, info).derive(secret)


def encrypt(
    words: bytes,
    phone_key: bytes,
    auth: bytes,
    *,
    own: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """RFC 8291: `words` for the browser with these keys. `own` and `salt` are new each time;
    the RFC's example gives its own."""
    own = own or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    theirs = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), phone_key)
    mine = _point(own.public_key())
    shared = own.exchange(ec.ECDH(), theirs)
    keyed = _derive(auth, shared, b"WebPush: info\x00" + phone_key + mine, 32)
    key = _derive(salt, keyed, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _derive(salt, keyed, b"Content-Encoding: nonce\x00", 12)
    head = salt + RECORD.to_bytes(4, "big") + bytes([len(mine)]) + mine
    return head + AESGCM(key).encrypt(nonce, words + b"\x02", None)


@dataclass(frozen=True)
class Address:
    """Where a browser's pushes go, and its keys."""

    url: str
    key: bytes
    auth: bytes

    @property
    def server(self) -> str:
        parts = urlsplit(self.url)
        return f"{parts.scheme}://{parts.netloc}"


def known_server(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return (
            parts.scheme == "https"
            and parts.port in (None, 443)
            and parts.username is None
            and SERVERS.fullmatch(parts.hostname or "") is not None
        )
    except ValueError:
        return False


def read_address(url: str, key: str, auth: str) -> Address | None:
    """What a browser gave, or None when it isn't a push address."""
    try:
        address = Address(url, unb64(key), unb64(auth))
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), address.key)
    except ValueError:
        return None
    if len(url) > 1_000 or len(address.auth) != 16 or not known_server(url):
        return None
    return address


def device_name(agent: str) -> str:
    """What the list calls a browser, from its user agent."""
    for sign, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                       ("Windows", "Windows"), ("Macintosh", "Mac"), ("CrOS", "Chromebook"),
                       ("Linux", "Linux")):  # fmt: skip
        if sign in agent:
            return name
    return "A browser"


def payload(message_id: int, text: str) -> bytes:
    """The notification: the message itself, cut short when it's too long for a push."""
    words = " ".join(text.split(" "))
    length = min(len(words), SHOWN)
    while True:
        shown = words if length == len(words) else words[:length].rstrip() + "…"
        made = json.dumps(
            {"body": shown, "url": f"/chat#m{message_id}", "tag": f"m{message_id}"},
            ensure_ascii=False,
        ).encode()
        if len(made) <= ROOM:
            return made
        length = length * 3 // 4


@dataclass(frozen=True)
class Phone:
    id: int
    member_id: int
    name: str
    added_at: str


class WebPush:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.db = store.db
        self._tokens: dict[str, tuple[str, datetime]] = {}  # push server -> Themi's pass, when
        self._sending: set[asyncio.Task[None]] = set()
        self._wrote: dict[int, datetime] = {}  # member id -> when they last wrote in the chat

    # ----- Themi's key ------------------------------------------------------------------

    def _key(self) -> ec.EllipticCurvePrivateKey:
        kept = self.db.scalar("SELECT private_key FROM web_push_key WHERE id = 1")
        if kept is None:
            made = ec.generate_private_key(ec.SECP256R1())
            pem = made.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            self.db.execute(
                "INSERT OR IGNORE INTO web_push_key (id, private_key) VALUES (1, ?)",
                (self.store.cipher.encrypt(Secret(pem.decode())),),
            )
            kept = self.db.scalar("SELECT private_key FROM web_push_key WHERE id = 1")
        pem = self.store.cipher.decrypt(kept).reveal().encode()
        key = serialization.load_pem_private_key(pem, None)
        assert isinstance(key, ec.EllipticCurvePrivateKey)
        return key

    def public_key(self) -> str:
        """What a browser is given to turn notifications on with."""
        return b64(_point(self._key().public_key()))

    def _pass(self, server: str) -> str:
        """RFC 8292: a short-lived token, signed by Themi's key, for one push server."""
        now = clock.now()
        kept = self._tokens.get(server)
        if kept is not None and now - kept[1] < TOKEN_FOR / 2:
            return kept[0]
        key = self._key()
        claims = {"aud": server, "exp": int((now + TOKEN_FOR).timestamp()), "sub": CONTACT}
        signed = ".".join(
            b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims)
        )
        r, s = decode_dss_signature(key.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
        token = f"{signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
        made = f"vapid t={token}, k={b64(_point(key.public_key()))}"
        self._tokens[server] = (made, now)
        return made

    # ----- whose phones -------------------------------------------------------------------

    def phones(self, member_id: int) -> list[Phone]:
        return [
            Phone(r["id"], r["member_id"], r["name"], r["added_at"])
            for r in self.db.query(
                "SELECT * FROM web_push_phones WHERE member_id = ? ORDER BY id", (member_id,)
            )
        ]

    def names(self) -> set[str]:
        """Everyone Themi's messages ring for, by name."""
        ids = self.db.query("SELECT DISTINCT member_id FROM web_push_phones")
        return {self.store.get_member(r["member_id"]).name for r in ids}

    def turn_on(self, member: Member, address: Address, name: str, session: str) -> int | None:
        """This browser is `member`'s now, whoever had it before. None: too many already."""
        found = _hash(address.url)
        with self.db.transaction():
            self.db.execute("DELETE FROM web_push_phones WHERE address_hash = ?", (found,))
            if len(self.phones(member.id)) >= PHONES:
                return None
            return self.db.execute(
                "INSERT INTO web_push_phones (member_id, name, address, address_hash, "
                "session_hash, added_at) VALUES (?, ?, ?, ?, ?, ?)",
                (member.id, name, self._sealed(address), found, _hash(session),
                 to_utc_iso(clock.now())),
            )  # fmt: skip

    def refresh(self, member: Member, phone_id: int, address: Address, session: str) -> bool:
        """The page was opened on a phone that has them on: its address may have changed. When
        somebody else is signed in there now, theirs stop. Whether they're still on."""
        found = _hash(address.url)
        self.db.execute(
            "DELETE FROM web_push_phones WHERE address_hash = ? AND member_id != ?",
            (found, member.id),
        )
        with self.db.transaction():
            row = self.db.one(
                "SELECT id FROM web_push_phones WHERE id = ? AND member_id = ?",
                (phone_id, member.id),
            )
            if row is None:
                return False
            self.db.execute(
                "DELETE FROM web_push_phones WHERE address_hash = ? AND id != ?", (found, phone_id)
            )
            self.db.execute(
                "UPDATE web_push_phones SET address = ?, address_hash = ?, session_hash = ? "
                "WHERE id = ?",
                (self._sealed(address), found, _hash(session), phone_id),
            )
        return True

    def turn_off(self, member: Member, phone_id: int) -> None:
        self.db.execute(
            "DELETE FROM web_push_phones WHERE id = ? AND member_id = ?", (phone_id, member.id)
        )

    def signed_out(self, session: str) -> None:
        self.db.execute("DELETE FROM web_push_phones WHERE session_hash = ?", (_hash(session),))

    def _sealed(self, address: Address) -> bytes:
        kept = {"url": address.url, "key": b64(address.key), "auth": b64(address.auth)}
        return self.store.cipher.encrypt(Secret(json.dumps(kept)))

    def _address(self, phone_id: int) -> Address | None:
        sealed = self.db.scalar("SELECT address FROM web_push_phones WHERE id = ?", (phone_id,))
        if sealed is None:
            return None
        kept = json.loads(self.store.cipher.decrypt(sealed).reveal())
        return Address(kept["url"], unb64(kept["key"]), unb64(kept["auth"]))

    # ----- sending ------------------------------------------------------------------------

    def wrote(self, member_id: int) -> None:
        """They just wrote or pressed something in the chat."""
        self._wrote[member_id] = clock.now()

    def message(self, member: Member, message_id: int, text: str) -> None:
        """A message of Themi's is in the website's chat. Sent in the background: a push
        server that's slow or down never holds up the message."""
        wrote = self._wrote.get(member.id)
        if wrote is not None and clock.now() - wrote < WRITING:
            return
        phones = self.phones(member.id)
        if not phones:
            return
        task = asyncio.create_task(self._to(phones, message_id, text))
        self._sending.add(task)
        task.add_done_callback(self._sent)

    def _sent(self, task: asyncio.Task[None]) -> None:
        self._sending.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("A notification wasn't sent", exc_info=task.exception())

    async def settle(self) -> None:
        """Wait for what's being sent (tests; stopping)."""
        while self._sending:
            await asyncio.gather(*self._sending, return_exceptions=True)

    async def _to(self, phones: list[Phone], message_id: int, text: str) -> None:
        for phone in phones:
            await self._one(phone.id, message_id, text)

    async def _one(self, phone_id: int, message_id: int, text: str) -> None:
        address = self._address(phone_id)
        if address is None:
            return
        body = encrypt(payload(message_id, text), address.key, address.auth)
        headers = {
            "Authorization": self._pass(address.server),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(int(KEPT_FOR.total_seconds())),
            "Urgency": "high",
        }
        # In a thread of its own, so that only this is let out past Private's guard.
        outcome = await asyncio.to_thread(post, address.url, body, headers)
        if outcome == "gone":
            self.db.execute("DELETE FROM web_push_phones WHERE id = ?", (phone_id,))
        elif outcome == "later":
            self.db.execute(
                "INSERT OR IGNORE INTO web_push_waiting (phone_id, message_id, since) "
                "SELECT id, ?, ? FROM web_push_phones WHERE id = ?",
                (message_id, to_utc_iso(clock.now()), phone_id),
            )
        if outcome != "later":
            self.db.execute(
                "DELETE FROM web_push_waiting WHERE phone_id = ? AND message_id = ?",
                (phone_id, message_id),
            )

    async def try_again(self, unseen: Callable[[int, int], str | None]) -> int:
        """Scheduler job: what couldn't be sent. `unseen`: a member's message by its number,
        None once they've seen it."""
        rows = self.db.query(
            "SELECT w.phone_id, w.message_id, w.since, p.member_id FROM web_push_waiting w "
            "JOIN web_push_phones p ON p.id = w.phone_id ORDER BY w.message_id"
        )
        tried = 0
        for row in rows:
            text = unseen(row["member_id"], row["message_id"])
            old = clock.now() - datetime.fromisoformat(row["since"]) >= TRY_AGAIN_FOR
            if text is None or old:
                self.db.execute(
                    "DELETE FROM web_push_waiting WHERE phone_id = ? AND message_id = ?",
                    (row["phone_id"], row["message_id"]),
                )
                continue
            tried += 1
            await self._one(row["phone_id"], row["message_id"], text)
        return tried


def post(url: str, body: bytes, headers: dict[str, str]) -> Outcome:
    """One push. The address is the browser's secret, so it's never in the log."""
    server = urlsplit(url).hostname or ""
    try:
        with guard.letting_out(server), httpx.Client(verify=tls(), timeout=15) as client:
            answer = client.post(url, content=body, headers=headers)
    except httpx.HTTPError as exc:
        log.info("%s couldn't be reached for a notification (%s)", server, type(exc).__name__)
        return "later"
    if answer.is_success:
        return "sent"
    if answer.status_code in (404, 410):
        return "gone"
    log.warning("%s refused a notification: %s", server, answer.status_code)
    return "later" if answer.status_code == 429 or answer.status_code >= 500 else "refused"
