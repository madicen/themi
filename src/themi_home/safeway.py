"""The Safeway cart (35c): Themi's side of the Safeway helper, the Chrome extension in
`extension/safeway` that fills the cart in the family's own signed-in browser.

- Pairing: anyone can connect a helper on the website. Its token is shown once and kept
  hashed, and it can only claim and answer cart jobs, read and set remembered products, and
  read the list a cart would be filled from (SW1, for the helper's popup).
- "Fill the Safeway cart" is a `safeway_cart` proposal (Tier 1, capped: always a yes). The
  yes queues a job with the grocery list's items, plus the things to buy that usually come
  from Safeway (L2b, named apart on the same card); a helper claims it once and posts what it
  added. The message names the family's items ("oat milk was out of stock"); Safeway's
  product names only for what Themi picked (SG6: "New: I picked Silk Original for soy
  milk."), and the website shows them escaped.
- SG6: an item with no product is searched by the helper, which posts the results
  (`candidates`); Themi answers with a product id or none per item (`safeway_picks`). Search
  results reach the model only as data, and only a result's number comes back.
- No helper, or a job nobody claims within 2 hours (or answers within 30 minutes of claiming
  it), sends the list once with a Safeway search link per item instead, and the job expires.
- SG5: a grocery item that comes from another store (Things to Buy's `item_homes`, by name)
  stays out of the cart, and the result message names it once ("Left off: pound plus bar
  (Trader Joe's)."). The first item not found that nobody has placed gets "Where's it
  from?" with buttons: the family's other grocery stores (at most three), Somewhere else,
  and It's at Safeway.
- SG7: a vague item ("cereal": two of its products in one order, or an aisle word) isn't
  guessed. With history its own message asks "Which cereal should I add?", a button per
  common product; a tap queues a one-item job at that product's usual quantity. With no
  history it's searched and picked like anything new (SG10).
- Remembered products (`safeway_products`) are shared, so both browsers pick the same eggs.
  SG4: an item's Safeway history (`safeway_orders.SafewayOrders.choice`: said, bought,
  chosen, guessed) comes first; the remembered product is the fallback.
- SG11: the helper's side panel asks its own questions and changes the list
  (`safeway_panel`).
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import quote

from themi import clock
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core.tools import Proposal, ToolContext, ToolDeclined, ToolFailed, staged_tool
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import Module, ModuleContext, Outside, Said, icons
from themi.standard.lists import name_key
from themi_home import home_groups, keys
from themi_home.buying import same_store
from themi_home.groceries import and_list
from themi_home.groups import GROCERIES
from themi_home.safeway_orders import Known, SafewayOrders, item_key, short_name
from themi_home.safeway_panel import ELSEWHERE, SAFEWAY, Panel
from themi_home.safeway_picks import (
    Result,
    brand_search,
    check_candidates,
    choose,
    summary,
    words,
)

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi_home.groceries import GroceryList

CATEGORY = "safeway_cart"
EXECUTOR = "safeway.fill"
UNCLAIMED_FOR = timedelta(hours=2)
UNANSWERED_FOR = timedelta(minutes=30)
SEARCH_URL = "https://www.safeway.com/shop/search-results.html?q="
MAX_QTY = 20
MAX_ITEMS = 60
MAX_NAME = 80
MAX_PRODUCT_NAME = 200
MAX_SIZE = 40
MAX_SEARCH = 80
ResultStatus = Literal["added", "out_of_stock", "not_found", "failed"]
RESULT_STATUSES = ("added", "out_of_stock", "not_found", "failed")
STORE_KIND = "safeway_store"  # SG5: the "Where's it from?" buttons
ELSEWHERE_LABEL = "Somewhere else"
AT_SAFEWAY_LABEL = "It's at Safeway"
MAX_STORE_BUTTONS = 3
WHICH_KIND = "safeway_which"  # SG7: "Which cereal should I add?"
MAX_LABEL = 40


class InvalidResults(ValueError):
    """What a helper sent isn't a valid answer; nothing was recorded."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clean(raw: Any, limit: int) -> str:
    return " ".join(str(raw).split())[:limit]


def list_entry(raw: str) -> tuple[str, int]:
    """A grocery list name and its quantity, where the list has one: "2 oat milk",
    "oat milk x2" or "oat milk (2)". "7up" and "1% milk" are names."""
    text = _clean(raw, MAX_NAME)
    for pattern in (
        r"^(\d{1,2})\s*x?\s+(.+)$",
        r"^(.+?)\s+x\s*(\d{1,2})$",
        r"^(.+?)\s*\((\d{1,2})\)$",
    ):
        match = re.match(pattern, text, re.IGNORECASE)
        if match:
            qty, name = (match[1], match[2]) if match[1].isdigit() else (match[2], match[1])
            return name.strip(), max(1, min(int(qty), MAX_QTY))
    return text, 1


def search_link(name: str) -> str:
    return SEARCH_URL + quote(name)


@dataclass(frozen=True)
class Helper:
    id: int
    member_id: int
    created_at: datetime
    last_seen_at: datetime | None


@dataclass(frozen=True)
class Product:
    name: str
    product_id: str | None
    product_name: str | None
    size: str | None
    search_words: str | None


@dataclass(frozen=True)
class Job:
    id: int
    member_id: int
    action_id: int | None
    items: list[dict[str, Any]]
    status: str
    created_at: datetime


