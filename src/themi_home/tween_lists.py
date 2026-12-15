"""KT2 (Children: Tween Plan): her own lists, made by voice at the wall (and in her chat,
once KT4 builds it), in her words. Each list has a privacy scope: her choice for lists
(the family's, to start with), or one she says with it ("make a list called sleepover, just
for me"). Its items keep the list's scope.

- "make a list called sleepover" / "start a sleepover list"
- "add snacks to my sleepover list" / "put snacks on my sleepover list"
- "what's on my sleepover list?"
- "take snacks off my sleepover list" / "cross snacks off my sleepover list"

On the wall, her column shows the family's lists; her parents' "what's on Allie's day?" adds
the ones with them; a "just me" list is hers alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from themi import clock
from themi.accounts import Child
from themi.localtime import to_utc_iso
from themi_home.privacy_scope import EVERYONE, said_scope, scope_sql
from themi_home.school import SchoolJobs

MAKE = re.compile(
    r"^(?:make|start|create) (?:me )?(?:a|my) (?:new )?"
    r"(?:list (?:called|named|for) (.+)|(.+?) list(.*))$"
)
ADD = re.compile(r"^(?:add|put) (.+?) (?:to|on) (?:my|the) (.+?) list$")
READ = re.compile(r"^what'?s? (?:is )?on (?:my|the) (.+?) list$")
TAKE = re.compile(r"^(?:take|cross|tick) (.+?) off (?:my|the) (.+?) list$")
MAX_LISTS = 20
MAX_ITEMS = 50


@dataclass(frozen=True)
class HerList:
    id: int
    child_id: int
    name: str
    scope: str
    items: tuple[str, ...]


def _name(text: str) -> str:
    return " ".join(text.split()).strip(" .,'\"")[:40]


class HerLists:
    """KT2 (on `SchoolJobs.lists`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.db = jobs.db

    # ----- reading -------------------------------------------------------------------------

    def lists(self, child_id: int, audience: str = EVERYONE) -> list[HerList]:
        """Hers that `audience` may see (KT1: the wall is the family's)."""
        found = []
        for row in self.db.query(
            f"SELECT * FROM child_lists WHERE child_id = ? AND {scope_sql(audience)} "
            "ORDER BY made_at, id",
            (child_id,),
        ):
            items = tuple(
                r["text"]
                for r in self.db.query(
                    "SELECT text FROM child_list_items WHERE list_id = ? AND done_at IS NULL "
                    "ORDER BY id",
                    (row["id"],),
                )
            )
            found.append(HerList(row["id"], row["child_id"], row["name"], row["privacy_scope"],
                                 items))  # fmt: skip
        return found

    def _find(self, child_id: int, name: str) -> dict | None:  # type: ignore[type-arg]
        return self.db.one(
            "SELECT * FROM child_lists WHERE child_id = ? AND name = ? COLLATE NOCASE",
            (child_id, _name(name)),
        )

    # ----- her words -----------------------------------------------------------------------

    def intent(self, child: Child, plain: str) -> str | None:
        """Her wall-talk intent (`HerTalk.intents`)."""
        text, scope = said_scope(plain)
        if found := MAKE.match(text):
            return self.make(child, found.group(1) or found.group(2), scope)
        if found := ADD.match(text):
            return self.add(child, found.group(2), found.group(1))
        if found := READ.match(text):
            return self.read(child, found.group(1))
        if found := TAKE.match(text):
            return self.take(child, found.group(2), found.group(1))
        return None

    def make(self, child: Child, name: str, scope: str | None) -> str:
        name = _name(name)
        if not name:
            return "What should the list be called?"
        if self._find(child.id, name) is not None:
            return f"You have a {name} list already."
        if self.db.scalar("SELECT COUNT(*) FROM child_lists WHERE child_id = ?", (child.id,)) >= (
            MAX_LISTS
        ):
            return "That's a lot of lists. Finish one first?"
        self.db.execute(
            "INSERT INTO child_lists (child_id, name, privacy_scope, made_at) VALUES (?, ?, ?, ?)",
            (child.id, name, scope or self.jobs.scope_for(child.id, "lists"),
             to_utc_iso(clock.now())),
        )  # fmt: skip
        return f"Okay. Your {name} list is ready. Say what to add."

    def add(self, child: Child, name: str, item: str) -> str:
        row = self._find(child.id, name)
        if row is None:
            return f"You don't have a {_name(name)} list. Say 'make a list called {_name(name)}'."
        item = " ".join(item.split())[:80]
        count = self.db.scalar(
            "SELECT COUNT(*) FROM child_list_items WHERE list_id = ? AND done_at IS NULL",
            (row["id"],),
        )
        if count >= MAX_ITEMS:
            return "That list is full."
        self.db.execute(
            "INSERT INTO child_list_items (list_id, text, added_at) VALUES (?, ?, ?)",
            (row["id"], item, to_utc_iso(clock.now())),
        )
        return f"Added {item} to your {row['name']} list."

    def read(self, child: Child, name: str) -> str:
        row = self._find(child.id, name)
        if row is None:
            return f"You don't have a {_name(name)} list."
        items = [
            r["text"]
            for r in self.db.query(
                "SELECT text FROM child_list_items WHERE list_id = ? AND done_at IS NULL "
                "ORDER BY id",
                (row["id"],),
            )
        ]
        if not items:
            return f"Your {row['name']} list is empty."
        return f"Your {row['name']} list: {', '.join(items)}."

    def take(self, child: Child, name: str, item: str) -> str:
        row = self._find(child.id, name)
        if row is None:
            return f"You don't have a {_name(name)} list."
        done = self.db.update(
            "UPDATE child_list_items SET done_at = ? WHERE list_id = ? AND done_at IS NULL "
            "AND text = ? COLLATE NOCASE",
            (to_utc_iso(clock.now()), row["id"], " ".join(item.split())),
        )
        if not done:
            return f"{item} isn't on your {row['name']} list."
        return f"Took {item} off your {row['name']} list."
