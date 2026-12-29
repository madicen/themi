"""The grocery list: Themi's own, kept in step with OurGroceries both ways (G1).

- Adding goes through the trust tiers: the `grocery_list_add` category (which
  a locked rule can make automatic) and the `groceries.add` executor. Both the
  `add_to_grocery_list` tool and the pantry's restocking stage it.
- Buying (a receipt, "bought eggs", the website's "Got it") marks the row
  bought; the pantry item goes back to plenty.
- Every change sets the row's mirror state to pending; the sync job does
  the rest (`themi_home.connectors.ourgroceries`). Nothing here waits for it. The
  same job brings in what the family adds, crosses off or deletes in the app.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from themi import clock
from themi.accounts import InvalidValue, Member
from themi.accounts.connections import Connections
from themi.autonomy import ExecutionContext
from themi.channels.kinds import MessageKind
from themi.core.tools import (
    Proposal,
    ToolContext,
    ToolDeclined,
    ToolFailed,
    staged_tool,
    tool,
)
from themi.core.wording import (  # CR10a: moved there; still importable from here
    and_list,
    asks_to_add,
    item_name,
    picture_asks_to_add,
    refuse_spending,
)
from themi.list_apps import ListApps
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.storage.db import Database
from themi_home import keys
from themi_home.groups import GROCERIES

if TYPE_CHECKING:
    from themi.core.services import Services

CATEGORY = "grocery_list_add"
EXECUTOR = "groceries.add"
ItemStatus = Literal["needed", "bought", "removed"]


@dataclass(frozen=True)
class GroceryItem:
    id: int
    name: str
    status: ItemStatus
    pantry_item_id: int | None
    added_by: int | None
    added_at: datetime
    mirrored: bool
    reason: str | None = None  # WS4: "for Lasagna", "running low"; None when just asked for


def _item_from_row(row: dict[str, Any]) -> GroceryItem:
    return GroceryItem(
        id=row["id"],
        name=row["name"],
        status=row["status"],
        pantry_item_id=row["pantry_item_id"],
        added_by=row["added_by"],
        added_at=datetime.fromisoformat(row["added_at"]),
        mirrored=row["mirror_state"] == "done",
        reason=row["reason"],
    )


class GroceryList:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db

    def install(self) -> None:
        s = self.services
        s.provide(keys.groceries, self)
        s.autonomy.executors.register(EXECUTOR)(self._execute_add)
        s.tools.register(add_to_grocery_list)
        s.tools.register(show_grocery_list)

    # ----- reading ------------------------------------------------------------

    def needed(self) -> list[GroceryItem]:
        rows = self.db.query("SELECT * FROM grocery_list WHERE status = 'needed' ORDER BY id")
        return [_item_from_row(r) for r in rows]

    def cart_fill(self) -> str | None:
        """WS4: where the Lists page posts "Fill the Safeway cart", when Safeway is on."""
        return "/safeway/fill" if self.services.maybe(keys.safeway) is not None else None

    def get(self, item_id: int) -> GroceryItem | None:
        row = self.db.one("SELECT * FROM grocery_list WHERE id = ?", (item_id,))
        return _item_from_row(row) if row else None

    def is_needed(self, name: str) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM grocery_list WHERE name = ? AND status = 'needed'",
                (item_name(name),),
            )
        )

    # ----- changing -----------------------------------------------------------

    def add(
        self,
        names: list[str],
        *,
        by: Member | None,
        action_id: int | None = None,
        why: str | None = None,
    ) -> list[str]:
        """Put items on the list; returns the ones that weren't there already. `why`, a few
        words the Lists page shows beside each ("for Lasagna")."""
        added = []
        now = to_utc_iso(clock.now())
        for raw in names:
            name = item_name(raw)
            if name in added or self.is_needed(name):
                continue
            pantry = self.db.one("SELECT id FROM pantry_items WHERE name = ?", (name,))
            self.db.execute(
                "INSERT INTO grocery_list (name, pantry_item_id, added_by, action_id, added_at, "
                "reason) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    name,
                    pantry["id"] if pantry else None,
                    by.id if by else None,
                    action_id,
                    now,
                    why[:60] if why else None,
                ),
            )
            added.append(name)
        return added

    def finish(self, name: str, status: ItemStatus = "bought", *, since: str | None = None) -> bool:
        """Take an item off the list (bought or removed). `since`: only rows added before it."""
        changed = self.db.update(
            "UPDATE grocery_list SET status = ?, done_at = ?, mirror_state = 'pending', "
            "mirror_attempts = 0, mirror_after = NULL "
            "WHERE name = ? AND status = 'needed' AND (? IS NULL OR added_at <= ?)",
            (status, to_utc_iso(clock.now()), item_name(name), since, since),
        )
        return changed > 0

    def awaiting_approval(self) -> set[str]:
        """Items already staged and waiting on a yes, so they aren't staged twice."""
        names: set[str] = set()
        for row in self.db.query(
            "SELECT payload FROM pending_actions WHERE category = ? "
            "AND status IN ('pending', 'snoozed', 'failed')",
            (CATEGORY,),
        ):
            names.update(item_name(n) for n in json.loads(row["payload"]).get("items", []))
        return names

    async def _execute_add(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        names = [str(n) for n in payload.get("items", [])]
        why = str(payload["why"]) if payload.get("why") else None
        added = self.add(names, by=ctx.member, action_id=ctx.action_id, why=why)
        if self.services.maybe(keys.buying) is not None:  # settled: these are groceries (L2a)
            for name in names:
                self.services.get(keys.buying).remember(name, kind="food")
        if not added:
            return f"{and_list(names)} {'was' if len(names) == 1 else 'were'} already on the list."
        return f"Added {and_list(added)} to the grocery list."


def list_summary(names: list[str]) -> str:
    """How an approval reads: an offer ("Eggs for the grocery list"), never an order, so the
    PDA shield never has to rewrite it."""
    text = and_list(names)
    return f"{text[:1].upper()}{text[1:]} for the grocery list"


def proposal(names: list[str]) -> Proposal:
    return Proposal(CATEGORY, list_summary(names), EXECUTOR, {"items": names})


# P6: news about what the house has ("running low on rice", "finished the last of the
# peanut butter") is update_pantry's, unless they also ask for the list. "Out of milk" could
# be either, so it isn't here.
HOUSE_NEWS = re.compile(
    r"\bused (?:up|the last)\b|\b(?:running|getting) low\b|\blow on\b|\bran out\b|"
    r"\bfinished (?:the|off)\b|\blast of the\b"
)
ASKS_FOR_LIST = re.compile(r"\blist\b|\bbuy\b|\border\b|\bget (?:some|more)\b|\bpick up\b")


@staged_tool(
    "add_to_grocery_list",
    "Put items on the family's grocery list (it shows in OurGroceries too) when someone asks "
    "for that.",
    {
        "items": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Plain item names, like 'olive oil' or 'cat food'.",
        }
    },
)
async def add_to_grocery_list(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    said = ctx.request_text.lower()
    if HOUSE_NEWS.search(said) and not ASKS_FOR_LIST.search(said):
        raise ToolFailed(
            "Not added: they said what the house has, not to add it. That's update_pantry, "
            "which offers low staples for the grocery list itself."
        )
    groceries = ctx.services.maybe(keys.groceries)
    assert groceries is not None
    waiting = groceries.awaiting_approval()
    names, skipped = [], []
    for raw in args["items"]:
        name = item_name(str(raw))
        if name in names or name in skipped:
            continue
        if name in waiting or groceries.is_needed(name):
            skipped.append(name)
        else:
            names.append(name)
    if not names:
        if skipped:
            raise ToolDeclined(
                f"Nothing new to ask about: already on the list or already waiting on a yes: "
                f"{and_list(skipped)}. No new approval was sent."
            )
        raise InvalidValue("no items to add")
    refuse_spending(names, ctx.request_text)
    # Asked for, if every item is in what they just wrote ("add white miso", "out of eggs");
    # restocking, receipts and items the model inferred still wait for a yes.
    said = " ".join(re.sub(r"[^\w\s&'/-]", " ", ctx.request_text).split()).lower()
    asked = (
        bool(said)
        and all(re.search(rf"\b{re.escape(n)}\b", said) for n in names)
        and asks_to_add(ctx.request_text, ctx.previous_text)
    ) or picture_asks_to_add(ctx, names)
    buying = ctx.services.maybe(keys.buying)
    other = [n for n in names if buying is not None and buying.kind_of(n) == "other"]
    if other and not asked:  # L2a: settled before as not food
        raise ToolFailed(
            f"{and_list(other)} went on Things to Buy before (not food): use "
            "add_to_things_to_buy, or ask_which_list."
        )
    return replace(proposal(names), requested=asked)


@tool("show_grocery_list", "What's on the family's grocery list right now.", {})
async def show_grocery_list(ctx: ToolContext, args: dict[str, Any]) -> str:
    groceries = ctx.services.maybe(keys.groceries)
    assert groceries is not None
    items = groceries.needed()
    waiting = sorted(groceries.awaiting_approval())
    text = "On the list: " + (", ".join(i.name for i in items) if items else "nothing") + "."
    if waiting:
        text += f" Waiting on a yes: {', '.join(waiting)}."
    return text


class MirroredGroceries:
    """AR8b: the grocery list's side of being kept the same in another app (OurGroceries): what
    was heard from there, and what's still to send (`mirror_state`, "pending" until it's sent;
    `GroceryList.add` and `finish` set it). `remote_id` is the item's id there."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ----- heard from there -------------------------------------------------------------

    def heard(
        self, name: str, remote_id: str, status: str, when: datetime, pantry_item: int | None
    ) -> None:
        """One it has that Themi didn't: needed, or already bought."""
        stamp = to_utc_iso(when)
        self.db.execute(
            "INSERT INTO grocery_list (name, status, pantry_item_id, added_at, done_at, "
            "mirror_state, remote_id, source) VALUES (?, ?, ?, ?, ?, 'done', ?, 'ourgroceries')",
            (name, status, pantry_item, stamp, stamp if status != "needed" else None, remote_id),
        )

    def heard_bought(self, row_id: int) -> None:
        self.db.execute(
            "UPDATE grocery_list SET status = 'bought', done_at = ? "
            "WHERE id = ? AND status = 'needed'",
            (to_utc_iso(clock.now()), row_id),
        )

    def heard_gone(self, remote_id: str) -> None:
        """Taken off there. One changed here since stays: its change is still to send."""
        self.db.execute(
            "UPDATE grocery_list SET status = 'removed', done_at = ? "
            "WHERE remote_id = ? AND status = 'needed' AND mirror_state = 'done'",
            (to_utc_iso(clock.now()), remote_id),
        )

    def is_there(self, row_id: int, remote_id: str) -> None:
        """Its id there, learnt."""
        self.db.execute("UPDATE grocery_list SET remote_id = ? WHERE id = ?", (remote_id, row_id))

    # ----- another list there ------------------------------------------------------------

    def forget_ids(self) -> None:
        """The ids were another list's."""
        self.db.execute("UPDATE grocery_list SET remote_id = NULL WHERE status = 'needed'")

    def send_the_rest(self) -> None:
        """What's needed and isn't there goes there."""
        self.db.execute(
            "UPDATE grocery_list SET mirror_state = 'pending', mirror_attempts = 0, "
            "mirror_after = NULL WHERE status = 'needed' AND remote_id IS NULL "
            "AND mirror_state = 'done'"
        )

    # ----- sent ---------------------------------------------------------------------------

    def sent(self, row_id: int, status: str, remote_id: str | None) -> None:
        """It's there as it was here at `status`, unless it changed meanwhile."""
        self.db.execute(
            "UPDATE grocery_list SET mirror_state = 'done', mirror_error = NULL, "
            "mirror_after = NULL, remote_id = COALESCE(?, remote_id) "
            "WHERE id = ? AND status = ?",
            (remote_id, row_id, status),
        )

    def not_sent(self, row_id: int, attempts: int, retry: datetime, error: str) -> None:
        self.db.execute(
            "UPDATE grocery_list SET mirror_attempts = ?, mirror_after = ?, mirror_error = ? "
            "WHERE id = ?",
            (attempts, to_utc_iso(retry), error[:300], row_id),
        )


class GroceriesModule(Module):
    """The grocery list."""

    name = "groceries"
    message_kinds = (MessageKind("food", "receptivity", held_by=("trip",)),)
    title = "Grocery list"
    group = GROCERIES
    icon = icons.SAFEWAY
    actions = ("grocery_list_add",)
    on_shared_screens = ("grocery_list_add",)  # CH4
    migrations = Path(__file__).parent / "groceries_schema"
    ownership = own.tables(
        {"grocery_app_items": own.local_via("linked_accounts", "account_id")}  # IN19
    )
    summary = "The grocery list, kept from chat and shown on the website."
    outside = STAYS_HOME
    sample = (
        Said("we're nearly out of coffee", me=True),
        Said("Added coffee to the grocery list."),
        Said("what else is on there?", me=True),
        Said("Coffee, olive oil and bananas."),
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi_home import grocery_apps
        from themi_home.web import grocery_pages  # CR10a: adding from the Lists page

        ctx.web(grocery_pages.routes)
        groceries = ctx.provide(GroceryList(ctx.services))
        groceries.install()
        apps = ctx.get(ListApps)  # IN19: Todoist and To Do, for whoever switches it on
        apps.wanted(grocery_apps.USE)

        def bought(name: str) -> None:  # as the website's "Got it": the pantry has it again
            if (pantry := ctx.services.maybe(keys.pantry)) is not None:
                pantry.set_status(name, "plenty", source="list")

        synced = grocery_apps.GroceryApps(groceries, apps, ctx.get(Connections).lost, bought)
        ctx.periodic("groceries.apps", timedelta(minutes=2), synced.sync)
        ctx.dashboard_panel(  # CR17a: with "Got it" on each; WS2: and the Safeway cart
            "dashboard/groceries.html",
            40,
            values=lambda _member: {
                "groceries": groceries.needed(),
                "safeway_on": ctx.services.maybe(keys.safeway) is not None,
            },
        )
