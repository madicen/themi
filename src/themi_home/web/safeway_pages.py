"""The Safeway helper (35c): connecting it, and the products it remembers. Plus the small
JSON API the helper (the Chrome extension) uses, under /api/safeway/.

- Anyone in the family can connect a helper or revoke one. A new token is shown once, on the
  page the POST returns (never in a URL or a cookie), and kept only as a hash.
- The API takes the token as a bearer token and nothing else: no session cookie, so no CSRF
  to check. A missing, wrong or revoked token is a 401. A token can only claim and answer
  cart jobs, read and set remembered products, read the list a cart would be filled from
  (SW1: the popup shows it), send search results for Themi to pick from (SG6), send the
  cart as someone heads to checkout (SG8), send what Buy it again lists (SG9), and take an
  item off the list it shows, say which store it's from, or undo that (SG11).
- What the helper sends is checked (`themi_home.safeway.check_results`,
  `themi_home.safeway_picks.check_candidates`) and is data: product names are escaped here,
  and search results reach the model only inside a data block.
"""

from __future__ import annotations

import json
from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from themi.accounts import InvalidValue
from themi.core.tools import ToolDeclined, ToolFailed
from themi.modules.guides import guide
from themi.web.kit import Kit
from themi.web.markdown import render
from themi_home import keys
from themi_home.safeway import (
    MAX_NAME,
    Helper,
    InvalidResults,
    SafewayCart,
    cart_proposal,
    check_product,
)
from themi_home.safeway_checkout import InvalidSnapshot
from themi_home.safeway_orders import InvalidPurchases, Known, check_purchases
from themi_home.safeway_panel import InvalidChange
from themi_home.safeway_picks import InvalidCandidates

MAX_BODY = 64_000
MAX_CANDIDATES_BODY = 400_000  # SG6: up to 60 items of 10 search results


