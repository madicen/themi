"""SG11: what the helper's side panel does with the list it shows: take an item off (or say
the family has it), say it's from another store, and offer the products they've bought.

- Taking an item off is a person's own tap, as on the Lists page, so it's done at once. The
  last thing each person changed can be undone, until Themi restarts. A helper's token can
  put back only what it took off, and never add anything of its own.
- A thing to buy is ticked off its list, so undoing it brings back the same item.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from themi.accounts import Member
from themi.standard.lists import name_key
from themi_home import keys
from themi_home.buying import same_store

if TYPE_CHECKING:
    from themi_home.safeway import SafewayCart

MAX_PRODUCTS = 4
SAFEWAY = "Safeway"
ELSEWHERE = "another store"


class InvalidChange(ValueError):
    """What the panel asked for can't be done; nothing changed."""


class Panel:
    def __init__(self, cart: SafewayCart, entry: Callable[[str], tuple[str, int]]) -> None:
        self.cart = cart
        self.services = cart.services
        self.entry = entry  # a list line's name and quantity
        self._undo: dict[int, tuple[str, Callable[[], None]]] = {}

    # ----- what each item offers ------------------------------------------------------------

    def offers(self, name: str) -> dict[str, Any]:
        """`products`: what the family has bought or picked for the item, when there's more
        than one to choose between. `ask`: it's vague (SG7), so the panel asks which."""
        orders = self.services.maybe(keys.safeway_orders)
        if orders is None:
            return {}
        vague = orders.vague(name)
        if vague is not None:
            offered = vague
        else:
            known = [
                k for k in orders.known(name) if not k.not_this and (k.times_bought or k.chosen_at)
            ]
            known.sort(key=lambda k: -k.times_bought)
            offered = [(k, orders.usual_qty(k.product_name)) for k in known[:MAX_PRODUCTS]]
        if len(offered) < 2 and vague is None:
            return {}
        products = [
            {"id": k.product_id, "name": k.product_name, "size": k.size or "", "qty": qty,
             "times": k.times_bought}
            for k, qty in offered
        ]  # fmt: skip
        return {"products": products, **({"ask": True} if vague is not None else {})}

    def unplaced(self, names: list[str]) -> list[str]:
        """The items whose store nobody has said: worth asking about when Safeway has none."""
        if self.services.maybe(keys.buying) is None:
            return []
        return [n for n in names if self.cart.store_of(n) is None]

    # ----- taking items off -----------------------------------------------------------------

    def take_off(self, member: Member, name: str, *, have: bool) -> None:
        """Off the grocery list or Things to Buy, wherever the cart would take it from."""
        key = name_key(name)
        groceries = self.cart.groceries
        lines = [g for g in groceries.needed() if name_key(self.entry(g.name)[0]) == key]
        if lines:
            pantry = self.services.maybe(keys.pantry)
            for line in lines:
                if have and pantry is not None:
                    pantry.set_status(line.name, "plenty", source="list", by=member)
                groceries.finish(line.name, "bought" if have else "removed")

            def put_back() -> None:
                for line in lines:
                    groceries.add([line.name], by=member, why=line.reason)

            self._undo[member.id] = (key, put_back)
            return
        buying = self.services.maybe(keys.buying)
        found = buying.from_store(member, SAFEWAY) if buying is not None else None
        if buying is None or found is None:
            raise InvalidChange("that isn't on the list")
        lists = buying.lists
        offered = {name_key(n) for n in found[1]}
        items = [
            i
            for i in found[0].open_items
            if name_key(i.name) in offered and name_key(self.entry(i.name)[0]) == key
        ]
        if not items:
            raise InvalidChange("that isn't on the list")
        for item in items:
            lists.tick(item, True, member)

        def untick() -> None:
            for item in items:
                lists.tick(item, False, member)

        self._undo[member.id] = (key, untick)

    def place(self, member: Member, name: str, store: str) -> None:
        """Where an item comes from: one of the family's stores, another one, or Safeway."""
        buying = self.services.maybe(keys.buying)
        if buying is None:
            raise InvalidChange("Things to Buy is off")
        if store not in (*self.cart.stores(), ELSEWHERE, SAFEWAY):
            raise InvalidChange("that store wasn't offered")
        key = name_key(name)
        if key not in {name_key(i["name"]) for i in self.cart.shopping_list(member)["items"]}:
            raise InvalidChange("that isn't on the list")
        was = self.cart.store_of(name)
        if was is not None and same_store(was, store):
            return
        buying.remember(name, store=store)

        def back() -> None:
            if was is None:
                buying.forget_store(name)
            else:
                buying.remember(name, store=was)

        self._undo[member.id] = (key, back)

    def undo(self, member: Member, name: str) -> None:
        """The member's last change, if it was to this item."""
        key, back = self._undo.get(member.id, ("", None))
        if back is None or key != name_key(name):
            raise InvalidChange("there's nothing to undo")
        del self._undo[member.id]
        back()