def _job(row: dict[str, Any]) -> Job:
    return Job(
        row["id"],
        row["member_id"],
        row["action_id"],
        json.loads(row["items"]),
        row["status"],
        datetime.fromisoformat(row["created_at"]),
    )


def _product(row: dict[str, Any]) -> Product:
    return Product(
        row["name"], row["product_id"], row["product_name"], row["size"], row["search_words"]
    )


def _things(n: int) -> str:
    return "1 thing" if n == 1 else f"{n} things"


def _was(names: list[str]) -> str:
    return f"{and_list(names)} {'was' if len(names) == 1 else 'were'}"


class SafewayCart:
    def __init__(self, services: Services, groceries: GroceryList) -> None:
        self.services = services
        self.groceries = groceries
        self.db = services.store.db
        self.panel = Panel(self, list_entry)

    def install(self) -> None:
        s = self.services
        s.provide(keys.safeway, self)
        s.autonomy.executors.register(EXECUTOR)(self._execute)
        s.tools.register(fill_safeway_cart)
        s.button_handlers[STORE_KIND] = self.on_store_button
        s.button_handlers[WHICH_KIND] = self.on_which_button

    # ----- where things come from (SG5) ---------------------------------------------------

    def store_of(self, name: str) -> str | None:
        """Where an item usually comes from, as Things to Buy keeps it; None when nobody
        knows (or Things to Buy is off), and then it goes in the cart, as before."""
        buying = self.services.maybe(keys.buying)
        return buying.store_of(name) if buying is not None else None

    def elsewhere(self, name: str) -> str | None:
        """The store an item comes from when that isn't Safeway."""
        store = self.store_of(name)
        return store if store and not same_store(store, SAFEWAY) else None

    def left_off(self) -> list[tuple[str, str]]:
        """The grocery items the cart leaves out, each with the store they're from."""
        out: dict[str, tuple[str, str]] = {}
        for grocery in self.groceries.needed():
            name, _ = list_entry(grocery.name)
            if (store := self.elsewhere(name)) is not None and name_key(name) not in out:
                out[name_key(name)] = (name, store)
        return list(out.values())

    def stores(self) -> list[str]:
        """The other stores the family buys groceries from, most first, for the buttons."""
        pantry = self.services.maybe(keys.pantry)
        vendors = pantry.vendors() if pantry is not None else []
        seen: set[str] = set()
        out = []
        for vendor in vendors:
            if same_store(vendor, SAFEWAY) or name_key(vendor) in seen:
                continue
            seen.add(name_key(vendor))
            out.append(vendor)
        return out[:MAX_STORE_BUTTONS]

    def _question(self, results: dict[str, Any], member: Member | None) -> str | None:
        """The one grocery item not found that nobody has placed: the message asks where
        it's from. Things to Buy's items are in the cart because they're from Safeway."""
        buying = self.services.maybe(keys.buying)
        if buying is None:
            return None
        found = buying.from_store(member, SAFEWAY) if member is not None else None
        from_safeway = {name_key(list_entry(n)[0]) for n in found[1]} if found else set()
        return next(
            (
                line["name"]
                for line in results["items"]
                if line["status"] == "not_found"
                and name_key(line["name"]) not in from_safeway
                and self.store_of(line["name"]) is None
            ),
            None,
        )

    def _store_buttons(self, item: str, text: str) -> list[Button]:
        tap = {"item": item, "text": text}
        buttons = [Button(store, STORE_KIND, {**tap, "store": store}) for store in self.stores()]
        buttons.append(Button(ELSEWHERE_LABEL, STORE_KIND, {**tap, "store": ELSEWHERE}))
        buttons.append(Button(AT_SAFEWAY_LABEL, STORE_KIND, {**tap, "store": SAFEWAY}))
        return buttons

    async def on_store_button(self, event: InboundEvent) -> None:
        """A "Where's it from?" answer: the store is kept, and the message says so."""
        assert event.button is not None
        payload = event.button.payload
        item, store = str(payload["item"]), str(payload["store"])
        buying = self.services.maybe(keys.buying)
        if buying is None:
            return
        buying.remember(item, store=store)
        if store == SAFEWAY:
            noted = f"Noted: {item} is at Safeway, so it stays in the cart."
        elif store == ELSEWHERE:
            noted = (
                f"Noted: {item} isn't from Safeway, so I'll leave it off the cart. Tell me "
                "the store any time."
            )
        else:
            noted = f"Noted: {item} comes from {store}, so I'll leave it off the Safeway cart."
        if event.message_id is not None:
            await self.services.outbox.edit(
                event.member, event.message_id, f"{payload['text']}\n{noted}"
            )

    # ----- pairing ----------------------------------------------------------------------

    def connect(self, member: Member) -> str:
        """A new helper token, returned once; only its hash is kept."""
        token = "swh_" + secrets.token_urlsafe(32)
        self.db.execute(
            "INSERT INTO safeway_helpers (member_id, token_hash, created_at) VALUES (?, ?, ?)",
            (member.id, _hash(token), to_utc_iso(clock.now())),
        )
        return token

    def helpers(self) -> list[Helper]:
        rows = self.db.query("SELECT * FROM safeway_helpers WHERE revoked_at IS NULL ORDER BY id")
        return [
            Helper(
                r["id"],
                r["member_id"],
                datetime.fromisoformat(r["created_at"]),
                datetime.fromisoformat(r["last_seen_at"]) if r["last_seen_at"] else None,
            )
            for r in rows
        ]

    def revoke(self, helper_id: int) -> bool:
        return bool(
            self.db.update(
                "UPDATE safeway_helpers SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (to_utc_iso(clock.now()), helper_id),
            )
        )

    def helper_for(self, token: str | None) -> Helper | None:
        """The helper a bearer token belongs to, unless it's been revoked."""
        if not token:
            return None
        row = self.db.one(
            "SELECT * FROM safeway_helpers WHERE token_hash = ? AND revoked_at IS NULL",
            (_hash(token),),
        )
        if row is None:
            return None
        now = clock.now()
        self.db.execute(
            "UPDATE safeway_helpers SET last_seen_at = ? WHERE id = ?", (to_utc_iso(now), row["id"])
        )
        return Helper(row["id"], row["member_id"], datetime.fromisoformat(row["created_at"]), now)

    # ----- remembered products ----------------------------------------------------------

    def products(self) -> list[Product]:
        return [_product(r) for r in self.db.query("SELECT * FROM safeway_products ORDER BY name")]

    def product(self, name: str) -> Product | None:
        row = self.db.one("SELECT * FROM safeway_products WHERE name_key = ?", (name_key(name),))
        return _product(row) if row else None

    def _upsert(self, name: str, **columns: Any) -> None:
        name = _clean(name, MAX_NAME)
        if not name_key(name):
            raise InvalidResults("an item needs a name")
        sets = ", ".join(f"{c} = excluded.{c}" for c in columns)
        self.db.execute(
            f"INSERT INTO safeway_products (name_key, name, {', '.join(columns)}, updated_at) "
            f"VALUES (?, ?, {', '.join('?' for _ in columns)}, ?) "
            f"ON CONFLICT(name_key) DO UPDATE SET {sets}, updated_at = excluded.updated_at",
            (name_key(name), name, *columns.values(), to_utc_iso(clock.now())),
        )

    def remember(self, name: str, product: dict[str, Any]) -> None:
        """A helper's choice: `product` as validated by `check_product`."""
        self._upsert(
            name, product_id=product["id"], product_name=product["name"], size=product["size"]
        )

    def set_search_words(self, name: str, words: str) -> None:
        """Search for these words next time, and pick the product again."""
        if (orders := self.services.maybe(keys.safeway_orders)) is not None:
            orders.repick(name)  # SG4: the history's picks go too
        self._upsert(
            name,
            search_words=_clean(words, MAX_SEARCH) or None,
            product_id=None,
            product_name=None,
            size=None,
        )

    def forget(self, name: str) -> bool:
        if (orders := self.services.maybe(keys.safeway_orders)) is not None:
            orders.repick(name)  # SG4
        return bool(
            self.db.update("DELETE FROM safeway_products WHERE name_key = ?", (name_key(name),))
        )

    # ----- jobs ---------------------------------------------------------------------------

    def last_fill(self) -> dict[str, Any] | None:
        """WS16: the last fill a helper finished: when, how many it added of how many."""
        row = self.db.one(
            "SELECT results, finished_at FROM safeway_jobs WHERE status = 'done' "
            "AND finished_at IS NOT NULL ORDER BY finished_at DESC, id DESC LIMIT 1"
        )
        if row is None:
            return None
        lines = json.loads(row["results"] or "{}").get("items", [])
        return {
            "at": datetime.fromisoformat(row["finished_at"]),
            "added": sum(1 for x in lines if x.get("status") == "added"),
            "of": len(lines),
        }

    def open_job(self) -> Job | None:
        row = self.db.one(
            "SELECT * FROM safeway_jobs WHERE status IN ('queued', 'claimed') ORDER BY id LIMIT 1"
        )
        return _job(row) if row else None

    def job(self, job_id: int) -> Job | None:
        row = self.db.one("SELECT * FROM safeway_jobs WHERE id = ?", (job_id,))
        return _job(row) if row else None

    def list_items(self) -> list[dict[str, Any]]:
        """The grocery list as cart items: a name and a quantity, merged by name."""
        items: dict[str, dict[str, Any]] = {}
        orders = self.services.maybe(keys.safeway_orders)
        on_order = orders.on_order_items() if orders is not None else set()  # SG3
        for grocery in self.groceries.needed():
            name, qty = list_entry(grocery.name)
            key = name_key(name)
            if not key or item_key(name) in on_order or self.elsewhere(name):  # SG3, SG5
                continue
            if orders is not None and name == _clean(grocery.name, MAX_NAME):
                qty = orders.usual_for(name) or qty  # SG8: no number given: what they settled on
            if key in items:
                items[key]["qty"] = min(items[key]["qty"] + qty, MAX_QTY)
            elif len(items) < MAX_ITEMS:
                items[key] = {"name": name, "qty": qty}
        return list(items.values())

    def things_to_buy(
        self, member: Member, taken: list[dict[str, Any]]
    ) -> tuple[str, list[dict[str, Any]]]:
        """L2b: the open things to buy that usually come from Safeway, as cart items, and the
        list's name. Ones already among `taken` (the grocery items) aren't offered twice."""
        buying = self.services.maybe(keys.buying)
        found = buying.from_store(member, "Safeway") if buying is not None else None
        if found is None:
            return "", []
        nl, names = found
        orders = self.services.maybe(keys.safeway_orders)
        on_order = orders.on_order_items() if orders is not None else set()  # SG3
        taken_keys = {name_key(i["name"]) for i in taken}
        items = []
        for raw in names:
            name, qty = list_entry(raw)
            key = name_key(name)
            if item_key(name) in on_order:
                continue
            if key and key not in taken_keys and len(taken) + len(items) < MAX_ITEMS:
                taken_keys.add(key)
                items.append({"name": name, "qty": qty})
        return nl.name, items

    def queue(self, member: Member, items: list[dict[str, Any]], action_id: int | None) -> Job:
        job_id = self.db.execute(
            "INSERT INTO safeway_jobs (member_id, action_id, items, status, created_at) "
            "VALUES (?, ?, ?, 'queued', ?)",
            (member.id, action_id, json.dumps(items), to_utc_iso(clock.now())),
        )
        job = self.job(job_id)
        assert job is not None
        return job

    def claim(self, helper: Helper) -> dict[str, Any] | None:
        """The oldest queued job for this helper, claimed once; None when there's none."""
        while (job := self._next_queued()) is not None:
            claimed = self.db.update(
                "UPDATE safeway_jobs SET status = 'claimed', helper_id = ?, claimed_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (helper.id, to_utc_iso(clock.now()), job.id),
            )
            if claimed:
                return self.for_helper(job)
        return None

    def _next_queued(self) -> Job | None:
        row = self.db.one("SELECT * FROM safeway_jobs WHERE status = 'queued' ORDER BY id LIMIT 1")
        return _job(row) if row else None

    def for_helper(self, job: Job) -> dict[str, Any]:
        """What the helper gets: each item with what to search for, and the remembered product."""
        family = self._family()
        items = []
        for i in job.items:
            if i.get("vague"):  # SG7: asked about on its own, or not found
                continue
            if i.get("chosen"):  # SG7: a product a person tapped
                product = {"id": i["id"], "name": i["chosen"], "size": i.get("size") or ""}
                items.append({"name": i["name"], "qty": i["qty"], "search": short_name(i["chosen"]),
                              "product": product if i.get("id") else None})  # fmt: skip
                continue
            items.append(self._helper_item(i["name"], i["qty"], family))
        return {"id": job.id, "items": items}

    def for_helper_item(self, name: str, qty: int) -> dict[str, Any]:
        """One item as the helper gets it: what to search for, and the product to add."""
        return self._helper_item(name, qty, self._family())

    def _family(self) -> list[Known]:
        orders = self.services.maybe(keys.safeway_orders)
        return orders.known() if orders is not None else []

    def _helper_item(self, name: str, qty: int, family: list[Known]) -> dict[str, Any]:
        orders = self.services.maybe(keys.safeway_orders)
        choice = orders.choice(name) if orders is not None else None
        if choice is not None:  # SG4: what they buy, said or picked comes first
            product = None
            if choice.product_id:
                product = {"id": choice.product_id, "name": choice.product_name,
                           "size": choice.size}  # fmt: skip
            # A product known only from an email is searched for by its exact name.
            search = short_name(choice.product_name)
            return {"name": name, "qty": qty, "search": search, "product": product}
        known = self.product(name)
        product = None
        # SG10: one sharing no word with the item was a bad top result (ground beef for
        # "pound plus bar", remembered before SG6's word check).
        alike = known and words(name) & words(short_name(known.product_name or ""))
        if (
            known
            and known.product_id
            and alike
            and not (orders and orders.turned_down(known.product_id))
        ):
            product = {"id": known.product_id, "name": known.product_name, "size": known.size}
        if known and known.search_words:
            search = known.search_words
        else:  # SG6: with the brand of a like item they buy ("O Organics silken tofu")
            search = (brand_search(name, family) if product is None else None) or name
        return {"name": name, "qty": qty, "search": search, "product": product}

    # ----- choosing before adding (SG6) ---------------------------------------------------

    async def candidates(self, job_id: int, helper: Helper, raw: Any) -> dict[str, Any]:
        """The helper's search results for a claimed job's items: one product id per item,
        or none. What's picked is kept for the job's message."""
        row = self.db.one(
            "SELECT * FROM safeway_jobs WHERE id = ? AND helper_id = ? AND status = 'claimed'",
            (job_id, helper.id),
        )
        if row is None:
            raise InvalidResults("no such job waiting on this helper")
        job = _job(row)
        found = check_candidates(raw, [i["name"] for i in job.items])
        chosen = {i["name"]: i["chosen"] for i in job.items if i.get("chosen")}
        why: dict[str, str] = {}
        picks = await self._choose(job.member_id, found, why, chosen)
        now = to_utc_iso(clock.now())
        for name, result in picks.items():
            self.db.execute(
                "INSERT INTO safeway_picks (job_id, item_name, product_id, product_name, "
                "picked_at) VALUES (?, ?, ?, ?, ?)",
                (job.id, name, result.id if result else None, result.name if result else None,
                 now),
            )  # fmt: skip
        return _answer(picks, why)

    async def pick(self, helper: Helper, raw: Any) -> dict[str, Any]:
        """The popup's own fill asks the same way, with no job: a pick in stock is a guess
        for the item at once (no results come back to Themi for it). SG11: the side panel
        asks a person about new picks (`check`), so only what they buy is learned here, and
        those are `known`."""
        check = isinstance(raw, dict) and raw.get("check") is True
        names = []
        for entry in raw.get("items", []) if isinstance(raw, dict) else []:
            name = entry.get("name") if isinstance(entry, dict) else None
            if isinstance(name, str) and 0 < len(name) <= MAX_NAME:
                names.append(" ".join(name.split()))
        found = check_candidates(raw, names)
        why: dict[str, str] = {}
        picks = await self._choose(helper.member_id, found, why)
        orders = self.services.maybe(keys.safeway_orders)
        now = to_utc_iso(clock.now())
        known = {n for n, r in picks.items() if r is not None and self._is_known(n, r)}
        for name, result in picks.items():
            settled = name in known or not check
            if result is not None and result.in_stock and orders is not None and settled:
                orders.learn_pick(name, result.product, "guessed")
            self.db.execute(
                "INSERT INTO safeway_picks (job_id, item_name, product_id, product_name, "
                "picked_at) VALUES (NULL, ?, ?, ?, ?)",
                (name, result.id if result else None, result.name if result else None, now),
            )
        return _answer(picks, why, known if check else set())

    def _is_known(self, name: str, result: Result) -> bool:
        """Whether a search result is what the family already buys or picked for the item."""
        orders = self.services.maybe(keys.safeway_orders)
        choice = orders.choice(name) if orders is not None else None
        if choice is None or choice.evidence == "guessed":
            return False
        return _named_result([result], choice.product_name) is not None

    async def _choose(
        self,
        member_id: int,
        found: dict[str, list[Result]],
        why: dict[str, str],
        chosen: dict[str, str] | None = None,
    ) -> dict[str, Result | None]:
        """Picks for the searched items. A product they buy, or one a person tapped, that's
        known only by name is the result with that name, with no model call. `why` is told
        what kept an item from a pick, when it isn't just that no result was right (SG10:
        the popup says so)."""
        orders = self.services.maybe(keys.safeway_orders)
        wanted = dict(chosen or {})
        picks: dict[str, Result | None] = {}
        rest: dict[str, list[Result]] = {}
        for name, results in found.items():
            if name not in wanted and orders is not None:
                choice = orders.choice(name)
                if choice is not None and not choice.product_id:
                    wanted[name] = choice.product_name
            if name in wanted:
                exact = _named_result(results, wanted[name])
                if exact is not None or name in (chosen or {}):
                    picks[name] = exact
                    continue
            rest[name] = results
        if rest:
            family = summary(orders.known(), orders.aisles()) if orders is not None else ""
            family = family or "Nothing bought yet."
            picks |= await choose(self.services, member_id, rest, family, why)
        return {name: picks.get(name) for name in found}

    # ----- the cart at checkout (SG8) ----------------------------------------------------

    def checkout(self, helper: Helper, raw: Any) -> bool:
        """A snapshot of the cart as someone heads to checkout; whether it was kept."""
        from themi_home.safeway_checkout import Checkout

        return Checkout(self).take(helper, raw)

    # ----- vague items (SG7) --------------------------------------------------------------

    def _mark_vague(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The cart's items, a vague one marked "ask" (its own question). One with no
        history is searched like anything new (SG10)."""
        orders = self.services.maybe(keys.safeway_orders)
        if orders is None:
            return items
        out = []
        for item in items:
            vague = orders.vague(item["name"]) is not None
            out.append({**item, "vague": "ask"} if vague else item)
        return out

    def _which(self, item: str) -> list[dict[str, Any]]:
        orders = self.services.maybe(keys.safeway_orders)
        offered = orders.vague(item) if orders is not None else None
        out = []
        for known, qty in offered or []:
            label = short_name(known.product_name)[:MAX_LABEL]
            out.append({"label": label + (f" ({qty})" if qty > 1 else ""),
                        "product": known.product_name, "id": known.product_id,
                        "size": known.size, "qty": qty})  # fmt: skip
        return out

    def _which_buttons(self, item: str, text: str, options: list[dict[str, Any]]) -> list[Button]:
        tap = {"item": item, "text": text, "options": options}
        buttons = [
            Button(o["label"], WHICH_KIND, {**tap, "option": n}) for n, o in enumerate(options)
        ]
        return [*buttons, Button("Done", WHICH_KIND, {**tap, "done": True})]

    async def _ask_which(self, member: Member, item: str, action_id: int | None) -> None:
        options = self._which(item)
        if not options:
            return
        text = f"Which {item} should I add?"
        await self.services.outbox.send(
            member,
            text,
            priority=Priority.NORMAL,
            kind="safeway",
            buttons=self._which_buttons(item, text, options),
            dedupe_key=f"safeway-which-{action_id}-{name_key(item)}",
        )

    async def on_which_button(self, event: InboundEvent) -> None:
        """A tap on "Which cereal should I add?": that product goes in the cart through a
        one-item job, at its usual quantity; Done ends the question."""
        assert event.button is not None
        payload = event.button.payload
        item, text, options = str(payload["item"]), str(payload["text"]), payload["options"]
        if payload.get("done"):
            if event.message_id is not None:
                await self.services.outbox.edit(event.member, event.message_id, f"{text}\nDone.")
            return
        option = options[int(payload["option"])]
        waiting = any(
            i.get("chosen") == option["product"]
            for row in self.db.query(
                "SELECT items FROM safeway_jobs WHERE status IN ('queued', 'claimed')"
            )
            for i in json.loads(row["items"])
        )
        if not waiting:
            self.queue(
                event.member,
                [{"name": item, "qty": int(option["qty"]), "chosen": option["product"],
                  "id": option["id"], "size": option["size"]}],
                None,
            )  # fmt: skip
        if event.message_id is not None:
            await self.services.outbox.edit(
                event.member,
                event.message_id,
                f"{text}\nAdding {option['label']}. Tap another, or Done.",
                self._which_buttons(item, text, options),
            )

    def _new_picks(self, job_id: int, results: dict[str, Any]) -> list[tuple[str, str]]:
        """The job's picks that went in the cart: (item, the product's name)."""
        added = {
            name_key(line["name"]): line["product"]["id"]
            for line in results["items"]
            if line["status"] == "added" and line["product"] is not None
        }
        out = []
        for row in self.db.query(
            "SELECT item_name, product_id, product_name FROM safeway_picks "
            "WHERE job_id = ? AND product_id IS NOT NULL ORDER BY id",
            (job_id,),
        ):
            if added.get(name_key(row["item_name"])) == row["product_id"]:
                out.append((str(row["item_name"]), short_name(str(row["product_name"]))))
        return out

    def shopping_list(self, member: Member) -> dict[str, Any]:
        """SW1: what the helper's popup shows, the items a cart would be filled from (as
        `fill_safeway_cart` takes them), each like a job's item plus where it's from:
        "groceries" or the things-to-buy list's name. `waiting` is a cart queued or claimed.
        SG11: the products an item offers, the stores to offer for one Safeway hasn't got,
        and the items nobody has placed (`safeway_panel`).
        Reading only: nothing is staged and no list is made."""
        groceries = self.list_items()
        list_name, extras = self.things_to_buy(member, groceries)
        family = self._family()
        items = [
            {**self._helper_item(i["name"], i["qty"], family), "from": "groceries"}
            for i in groceries
        ]
        items += [
            {**self._helper_item(i["name"], i["qty"], family), "from": list_name} for i in extras
        ]
        items = [{**i, **self.panel.offers(i["name"])} for i in items]
        return {
            "items": items,
            "waiting": self.open_job() is not None,
            "stores": self.stores(),
            "unplaced": self.panel.unplaced([i["name"] for i in groceries]),
        }

    async def finish(self, job_id: int, helper: Helper, raw: Any) -> str:
        """A helper's answer: validated, recorded, remembered, and told to the person.
        Returns the message sent."""
        row = self.db.one(
            "SELECT * FROM safeway_jobs WHERE id = ? AND helper_id = ? AND status = 'claimed'",
            (job_id, helper.id),
        )
        if row is None:
            raise InvalidResults("no such job waiting on this helper")
        job = _job(row)
        results = check_results(raw, job)
        done = self.db.update(
            "UPDATE safeway_jobs SET status = 'done', results = ?, finished_at = ? "
            "WHERE id = ? AND status = 'claimed'",
            (json.dumps(results), to_utc_iso(clock.now()), job.id),
        )
        if not done:
            raise InvalidResults("the job was answered already")
        orders = self.services.maybe(keys.safeway_orders)
        tapped = all(i.get("chosen") for i in job.items)  # SG7: a person's pick
        for line in results["items"]:
            if line["status"] == "added" and line["product"] is not None:
                self.remember(line["name"], line["product"])
                if orders is not None:  # SG4: a guess, or the id of a product they buy
                    orders.learn_pick(
                        line["name"], line["product"], "chosen" if tapped else "guessed"
                    )
        if tapped and all(line["status"] == "added" for line in results["items"]):
            return ""  # the question's own message says it's being added
        member = self.services.store.get_member(job.member_id)
        asked = None if results["stopped"] else self._question(results, member)
        text = result_text(
            results, left_off=self.left_off(), asked=asked, picked=self._new_picks(job.id, results)
        )
        if member is not None:
            await self.services.outbox.send(
                member,
                text,
                priority=Priority.NORMAL,
                kind="safeway",
                buttons=self._store_buttons(asked, text) if asked else (),
                dedupe_key=f"safeway-job-{job.id}",
                link_preview=False,
            )
        return text

    async def expire_stale(self) -> int:
        """Scheduler job: a job nobody claimed in 2 hours, or claimed and never answered in
        30 minutes, expires and sends the list with search links instead."""
        now = clock.now()
        rows = self.db.query(
            "SELECT * FROM safeway_jobs WHERE (status = 'queued' AND created_at <= ?) "
            "OR (status = 'claimed' AND claimed_at <= ?)",
            (to_utc_iso(now - UNCLAIMED_FOR), to_utc_iso(now - UNANSWERED_FOR)),
        )
        expired = 0
        for row in rows:
            if not self.db.update(
                "UPDATE safeway_jobs SET status = 'expired', finished_at = ? "
                "WHERE id = ? AND status = ?",
                (to_utc_iso(now), row["id"], row["status"]),
            ):
                continue
            expired += 1
            job = _job(row)
            member = self.services.store.get_member(job.member_id)
            if member is None:
                continue
            why = (
                "The Safeway helper didn't pick up the cart"
                if row["status"] == "queued"
                else "The Safeway helper didn't finish the cart"
            )
            await self.services.outbox.send(
                member,
                f"{why}, so here's the list with Safeway links instead.\n" + links_text(job.items),
                priority=Priority.NORMAL,
                kind="safeway",
                dedupe_key=f"safeway-job-{job.id}",
                link_preview=False,
            )
        return expired

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        items = [
            {"name": _clean(i["name"], MAX_NAME), "qty": int(i["qty"])} for i in payload["items"]
        ]
        existing = self.db.one(
            "SELECT * FROM safeway_jobs WHERE action_id = ?", (ctx.action_id,)
        )  # a retry: the job is there already
        if existing is None and not self.helpers():
            return "The Safeway helper isn't connected, so here's the list with links.\n" + (
                links_text(items)
            )
        marked = self._mark_vague(items) if existing is None else json.loads(existing["items"])
        plain = [i for i in marked if not i.get("vague")]
        asks = [i["name"] for i in marked if i.get("vague") == "ask"]
        if existing is None:
            if plain:
                self.queue(ctx.member, marked, ctx.action_id)
            for name in asks:  # SG7: its own question, and nothing added until an answer
                await self._ask_which(ctx.member, name, ctx.action_id)
        parts = []
        if plain:
            parts.append(
                f"I'll have the Safeway helper fill the cart with {_things(len(plain))} next "
                "time Safeway is open in Chrome. If it hasn't in 2 hours, I'll send the list "
                "instead."
            )
        if asks:
            parts.append(f"I'll ask which {and_list(asks)} to add.")
        return " ".join(parts)


# ----- what the helper sends -------------------------------------------------------------


def check_product(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise InvalidResults("a product must be an object")
    pid = raw.get("id")
    if not isinstance(pid, str) or not re.fullmatch(r"\d{1,20}", pid):
        raise InvalidResults("a product id is Safeway's digits")
    name, size = raw.get("name"), raw.get("size", "")
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_PRODUCT_NAME:
        raise InvalidResults("a product needs a name of at most 200 characters")
    if not isinstance(size, str) or len(size) > MAX_SIZE:
        raise InvalidResults("a product's size is at most 40 characters")
    price = raw.get("price")
    if price is not None and (
        isinstance(price, bool) or not isinstance(price, int | float) or not 0 <= price < 10000
    ):
        raise InvalidResults("a price is a number")
    return {"id": pid, "name": _clean(name, MAX_PRODUCT_NAME), "size": _clean(size, MAX_SIZE)}


def check_results(raw: Any, job: Job) -> dict[str, Any]:
    """The helper's answer for `job`, checked: only the job's items, each once, with a
    known status, a sane quantity and a well-formed product."""
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        raise InvalidResults("results need a list of items")
    if len(raw["items"]) > len(job.items):
        raise InvalidResults("more results than items")
    wanted = {name_key(i["name"]): i["name"] for i in job.items}
    seen: set[str] = set()
    lines = []
    for line in raw["items"]:
        if not isinstance(line, dict):
            raise InvalidResults("each result must be an object")
        name = line.get("name")
        key = name_key(name) if isinstance(name, str) and len(name) <= MAX_NAME else ""
        if key not in wanted:
            raise InvalidResults("a result for an item that isn't in the job")
        if key in seen:
            raise InvalidResults("an item answered twice")
        seen.add(key)
        status = line.get("status")
        if status not in RESULT_STATUSES:
            raise InvalidResults("unknown status")
        qty = line.get("qty", 1)
        if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= MAX_QTY:
            raise InvalidResults("a quantity is 1 to 20")
        product = line.get("product")
        lines.append(
            {
                "name": wanted[key],
                "status": status,
                "qty": qty,
                "product": None if product is None else check_product(product),
            }
        )
    stopped = raw.get("stopped")
    if stopped is not None and not isinstance(stopped, bool):
        raise InvalidResults("stopped is true or false")
    return {"items": lines, "stopped": bool(stopped)}


# ----- messages ---------------------------------------------------------------------------


def _named_result(results: list[Result], product_name: str) -> Result | None:
    """The result with this product's name: the same size first, then any size."""
    for same in (name_key, lambda n: name_key(short_name(n))):
        if found := next((r for r in results if same(r.name) == same(product_name)), None):
            return found
    return None


