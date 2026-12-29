"""Moving from one linked account to another (IN14; the Accounts pages mock, "Move to another
account"): which account and what moves, what comes along, a page to check while both are read,
and finishing. Until it's finished one button takes it all back. Events are copied in the
background (IN15), and come off the old calendar only when they say so on the last page."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi import clock
from themi.accounts import InvalidValue, LinkedAccount, Member
from themi.accounts.connections import Connections
from themi.accounts.moving import AccountMoves, Move
from themi.accounts.together import and_list
from themi.calendars import CalendarError
from themi.calendars.carry import CalendarCarry
from themi.core import keys
from themi.localtime import time_words
from themi.web.kit import Kit

WHY = {  # an event that's left where it is, by `CalendarCarry`'s reason
    "guests": "It has guests, or someone else organized it.",
    "fixed": "Its calendar keeps it by itself.",
    "repeats": "It repeats, and Themi can't copy that there yet.",
}
NOT_YOURS = "That account isn't one of yours."
MOVES = {
    "mail": ("Mail", "Themi watches the new inbox. Old mail isn't moved."),
    "calendar": ("Calendars", "Coming events that Themi can write are copied."),
}


def link(services: Any, account: LinkedAccount) -> tuple[str, str] | None:
    """The link on an account's card, (address, words): to move, or to a move that's going."""
    moves: AccountMoves = services.get(keys.account_moves)
    if moves.of(account.id, "going"):
        return f"/accounts/{account.id}/moving", "Moving to another account: check it"
    if not moves.movable(account):
        return None
    # There has to be somewhere to go: an account they have, or a service to add one at
    connections: Connections = services.get(keys.connections)
    if not (moves.targets(account) or any(not s.own_section for s in connections.services())):
        return None
    return f"/accounts/{account.id}/move", "Move to another account"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    services = kit.app.services
    moves: AccountMoves = services.get(keys.account_moves)
    store = services.store

    def carry() -> CalendarCarry:
        return services.get(keys.calendar_carry)

    def own(member: Member, account_id: int) -> LinkedAccount | None:
        return next((a for a in store.linked_accounts(member.id) if a.id == account_id), None)

    def service(account: LinkedAccount) -> str:
        found = services.get(keys.connections).service(account.provider)
        return found.spoken if found else account.provider.capitalize()

    def names(old: LinkedAccount, new: LinkedAccount) -> tuple[str, str]:
        """What each is called: its service, or its address when both are at the same one."""
        if old.provider == new.provider:
            return old.address, new.address
        return service(old), service(new)

    @router.get("/accounts/{account_id:int}/move")
    async def choose(request: Request, account_id: int, to: int = 0) -> Response:
        """Step 1, and step 2 once they've said where to and what (`to`, and each use)."""
        session = kit.current(request)
        old = own(session.member, account_id)
        if old is None:
            return kit.redirect("/accounts", NOT_YOURS)
        if moves.of(old.id, "going"):
            return kit.redirect(f"/accounts/{old.id}/moving")
        targets = moves.targets(old)
        others = [a for a in store.linked_accounts(session.member.id) if a.id in targets]
        new = next((a for a in others if a.id == to), None)
        uses = [u for u in targets[new.id] if u in request.query_params] if new else []
        if new is not None and uses:
            look = None
            if "calendar" in uses:
                try:
                    look = await carry().look(old, new)
                except CalendarError:
                    return kit.redirect(
                        f"/accounts/{old.id}/move?to={new.id}",
                        f"{service(old)} isn't answering, so Themi can't see what's coming. Try "
                        "again in a minute.",
                    )
            return kit.with_flash(
                request, "accounts/move.html", session, step=2, old=old, new=new,
                along=[(u, MOVES[u][0], moves.along(old, u)) for u in uses], look=look,
                old_at=names(old, new)[0], new_at=names(old, new)[1],
            )  # fmt: skip
        return kit.with_flash(
            request, "accounts/move.html", session, step=1, old=old, old_at=service(old),
            others=[(a, service(a)) for a in others], to=to or (others[0].id if others else 0),
            uses=[(u, *MOVES[u]) for u in moves.movable(old)], nothing=new is not None,
        )  # fmt: skip

    @router.post("/accounts/{account_id:int}/move")
    async def start(request: Request, account_id: int) -> Response:
        session, form = await kit.checked(request)
        old = own(session.member, account_id)
        to = str(form.get("to", ""))
        new = own(session.member, int(to)) if to.isdecimal() else None
        if old is None or new is None:
            return kit.redirect("/accounts", NOT_YOURS)
        uses = [u for u in MOVES if u in form]
        try:
            if "calendar" in uses:
                moves.check(session.member, old, new, uses)
                asked = await carry().start(session.member, old, new, uses)
                if asked.action.status != "done":
                    return kit.redirect("/accounts", asked.message)
            else:
                moves.start(session.member, old, new, uses)
        except InvalidValue as exc:
            return kit.redirect(f"/accounts/{old.id}/move", str(exc))
        return kit.redirect(f"/accounts/{old.id}/moving")

    @router.get("/accounts/{account_id:int}/moving")
    def check(request: Request, account_id: int) -> Response:
        """Step 3 while it's going, and step 4 once it's finished."""
        session = kit.current(request)
        old = own(session.member, account_id)
        going = moves.of(old.id, "going") if old else []
        done = moves.of(old.id, "finished") if old and not going else []
        if old is None or not (going or done):
            return kit.redirect("/accounts", NOT_YOURS if old is None else None)
        new = store.get_linked_account((going or done)[-1].new_id)
        old_at, new_at = names(old, new)
        still = [says for u, says in USED.items() if old.used_for(u)]
        return kit.with_flash(
            request, "accounts/move.html", session, step=3 if going else 4, old=old, new=new,
            old_at=old_at, new_at=new_at, still=and_list(still),
            arrived=[arrived(m, new) for m in going if m.use == "mail"],
            events=carry().status(old.id) if any(m.use == "calendar" for m in going or done)
            else None, why=WHY,
        )  # fmt: skip

    def arrived(move: Move, new: LinkedAccount) -> str:
        """When the first new email came to the new inbox: "today at 9:12 am", or ""."""
        mail = services.maybe(keys.mail)
        first = mail.first_since(new.id, move.started_at) if mail is not None else None
        family = store.get_family()
        return _when(first, ZoneInfo(family.timezone if family else "UTC")) if first else ""

    @router.post("/accounts/{account_id:int}/moving/events/{what}")
    async def events(request: Request, account_id: int, what: str) -> Response:
        """The copied events: one that was refused tried again; and once it's finished, off the
        old calendar, back on it, or left there."""
        session, _ = await kit.checked(request)
        old = own(session.member, account_id)
        if old is None:
            return kit.redirect("/accounts", NOT_YOURS)
        going = any(m.use == "calendar" for m in moves.of(old.id, "going"))
        done = any(m.use == "calendar" for m in moves.of(old.id, "finished"))
        said = None
        if going and what == "again":
            carry().try_again(old)
        elif done and what == "off":
            said = await carry().take_off(session.member, old)
        elif done and what == "undo":
            said = await carry().put_back_on(session.member, old)
        elif done and what == "leave":
            carry().leave(old)
            return kit.redirect("/accounts", f"They stay on {old.address} as well.")
        waiting = said.message if said is not None and said.action.status != "done" else None
        return kit.redirect(f"/accounts/{old.id}/moving", waiting)

    @router.post("/accounts/{account_id:int}/moving/retire")
    async def retire(request: Request, account_id: int) -> Response:
        """What didn't move isn't used either: only once a move is finished."""
        session, _ = await kit.checked(request)
        old = own(session.member, account_id)
        if old is None or not moves.of(old.id, "finished") or moves.of(old.id, "going"):
            return kit.redirect("/accounts", NOT_YOURS if old is None else None)
        store.retire_account(session.member, old.id)
        return kit.redirect(f"/accounts/{old.id}/moving")

    @router.post("/accounts/{account_id:int}/moving/{what}")
    async def end(request: Request, account_id: int, what: str) -> Response:
        session, _ = await kit.checked(request)
        old = own(session.member, account_id)
        going = moves.of(old.id, "going") if old else []
        if old is None or not going or what not in ("back", "finish"):
            return kit.redirect("/accounts", NOT_YOURS if old is None else None)
        if what == "finish":
            if any(m.use == "calendar" for m in going) and carry().status(old.id).waiting:
                return kit.redirect(
                    f"/accounts/{old.id}/moving",
                    "Themi is still copying events. Finish after that.",
                )
            moves.finish(session.member, old)
            return kit.redirect(f"/accounts/{old.id}/moving")
        moves.back(session.member, old)
        new = store.get_linked_account(going[-1].new_id)
        return kit.redirect(
            "/accounts",
            f"Back to {names(old, new)[0]}, as it was before. {new.address} is still linked.",
        )

    return router


USED = {  # what else an account may be used for
    "mail": "its mail", "calendar": "its calendars", "contacts": "its contacts",
    "tasks": "its tasks", "documents": "its documents",
    "groceries": "its grocery list",
}  # fmt: skip


def _when(moment: datetime, timezone: ZoneInfo) -> str:
    then, today = moment.astimezone(timezone), clock.now().astimezone(timezone).date()
    day = "today" if then.date() == today else f"on {then:%-d %B}"
    return f"{day} at {time_words(then.time())}"
