"""IN17a: the household's Home Assistant: its address, its token (encrypted), and the machines
and entities an admin chose there.

The token crosses the network as it is over plain `http`, so that's allowed only to an address
at home, checked again each time a connection is opened.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from themi import clock
from themi.accounts import Member, forget_devices
from themi.localtime import to_utc_iso
from themi.outside import Home
from themi.storage.db import Database
from themi.storage.secrets import Cipher, Secret
from themi_home.connectors.homeassistant.link import (
    Connect,
    HomeAssistantError,
    Link,
    TokenRefused,
)

PROVIDER = "home_assistant"
STATE, LEFT, WHY = "state", "left", "why"  # what an entity says of its machine


@dataclass(frozen=True)
class Chosen:
    """One entity an admin chose."""

    machine_id: int
    role: str
    entity_id: str
    missing: bool


@dataclass(frozen=True)
class Machine:
    id: int
    name: str
    appliance: str
    entities: dict[str, Chosen]  # by role


def clean_address(typed: str) -> str:
    """`http(s)://name[:port]`, from what an admin typed. HomeAssistantError with why not."""
    text = typed.strip()
    if "://" not in text:
        text = f"http://{text}"
    try:
        parts = urlsplit(text)
        host, port = parts.hostname, parts.port
    except ValueError:
        host, port, parts = None, None, urlsplit("")
    if not host or parts.scheme not in ("http", "https") or parts.username or " " in host:
        raise HomeAssistantError(
            "That isn't an address. It looks like http://homeassistant.local:8123."
        )
    named = f"[{host}]" if ":" in host else host
    return f"{parts.scheme}://{named}" + (f":{port}" if port else "")


class HomeAssistantAccount:
    def __init__(
        self,
        db: Database,
        cipher: Cipher,
        connect: Connect,
        home: Callable[[], Home] = Home,  # a new one each time, so a name is looked up again
    ) -> None:
        self.db = db
        self.cipher = cipher
        self._connect = connect
        self._home = home

    # ----- the link ------------------------------

    def linked(self) -> bool:
        return self.address() is not None

    def address(self) -> str | None:
        return self.db.scalar("SELECT address FROM home_assistant")

    def problem(self) -> str | None:
        """Why it can't be read until it's linked again."""
        return self.db.scalar("SELECT problem FROM home_assistant")

    def broken(self, why: str) -> bool:
        """Kept once; False when it was known."""
        return bool(
            self.db.update("UPDATE home_assistant SET problem = ? WHERE problem IS NULL", (why,))
        )

    async def link(self, by: Member, address: str, token: str) -> None:
        """Try the address and the token, then keep them. The machines chosen before stay."""
        address, secret = clean_address(address), Secret(token.strip())
        if not token.strip():
            raise HomeAssistantError("Paste the token from Home Assistant.")
        tried = await self._open(address, secret)
        await tried.close()
        self.db.execute(
            "INSERT INTO home_assistant (id, address, token, linked_by, linked_at) "
            "VALUES (1, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET address = excluded.address, "
            "token = excluded.token, problem = NULL, linked_by = excluded.linked_by, "
            "linked_at = excluded.linked_at",
            (address, self.cipher.encrypt(secret), by.id, to_utc_iso(clock.now())),
        )

    async def open(self) -> Link:
        row = self.db.one("SELECT * FROM home_assistant")
        if row is None:
            raise HomeAssistantError("Home Assistant isn't linked.")
        if row["problem"]:
            raise TokenRefused(str(row["problem"]))
        return await self._open(str(row["address"]), self.cipher.decrypt(row["token"]))

    async def _open(self, address: str, token: Secret) -> Link:
        if address.startswith("http://") and not await self._home().check(address):
            raise HomeAssistantError(
                "That address isn't in your home, so it needs to start with https://. Over "
                "plain http, anyone along the way could read the token."
            )
        return await Link.open(self._connect, address, token)

    def unlink(self) -> None:
        with self.db.transaction():
            forget_devices(self.db, PROVIDER)
            self.db.execute("DELETE FROM home_assistant_machines")
            self.db.execute("DELETE FROM home_assistant")

    # ----- what an admin chose there ------------------------------

    def machines(self) -> list[Machine]:
        chosen: dict[int, dict[str, Chosen]] = {}
        for r in self.db.query("SELECT * FROM home_assistant_entities"):
            chosen.setdefault(r["machine_id"], {})[r["role"]] = Chosen(
                r["machine_id"], r["role"], r["entity_id"], r["told_at"] is not None
            )
        return [
            Machine(r["id"], r["name"], r["appliance"], chosen.get(r["id"], {}))
            for r in self.db.query("SELECT * FROM home_assistant_machines ORDER BY id")
        ]

    def add(self, name: str, appliance: str) -> int:
        return self.db.execute(
            "INSERT INTO home_assistant_machines (name, appliance) VALUES (?, ?)",
            (name, appliance),
        )

    def choose(self, machine_id: int, entities: dict[str, str]) -> None:
        """Which entities say what of it, in place of the ones before."""
        with self.db.transaction():
            self.db.execute(
                "DELETE FROM home_assistant_entities WHERE machine_id = ?", (machine_id,)
            )
            for role, entity_id in entities.items():
                self.db.execute(
                    "INSERT INTO home_assistant_entities (machine_id, role, entity_id) "
                    "VALUES (?, ?, ?)",
                    (machine_id, role, entity_id),
                )

    def remove(self, machine_id: int) -> None:
        with self.db.transaction():
            forget_devices(self.db, PROVIDER, str(machine_id))
            self.db.execute("DELETE FROM home_assistant_machines WHERE id = ?", (machine_id,))

    # ----- entities that go, and words nobody knows ------------------------------

    def there(self, entity_id: str) -> None:
        self.db.execute(
            "UPDATE home_assistant_entities SET missing_since = NULL, told_at = NULL "
            "WHERE entity_id = ? AND missing_since IS NOT NULL",
            (entity_id,),
        )

    def missing(self, entity_id: str) -> None:
        self.db.execute(
            "UPDATE home_assistant_entities SET missing_since = ? "
            "WHERE entity_id = ? AND missing_since IS NULL",
            (to_utc_iso(clock.now()), entity_id),
        )

    def newly_gone(self, before: str) -> list[Chosen]:
        """Those missing since `before` that nobody was told about, now marked told."""
        rows = self.db.query(
            "SELECT * FROM home_assistant_entities WHERE told_at IS NULL AND missing_since <= ?",
            (before,),
        )
        for row in rows:
            self.db.execute(
                "UPDATE home_assistant_entities SET told_at = ? WHERE machine_id = ? AND role = ?",
                (to_utc_iso(clock.now()), row["machine_id"], row["role"]),
            )
        return [Chosen(r["machine_id"], r["role"], r["entity_id"], True) for r in rows]

    def means(self, machine_id: int, word: str) -> str | None:
        return self.db.scalar(
            "SELECT means FROM home_assistant_words WHERE machine_id = ? AND word = ?",
            (machine_id, word),
        )

    def met(self, machine_id: int, word: str) -> None:
        """A word Themi doesn't know: the machine's row asks an admin."""
        self.db.execute(
            "INSERT OR IGNORE INTO home_assistant_words (machine_id, word) VALUES (?, ?)",
            (machine_id, word),
        )

    def unknown_words(self, machine_id: int) -> list[str]:
        rows = self.db.query(
            "SELECT word FROM home_assistant_words WHERE machine_id = ? AND means IS NULL "
            "ORDER BY word",
            (machine_id,),
        )
        return [r["word"] for r in rows]

    def say(self, machine_id: int, word: str, means: str) -> bool:
        return bool(
            self.db.update(
                "UPDATE home_assistant_words SET means = ? WHERE machine_id = ? AND word = ?",
                (means, machine_id, word),
            )
        )