def _answer(
    picks: dict[str, Result | None], why: dict[str, str], known: set[str] | None = None
) -> dict[str, Any]:
    """Each item's pick, with `why` when there's none and it's known ("no-answer"), and
    `known` when it's what they already buy."""
    out: list[dict[str, Any]] = []
    for name, result in picks.items():
        reason = {"why": why[name]} if result is None and name in why else {}
        bought = {"known": True} if known and name in known else {}
        out.append({"name": name, "id": result.id if result else None, **reason, **bought})
    return {"picks": out}


def links_text(items: list[dict[str, Any]]) -> str:
    lines = []
    for item in items:
        qty = f" ({item['qty']})" if item["qty"] > 1 else ""
        lines.append(f"- {item['name']}{qty}: {search_link(item['name'])}")
    return "\n".join(lines)


def result_text(
    results: dict[str, Any],
    *,
    left_off: list[tuple[str, str]] | None = None,
    asked: str | None = None,
    picked: list[tuple[str, str]] | None = None,
) -> str:
    """ "9 things in the Safeway cart; oat milk was out of stock. Left off: pound plus bar
    (Trader Joe's). Ready when you are." The family's own item names only. SG5: `left_off`
    are the grocery items from other stores; `asked` is the one item not found whose store
    the message asks. SG6: `picked` are (item, product) Themi chose from search results,
    named once so a person can swap one: "New: I picked Silk Original for soy milk." """
    by: dict[str, list[str]] = {s: [] for s in RESULT_STATUSES}
    for line in results["items"]:
        if line["name"] != asked:
            by[line["status"]].append(line["name"])
    parts = []
    if by["out_of_stock"]:
        parts.append(f"{_was(by['out_of_stock'])} out of stock")
    if by["not_found"]:
        parts.append(f"I couldn't find {and_list(by['not_found'])}")
    if by["failed"]:
        parts.append(f"{_was(by['failed'])} not added")
    added = len(by["added"])
    head = f"{_things(added)} in the Safeway cart" if added else "Nothing went in the Safeway cart"
    text = head + ("; " + "; ".join(parts) if parts else "") + "."
    if results["stopped"]:
        return text + " The helper stopped partway: Safeway wants a sign-in in Chrome first."
    if picked:
        text += " New: I picked " + and_list([f"{p} for {i}" for i, p in picked]) + "."
    if left_off:
        text += " Left off: " + and_list([f"{name} ({store})" for name, store in left_off]) + "."
    if asked:
        text += f" I couldn't find {asked} at Safeway. Where's it from?"
    return text + (" Ready when you are." if added else "")