def evidence_words(known: Known, zone: ZoneInfo | None = None) -> str:
    """SG4: "Bought 3 times, last Dec 8" (in the family's time zone), "Guessed, not bought
    yet"."""
    if known.not_this:
        return "Turned down"
    if known.times_bought:
        times = "once" if known.times_bought == 1 else f"{known.times_bought} times"
        day = known.last_bought.astimezone(zone or UTC) if known.last_bought else None
        last = f", last {day:%b} {day.day}" if day else ""
        return ("Always. " if known.said else "") + f"Bought {times}{last}"
    if known.said:
        return "Always"
    if known.chosen_at:
        return "Picked, not bought yet"
    return "Guessed, not bought yet" if known.guessed_at else "From an order"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def safeway() -> SafewayCart:
        assert app.services.maybe(keys.safeway) is not None
        return app.services.maybe(keys.safeway)

    def zone() -> ZoneInfo:
        family = app.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def install_guide() -> Any:
        """SW1: the module's setup guide (installing the helper in Chrome), shown here too,
        since anyone can connect a helper and the Modules page is for admins."""
        from themi_home.safeway import SafewayModule

        text = guide(SafewayModule)
        return render(text.replace("$SITE", kit.ctx.base_url)) if text else None

    def page(request: Request, **values: Any) -> HTMLResponse:
        session = kit.current(request)
        names = {m.id: m.name for m in app.store.list_members()}
        helpers = [(h, names.get(h.member_id, "someone")) for h in safeway().helpers()]
        tab = request.query_params.get("tab", "buys")
        history = orders.history() if (orders := app.services.maybe(keys.safeway_orders)) else []
        return kit.with_flash(
            request,
            "safeway.html",
            session,
            tab=tab if tab in ("buys", "words") else "buys",
            last_fill=safeway().last_fill(),  # WS16: the helper's state in one row
            items=[item for item, _, _ in history],
            helpers=helpers,
            products=safeway().products(),
            history=history,
            evidence_words=lambda k: evidence_words(k, zone()),
            base_url=kit.ctx.base_url,
            guide=install_guide(),
            **values,
        )

    @router.get("/safeway", response_class=HTMLResponse)
    def safeway_page(request: Request) -> HTMLResponse:
        return page(request)

    @router.post("/safeway/fill")
    async def fill(request: Request) -> Response:
        """WS2: "Fill the Safeway cart" from Home or Lists: the same yes card the chat's
        fill_safeway_cart makes, staged through the trust tiers (always a yes)."""
        session, form = await kit.checked(request)
        back = "/lists?open=groceries#groceries" if form.get("back") == "lists" else "/"
        try:
            proposal = cart_proposal(safeway(), session.member)
        except (ToolDeclined, ToolFailed) as exc:
            return kit.redirect(back, str(exc).removesuffix(" Nothing was staged."))
        outcome = await app.services.autonomy.stage(
            proposal.category, session.member, proposal.summary, proposal.payload,
            proposal.executor, requested=True,
        )  # fmt: skip
        return kit.redirect(back, outcome.message)

    @router.post("/safeway/connect", response_class=HTMLResponse)
    async def connect(request: Request) -> HTMLResponse:
        session, _ = await kit.checked(request)
        token = safeway().connect(session.member)
        return page(request, new_token=token)

    @router.post("/safeway/helpers/{helper_id:int}/revoke")
    async def revoke(request: Request, helper_id: int) -> Response:
        await kit.checked(request)
        if safeway().revoke(helper_id):
            return kit.redirect("/safeway", "Disconnected that helper. Its token no longer works.")
        return kit.redirect("/safeway", "That helper was already disconnected.")

    @router.post("/safeway/products/search")
    async def search_words(request: Request) -> Response:
        _, form = await kit.checked(request)
        name = str(form.get("name", ""))
        orders = app.services.maybe(keys.safeway_orders)
        bought = {item for item, _, _ in orders.history()} if orders else set()
        if safeway().product(name) is None and name not in bought:  # WS16: or one it buys
            return kit.redirect("/safeway", "That item isn't remembered.")
        words = str(form.get("words", ""))
        safeway().set_search_words(name, words)
        if words.strip():
            return kit.redirect(
                "/safeway", f"Next time, the helper searches for “{words.strip()}”."
            )
        return kit.redirect("/safeway", "Next time, the helper searches for the item's name.")

    @router.post("/safeway/products/forget")
    async def forget(request: Request) -> Response:
        _, form = await kit.checked(request)
        name = str(form.get("name", ""))
        if safeway().forget(name):
            return kit.redirect("/safeway", "Forgotten. The helper will pick it again next time.")
        return kit.redirect("/safeway", "That item isn't remembered.")

    @router.post("/safeway/items/always")
    async def always(request: Request) -> Response:
        """SG4: a person says this product is the one for the item."""
        _, form = await kit.checked(request)
        orders = app.services.maybe(keys.safeway_orders)
        item, product = str(form.get("item", "")), str(form.get("product", ""))
        if orders is None or not orders.say(item, product):
            return kit.redirect("/safeway", "That product isn't kept for that item.")
        return kit.redirect("/safeway", f"The helper will always add it for {item}.")

    @router.post("/safeway/items/not-this")
    async def not_this(request: Request) -> Response:
        """SG4: not this product for its item, never again unless someone picks it."""
        _, form = await kit.checked(request)
        orders = app.services.maybe(keys.safeway_orders)
        if orders is None or not orders.turn_down(str(form.get("product", ""))):
            return kit.redirect("/safeway", "That product isn't kept.")
        return kit.redirect("/safeway", "Turned down. The helper won't add it again.")

    @router.post("/safeway/items/merge")
    async def merge(request: Request) -> Response:
        """SG2: two names for one item become one; their products join under the kept one."""
        _, form = await kit.checked(request)
        orders = app.services.maybe(keys.safeway_orders)
        source, into = str(form.get("from", "")).strip(), str(form.get("into", "")).strip()
        if orders is None or not source or not into:
            return kit.redirect("/safeway", "Say which item to merge into which.")
        try:
            moved = orders.merge(source, into)
        except InvalidValue:
            return kit.redirect("/safeway", "That isn't an item name.")
        if not moved:
            return kit.redirect("/safeway", f"No Safeway products are kept as “{source}”.")
        return kit.redirect("/safeway", f"Merged “{source}” into “{into}”.")

    @router.post("/safeway/items/move")
    async def move(request: Request) -> Response:
        """SG10: one product was matched to the wrong item; its others stay."""
        _, form = await kit.checked(request)
        orders = app.services.maybe(keys.safeway_orders)
        product, into = str(form.get("product", "")), str(form.get("into", "")).strip()
        try:
            moved = orders is not None and bool(into) and orders.move(product, into)
        except InvalidValue:
            return kit.redirect("/safeway", "That isn't an item name.")
        if not moved:
            return kit.redirect("/safeway", "Say what that product is.")
        return kit.redirect("/safeway", f"Moved it to “{into}”.")

    # ----- the helper's API -------------------------------------------------------------

    def helper(request: Request) -> Helper | None:
        auth = request.headers.get("Authorization", "")
        scheme, _, token = auth.partition(" ")
        return safeway().helper_for(token.strip()) if scheme.lower() == "bearer" else None

    def refused() -> JSONResponse:
        return JSONResponse({"error": "not connected"}, status_code=401)

    async def body(request: Request, limit: int = MAX_BODY) -> Any:
        raw = await request.body()
        if len(raw) > limit:
            raise InvalidResults("too long")
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise InvalidResults("not JSON") from exc

    @router.post("/api/safeway/claim")
    def claim(request: Request) -> Response:
        found = helper(request)
        if found is None:
            return refused()
        job = safeway().claim(found)
        if job is None:
            return Response(status_code=204)
        return JSONResponse({"job": job})

    @router.post("/api/safeway/jobs/{job_id:int}/results")
    async def results(request: Request, job_id: int) -> Response:
        found = helper(request)
        if found is None:
            return refused()
        try:
            await safeway().finish(job_id, found, await body(request))
        except InvalidResults as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse({"ok": True})

    @router.post("/api/safeway/jobs/{job_id:int}/candidates")
    async def candidates(request: Request, job_id: int) -> Response:
        """SG6: a job's search results; the answer is a product id or none per item."""
        found = helper(request)
        if found is None:
            return refused()
        try:
            picks = await safeway().candidates(
                job_id, found, await body(request, MAX_CANDIDATES_BODY)
            )
        except (InvalidResults, InvalidCandidates) as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse(picks)

    @router.post("/api/safeway/pick")
    async def pick(request: Request) -> Response:
        """SG6: the popup's own fill asks the same way, with no job."""
        found = helper(request)
        if found is None:
            return refused()
        try:
            picks = await safeway().pick(found, await body(request, MAX_CANDIDATES_BODY))
        except (InvalidResults, InvalidCandidates) as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse(picks)

    @router.post("/api/safeway/cart-snapshot")
    async def checkout(request: Request) -> Response:
        """SG8: the cart as someone heads to checkout. Kept at most once per 10 minutes."""
        found = helper(request)
        if found is None:
            return refused()
        try:
            kept = safeway().checkout(found, await body(request))
        except InvalidSnapshot as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse({"ok": True, "kept": kept})

    @router.post("/api/safeway/purchases")
    async def purchases(request: Request) -> Response:
        """SG9: products from Safeway's Buy it again page, as the page loaded them."""
        found = helper(request)
        if found is None:
            return refused()
        member = app.store.get_member(found.member_id)
        orders = app.services.maybe(keys.safeway_orders)
        if member is None or orders is None:
            return refused()
        try:
            products, window = check_purchases(await body(request, MAX_CANDIDATES_BODY))
        except InvalidPurchases as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse(
            {"ok": True, "read": await orders.learn_purchases(member, products, window)}
        )

    @router.get("/api/safeway/list")
    def shopping_list(request: Request) -> Response:
        found = helper(request)
        if found is None:
            return refused()
        member = app.store.get_member(found.member_id)
        if member is None:
            return refused()
        return JSONResponse(safeway().shopping_list(member))

    @router.post("/api/safeway/list/change")
    async def change_list(request: Request) -> Response:
        """SG11: a tap on an item in the helper's side panel. `do` is "remove", "have" (we
        have it), "store" (with `store`) or "undo". Answers with the list as it is now."""
        found = helper(request)
        if found is None:
            return refused()
        member = app.store.get_member(found.member_id)
        if member is None:
            return refused()
        panel = safeway().panel
        try:
            data = await body(request)
            name = data.get("name") if isinstance(data, dict) else None
            if not isinstance(name, str) or not 0 < len(name.strip()) <= MAX_NAME:
                raise InvalidChange("a change needs the item's name")
            what = data.get("do")
            if what in ("remove", "have"):
                panel.take_off(member, name, have=what == "have")
            elif what == "store":
                panel.place(member, name, str(data.get("store")))
            elif what == "undo":
                panel.undo(member, name)
            else:
                raise InvalidChange("no such change")
        except (InvalidResults, InvalidChange) as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse({"ok": True, **safeway().shopping_list(member)})

    @router.get("/api/safeway/products")
    def products(request: Request) -> Response:
        if helper(request) is None:
            return refused()
        return JSONResponse(
            {
                "products": [
                    {
                        "name": p.name,
                        "search": p.search_words,
                        "product": (
                            {"id": p.product_id, "name": p.product_name, "size": p.size or ""}
                            if p.product_id
                            else None
                        ),
                    }
                    for p in safeway().products()
                ]
            }
        )

    @router.put("/api/safeway/products")
    async def set_product(request: Request) -> Response:
        if helper(request) is None:
            return refused()
        try:
            data = await body(request)
            if not isinstance(data, dict) or not isinstance(data.get("name"), str):
                raise InvalidResults("a product needs the item's name")
            product = check_product(data.get("product"))
            safeway().remember(data["name"], product)
            if (orders := app.services.maybe(keys.safeway_orders)) is not None:
                orders.learn_pick(data["name"], product, "chosen")  # SG4: a person's pick
        except InvalidResults as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return JSONResponse({"ok": True})

    return router
