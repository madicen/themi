"""Moving from one linked account to another (IN14; the integrations audit, "Moving from one
service to another").

Both accounts stay linked and read until their owner says it's finished. What Themi learned about
the old one comes along: each feature that keeps something for an account says here how to carry
it (`Carrier`), and how to take it back. Finishing stops the use of the old account, and retires
it when nothing else is used there; its history stays. Mail itself is never moved.

A move goes on mattering once it's finished: `now_at` and `before` say which account took over from
which, for features that look back ("the usual amount from this shop").
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from themi import clock
from themi.accounts.models import LinkedAccount, Member
from themi.accounts.store import AccountStore, InvalidValue

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Move:
    id: int
    old_id: int
    new_id: int
    use: str
    state: str
    was_on: bool
    made: dict[str, list[Any]]
    started_at: datetime

    def carried(self, carrier: Carrier) -> list[Any]:
        return self.made.get(carrier.name, [])


class Carrier(Protocol):
    """Something kept for an account that comes along with one of its uses."""

    @property
    def use(self) -> str: ...

    @property
    def name(self) -> str: ...  # in the database: never change it

    @property
    def title(self) -> str: ...  # on the page

    def count(self, account: LinkedAccount) -> int: ...

    def carry(self, old: LinkedAccount, new: LinkedAccount, since: datetime | None) -> list[Any]:
        """Carried to the new one: everything, or what the old one was given since then (it's
        still in use while they're moving). What `put_back` needs to undo it, as plain JSON."""
        ...

    def put_back(self, move: Move, old: LinkedAccount, new: LinkedAccount) -> None:
        """Undo what `carry` made, which is in `move.carried(self)`."""
        ...


def _from_row(row: dict[str, Any]) -> Move:
    return Move(
        row["id"], row["old_id"], row["new_id"], row["use"], row["state"], bool(row["was_on"]),
        json.loads(row["made"]), datetime.fromisoformat(row["started_at"]),
    )  # fmt: skip


class UrgentSenders:
    """The time-sensitive senders of an inbox."""

    use = "mail"
    name = "urgent_senders"
    title = "Time-sensitive senders"

    def __init__(self, store: AccountStore) -> None:
        self.store = store

    def count(self, account: LinkedAccount) -> int:
        return len(account.urgent_senders)

    def carry(self, old: LinkedAccount, new: LinkedAccount, since: datetime | None) -> list[Any]:
        """The list has no dates, so one taken off the new inbox while moving comes back if the
        old one still has it: better too many than one missed."""
        added = [s for s in old.urgent_senders if s not in new.urgent_senders]
        if added:
            self._set(new, [*new.urgent_senders, *added])
        return added

    def put_back(self, move: Move, old: LinkedAccount, new: LinkedAccount) -> None:
        made = move.carried(self)
        self._set(new, [s for s in new.urgent_senders if s not in made])

    def _set(self, account: LinkedAccount, senders: list[str]) -> None:
        owner = self.store.get_member(account.member_id)
        self.store.update_linked_account(owner, account.id, urgent_senders=senders)


class AccountMoves:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.db = store.db
        self.carriers: list[Carrier] = []
        self.uses: list[str] = []  # what can be moved: "mail"
        self._takes: dict[str, Callable[[LinkedAccount], bool]] = {}
        # Whether something still has to be done at an account they've moved away from
        self.holds: list[Callable[[LinkedAccount], bool]] = []
        store.before_removing.append(self._removing)

    def can_move(
        self, use: str, *carriers: Carrier, to: Callable[[LinkedAccount], bool] | None = None
    ) -> None:
        """`to`: whether an account can take it, when being signed in for it isn't enough."""
        if to is not None:
            self._takes[use] = to
        if use not in self.uses:
            self.uses.append(use)
        self.carriers += carriers

    def carries(self, *carriers: Carrier) -> None:
        self.carriers += carriers

    # ----- what there is ----------------------------------------------------------------

    def of(self, account_id: int, *states: str) -> list[Move]:
        """The moves away from an account, the latest of each use."""
        rows = self.db.query(
            "SELECT * FROM account_moves WHERE old_id = ? ORDER BY id", (account_id,)
        )
        latest = {row["use"]: _from_row(row) for row in rows}
        return [m for m in latest.values() if m.state in states]

    def movable(self, account: LinkedAccount) -> list[str]:
        """The uses of it that could move, whether or not there's an account to move to."""
        return [u for u in self.uses if account.used_for(u) and not self._going(account.id, u)]

    def targets(self, account: LinkedAccount) -> dict[int, list[str]]:
        """Their other accounts, each with the uses that could move there."""
        movable = self.movable(account)
        out = {
            a.id: [
                u
                for u in movable
                if u in a.uses and not self._going(a.id, u) and self._takes.get(u, bool)(a)
            ]
            for a in self.store.linked_accounts(account.member_id)
            if a.id != account.id and a.enabled and not a.retired and a.kind != "link"
        }
        return {i: uses for i, uses in out.items() if uses}

    def _going(self, account_id: int, use: str) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM account_moves WHERE state = 'going' AND use = ? "
                "AND ? IN (old_id, new_id)",
                (use, account_id),
            )
        )

    def along(self, account: LinkedAccount, use: str) -> list[tuple[str, int]]:
        """What would come along, for the page: (what, how many)."""
        return [(c.title, c.count(account)) for c in self.carriers if c.use == use]

    # ----- which account took over from which ----------------------------------------------

    def now_at(self, account_id: int, use: str = "mail") -> int:
        """The account that took over from this one; itself when none did."""
        seen = {account_id}
        while True:
            found = self.db.scalar(
                "SELECT new_id FROM account_moves WHERE old_id = ? AND use = ? "
                "AND state IN ('going', 'finished') ORDER BY id DESC LIMIT 1",
                (account_id, use),
            )
            if found is None or found in seen:
                return account_id
            account_id = int(found)
            seen.add(account_id)

    def before(self, account_id: int, use: str = "mail") -> list[int]:
        """The accounts this one took over from, however far back."""
        found: list[int] = []
        ask = [account_id]
        while ask:
            rows = self.db.query(
                "SELECT DISTINCT old_id FROM account_moves WHERE new_id = ? AND use = ? "
                "AND state IN ('going', 'finished', 'over')",
                (ask.pop(), use),
            )
            new = [r["old_id"] for r in rows if r["old_id"] not in (account_id, *found)]
            found += new
            ask += new
        return found

    def together(self, account_id: int, use: str = "mail") -> list[int]:
        """It, and every account in the same line of moves: the one in use now comes first."""
        now = self.now_at(account_id, use)
        return [now, *(i for i in self.before(now, use) if i != now)]

    # ----- moving ---------------------------------------------------------------------------

    def check(
        self, member: Member, old: LinkedAccount, new: LinkedAccount, uses: Collection[str]
    ) -> list[str]:
        """The uses to move, or an `InvalidValue`."""
        if old.member_id != member.id or new.member_id != member.id:
            raise InvalidValue("Both accounts have to be yours.")
        able = self.targets(old).get(new.id, [])
        wanted = [u for u in self.uses if u in uses]
        if not wanted or not set(wanted) <= set(able):
            raise InvalidValue("That can't be moved between those two accounts now.")
        return wanted

    def start(
        self, member: Member, old: LinkedAccount, new: LinkedAccount, uses: Collection[str]
    ) -> list[Move]:
        """Raises `InvalidValue`, in words for them."""
        wanted = self.check(member, old, new, uses)
        with self.db.transaction():
            for use in wanted:
                # They're coming back to it: what once took over from it doesn't any more
                self.db.execute(
                    "UPDATE account_moves SET state = 'over' WHERE old_id = ? AND use = ? "
                    "AND state = 'finished'",
                    (new.id, use),
                )
                was_on = new.used_for(use)
                self.store.switch_account_use(member, new.id, use, True)
                made = {
                    c.name: c.carry(old, self.store.get_linked_account(new.id), None)
                    for c in self.carriers
                    if c.use == use
                }
                self.db.execute(
                    "INSERT INTO account_moves (old_id, new_id, use, was_on, made, started_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (old.id, new.id, use, int(was_on), json.dumps(made), clock.now().isoformat()),
                )
        log.info("Moving %s of account %s to account %s", ", ".join(wanted), old.id, new.id)
        return self.of(old.id, "going")

    def back(self, member: Member, old: LinkedAccount) -> None:
        """As it was before: what came along is taken off the new one, which stays linked."""
        with self.db.transaction():
            for move in self._own(member, old):
                for carrier in self.carriers:
                    if carrier.use == move.use and carrier.name in move.made:
                        new = self.store.get_linked_account(move.new_id)
                        carrier.put_back(move, old, new)
                self.store.switch_account_use(member, move.new_id, move.use, move.was_on)
                self._ended(move, "back")

    def finish(self, member: Member, old: LinkedAccount) -> LinkedAccount:
        """The old one isn't used for what moved, nor at all when that was everything."""
        with self.db.transaction():
            for move in self._own(member, old):
                for carrier in self.carriers:
                    if carrier.use == move.use:
                        new = self.store.get_linked_account(move.new_id)
                        carrier.carry(old, new, move.started_at)
                old = self.store.switch_account_use(member, old.id, move.use, False)
                self._ended(move, "finished")
        return self.retire_unused(member, old)

    def retire_unused(self, member: Member, old: LinkedAccount) -> LinkedAccount:
        """Once nothing is used there, nor has anything left to do."""
        old = self.store.get_linked_account(old.id)
        if old.retired or any(old.uses.values()) or any(held(old) for held in self.holds):
            return old
        return self.store.retire_account(member, old.id)

    def _removing(self, account: LinkedAccount) -> None:
        """The account they were moving to is unlinked: what came along isn't lost with it."""
        for row in self.db.query(
            "SELECT DISTINCT old_id FROM account_moves WHERE new_id = ? AND state = 'going'",
            (account.id,),
        ):
            old = self.store.get_linked_account(row["old_id"])
            self.back(self.store.get_member(old.member_id), old)

    def _own(self, member: Member, old: LinkedAccount) -> list[Move]:
        if old.member_id != member.id:
            raise InvalidValue("That account isn't one of yours.")
        return self.of(old.id, "going")

    def _ended(self, move: Move, state: str) -> None:
        self.db.execute(
            "UPDATE account_moves SET state = ?, ended_at = ? WHERE id = ?",
            (state, clock.now().isoformat(), move.id),
        )