# ----- the tool ---------------------------------------------------------------------------


@staged_tool(
    "fill_safeway_cart",
    "Fill the family's Safeway cart from the grocery list ('fill the Safeway cart', 'do the "
    "weekly shop on Safeway'). The Safeway helper in their Chrome adds the items; a person "
    "always checks out. Takes the whole grocery list, plus the things to buy that usually "
    "come from Safeway; waits for their yes.",
    {},
)
async def fill_safeway_cart(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    safeway = ctx.services.maybe(keys.safeway)
    if safeway is None:
        raise ToolFailed("The Safeway cart isn't set up.")
    return cart_proposal(safeway, ctx.member)


def cart_proposal(safeway: Any, member: Member) -> Proposal:
    """The cart's proposal: the grocery list, and the things to buy that usually come from
    Safeway. The tool and the website's "Fill the Safeway cart" (WS2) both stage it."""
    if safeway.open_job() is not None:
        raise ToolDeclined("A Safeway cart is already waiting for the helper. Nothing was staged.")
    groceries = safeway.list_items()
    list_name, extras = safeway.things_to_buy(member, groceries)
    if not groceries and not extras and (left := safeway.left_off()):
        raise ToolDeclined(
            "Everything on the grocery list comes from another store ("
            + and_list([f"{name} from {store}" for name, store in left])
            + "), so there's nothing for the Safeway cart. Nothing was staged."
        )
    if not groceries and not extras:
        raise ToolDeclined(
            "The grocery list is empty and nothing to buy usually comes from Safeway, so "
            "there's nothing for the cart."
        )
    summary = f"{_named(groceries)} for the Safeway cart" if groceries else ""
    if extras:
        summary += (
            f", plus {_named(extras)} from {list_name}"
            if groceries
            else f"{_named(extras)} from {list_name} for the Safeway cart"
        )
    return Proposal(
        CATEGORY, summary[:1].upper() + summary[1:], EXECUTOR, {"items": groceries + extras}
    )


def _named(items: list[dict[str, Any]]) -> str:
    return and_list([f"{i['qty']} {i['name']}" if i["qty"] > 1 else i["name"] for i in items])


class SafewayModule(Module):
    """35c: the Safeway cart, filled by the helper extension."""

    name = "safeway"
    message_kinds = (MessageKind("safeway", "receptivity", held_by=("burnout", "trip")),)
    title = "Safeway cart"
    where = "Only in the United States, where Safeway delivers."
    group = GROCERIES
    icon = icons.SHOP
    actions = ("safeway_cart",)
    own_screen_only = ("safeway_cart",)  # CH4
    summary = "Fills the Safeway cart from the grocery list, with the helper extension."
    outside = Outside("Safeway's website, from your own browser")
    sample = (
        Said("fill the Safeway cart", me=True),
        Said(
            "I'll have the Safeway helper fill the cart next time Safeway is open in "
            "Chrome. Which cereal should I add?"
        ),
        Said("the oat one", me=True),
    )
    tool_groups = (home_groups.PANTRY,)
    requires = ("groceries",)
    optional = ("email_triage",)  # its orders come from Safeway's emails
    migrations = Path(__file__).parent / "safeway_schema"  # SG1
    ownership = own.tables(  # MG1
        {
            "safeway_checkouts": own.HOUSEHOLD,
            "safeway_item_products": own.HOUSEHOLD,
            "safeway_order_emails": own.HOUSEHOLD,
            "safeway_order_lines": own.HOUSEHOLD,
            "safeway_orders": own.HOUSEHOLD,
            "safeway_picks": own.HOUSEHOLD,
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi_home.groceries import (
            GroceryList,  # at install: at the top it would be an import cycle
        )
        from themi_home.web import safeway_pages

        ctx.web(
            safeway_pages.routes,
            MenuEntry(
                "/safeway",
                "Safeway",
                "The cart helper and remembered products",
                20,
                icons.SAFEWAY,
            ),
        )

        ctx.services.not_in_visits.append("/safeway/connect")  # AP4: a browser's own key
        ctx.accounts_section("accounts/safeway.html", 70, household=True)  # CR17a: a pointer
        cart = ctx.provide(SafewayCart(ctx.services, ctx.get(GroceryList)))
        cart.install()
        ctx.periodic("safeway.expire", timedelta(minutes=5), cart.expire_stale)
        orders = ctx.provide(SafewayOrders(ctx.services))  # SG1: orders from Safeway's emails
        orders.install()
        ctx.periodic("safeway.orders", timedelta(minutes=10), orders.catch_up)
