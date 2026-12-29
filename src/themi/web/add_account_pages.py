"""Adding an account at any service (IN7; the Accounts pages mock): pick the service, sign in,
and say what Themi may use it for, and which calendars it reads. The same pages change those uses
and take a new app password, and `others` is the part of Accounts for services without a section
of their own.

An app password is never shown again: not when it was wrong, and not in the address."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi import clock
from themi.accounts import AccountsError, InvalidValue, LinkedAccount, Member
from themi.accounts.connections import Connections, NoAnswer, Service, WrongPassword
from themi.calendars import MAIN, CalendarError
from themi.core import keys
from themi.localtime import time_words
from themi.outside import host_of
from themi.storage.secrets import Secret
from themi.web.kit import Kit

NOT_YOURS = "That account isn't one of yours."
USES = {
    "mail": ("Mail", "Reads new mail in the inbox and sorts it. It never deletes any, and sends "
                     "only after you say yes."),
    "calendar": ("Calendars", "Reads what's on, and adds or changes events when you ask."),
    "contacts": ("Contacts", "Looks up someone's number, email or birthday when you ask. It never "
                             "changes them."),
    "tasks": ("Tasks", "Takes each task you add there as something you asked Themi for, then ticks "
                       "it off. What's there already stays."),
    "groceries": ("Groceries", "Keeps a list called Groceries there in step with the grocery list, "
                               "both ways."),
}  # fmt: skip
# These start off, where there's more to use an account for: contacts are other people's numbers,
# and each person asks for that (F66g); taking tasks in changes someone's own list (IN18)
ASKED_FOR = ("contacts", "tasks", "groceries")


def others(services: Any, member: Member) -> dict[str, Any]:
    """Their accounts at the services without a section of their own, as Accounts shows
    them. Nothing at all in a Themi with only Google, whose section says it."""
    connections: Connections = services.get(keys.connections)
    offered = [s for s in connections.services() if not s.own_section]
    reader = services.maybe(keys.calendars)
    family = services.store.get_family()
    timezone = ZoneInfo(family.timezone if family else "UTC")
    cards = [
        _card(connections, reader, a, connections.service(a.provider), timezone)
        for a in services.store.linked_accounts(member.id)
        if a.kind == "password" or a.provider in {s.name for s in offered}
    ]
    return {
        "accounts": cards,
        "shown": bool(cards or offered),
        "tasks": connections.anywhere("tasks"),
    }


def _card(
    connections: Connections,
    reader: Any,
    account: LinkedAccount,
    service: Service | None,
    timezone: ZoneInfo,
) -> dict[str, Any]:
    title = service.spoken if service else account.provider.capitalize()
    silent = connections.silent_since(account) if service else None
    lost = not account.enabled and not account.retired
    passworded = account.kind == "password"
    secret = service.secret if service else "app password"
    short = secret.split()[-1]
    company = (service.company if service else "") or title
    note = ""
    if account.retired:
        state, tone = "Retired", ""
        note = "Themi doesn't use this account any more, and keeps what it learned from it."
    elif lost:
        state, tone = (f"Needs a new {short}" if passworded else "Needs signing in"), "bad"
        if passworded:
            why = f" {service.why_lost}" if service and service.why_lost else ""
            note = (
                f"{title} stopped accepting Themi's {secret}.{why} Make a new one and enter "
                "it here. What Themi read before then is still here."
            )
        else:
            note = (
                f"{company} says Themi's access was taken back. If you did that, there's nothing "
                "to do."
            )
    elif service is None:
        state, tone = "Not in use", ""
        note = f"The part of Themi that reads {title} is switched off."
    elif silent is not None:
        state, tone = "Not answering", "warn"
        note = f"{title} isn't answering. Themi keeps trying, and there's nothing for you to do."
    else:
        state, tone = "Working", "good"
    lines: list[tuple[str, str]] = []
    later: tuple[str, ...] = ()
    if tone == "good" and service is not None:
        able, later = connections.can_use(account), connections.not_allowed_yet(account)
        for use, (name, _) in USES.items():
            if use in service.cant:
                lines.append((name, service.cant[use]))
            elif use in able:
                lines.append((name, _does(reader, account, use)))
            elif use in later:
                lines.append((name, "Not allowed yet"))
    since = _since(account.lost_at, timezone) if lost else _for(silent)
    return {
        "id": account.id,
        "address": account.address,
        "says": ", ".join(x for x in (_where(account) or title, since) if x),
        "state": state,
        "tone": tone,
        "note": note,
        "lines": lines,
        "lost": lost,
        "password": short if lost and passworded and service is not None else "",
        "again": service.name if lost and not passworded and service else "",
        "allow": service.name if later and service else "",
        "uses": not lost and not account.retired and service is not None,
    }


def _where(account: LinkedAccount) -> str:
    """The server its owner typed in (IN8c, IN9a), by name."""
    return account.servers.get("imap") or host_of(account.servers.get("calendars", ""))


def _does(reader: Any, account: LinkedAccount, use: str) -> str:
    if not account.used_for(use):
        return "Not used"
    if use == "mail":
        return "Watches the inbox"
    if use == "contacts":
        return "Looked in when you ask"
    if use == "tasks":
        return "Takes in what you add"
    if use == "groceries":
        return "In step with your Groceries list"
    return f"Reads {len(reader.calendars(account.id))}" if reader is not None else "Not used"


def _since(moment: datetime | None, timezone: ZoneInfo) -> str:
    if moment is None:
        return ""
    then, today = moment.astimezone(timezone), clock.now().astimezone(timezone).date()
    if then.date() == today:
        return f"since {time_words(then.time())}"
    if today - then.date() < timedelta(days=7):
        return f"since {then:%A}"
    return f"since {then:%-d %B}"


def _for(silent: datetime | None) -> str:
    if silent is None:
        return ""
    hours = int((clock.now() - silent) / timedelta(hours=1))
    number, unit = (hours, "hour") if hours < 48 else (hours // 24, "day")
    return f"for {number} {unit}{'' if number == 1 else 's'}"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    services = kit.app.services

    def connections() -> Connections:
        return services.get(keys.connections)

    def own(member: Member, account_id: int) -> LinkedAccount | None:
        return next(
            (a for a in services.store.linked_accounts(member.id) if a.id == account_id), None
        )

    def _asks_senders(account: LinkedAccount) -> bool:
        """Google's own card has them already."""
        service = connections().service(account.provider)
        able = connections().can_use(account)
        return service is not None and not service.own_section and "mail" in able

    @router.get("/accounts/add")
    def pick(request: Request) -> Response:
        session = kit.current(request)
        return kit.with_flash(
            request, "accounts/add.html", session, services=connections().services()
        )

    @router.get("/accounts/add/{name}")
    def sign_in(request: Request, name: str) -> Response:
        session = kit.current(request)
        service = connections().service(name)
        if service is None or not (service.start or connections().takes_password(name)):
            return kit.redirect("/accounts/add", "That service isn't on in this Themi.")
        return kit.with_flash(
            request, "accounts/sign_in.html", session, service=service, address="",
            action=f"/accounts/add/{name}", typed={},
        )  # fmt: skip

    async def tried(
        request: Request,
        service: Service,
        address: str,
        action: str,
        fixed: bool,
        call: Any,
        typed: dict[str, str] | None = None,
        before: Collection[str] = (),
    ) -> Response:
        """`call` signs in; what goes wrong is said on the same page, the address still in."""
        try:
            account: LinkedAccount = await call
        except WrongPassword:
            said = service.refused
        except NoAnswer:
            said = f"{service.spoken} didn't answer, so nothing was saved. Try again in a minute."
        except InvalidValue as exc:
            said = str(exc)
        else:
            if fixed:
                left = [USES[u][0].lower() for u in before if u in USES and u not in account.uses]
                less = (
                    f" It doesn't open {' or '.join(left)}, so Themi leaves that." if left else ""
                )
                return kit.redirect("/accounts", f"{account.address} is working again.{less}")
            return kit.redirect(f"/accounts/{account.id}/uses?new=1")
        session = kit.current(request)
        return kit.page(
            request, "accounts/sign_in.html", 400, member=session.member,
            csrf=session.csrf_token, service=service, address=address, action=action,
            fixed=fixed, wrong=said, typed=typed or {},
        )  # fmt: skip

    @router.post("/accounts/add/{name}")
    async def signed_in(request: Request, name: str) -> Response:
        session, form = await kit.checked(request)
        service = connections().service(name)
        if service is None or not connections().takes_password(name):
            return kit.redirect("/accounts/add", "That service isn't on in this Themi.")
        address = str(form.get("address", ""))
        password = Secret(str(form.get("password", "")))
        typed = {ask.name: str(form.get(ask.name, "")).strip() for ask in service.asks}
        return await tried(
            request, service, address, f"/accounts/add/{name}", False,
            connections().add(session.member, name, address, password, typed), typed,
        )  # fmt: skip

    @router.get("/accounts/{account_id:int}/password")
    def password_page(request: Request, account_id: int) -> Response:
        session = kit.current(request)
        account = own(session.member, account_id)
        service = connections().service(account.provider) if account else None
        if account is None or service is None or account.kind != "password":
            return kit.redirect("/accounts", NOT_YOURS)
        return kit.with_flash(
            request, "accounts/sign_in.html", session, service=service, fixed=True,
            address=account.address, action=f"/accounts/{account.id}/password",
        )  # fmt: skip

    @router.post("/accounts/{account_id:int}/password")
    async def new_password(request: Request, account_id: int) -> Response:
        session, form = await kit.checked(request)
        account = own(session.member, account_id)
        service = connections().service(account.provider) if account else None
        if account is None or service is None or account.kind != "password":
            return kit.redirect("/accounts", NOT_YOURS)
        password = Secret(str(form.get("password", "")))
        return await tried(
            request, service, account.address, f"/accounts/{account.id}/password", True,
            connections().new_password(session.member, account, password),
            before=account.uses,
        )  # fmt: skip

    async def calendars_of(account: LinkedAccount, fresh: bool) -> list[tuple[str, str, bool]]:
        """IN9a: (id, name, whether Themi reads it). At first, the ones that are their own.
        Google's own page has its own list."""
        service = connections().service(account.provider)
        reader, hub = services.maybe(keys.calendars), services.maybe(keys.calendar_hub)
        if (
            service is None or service.own_section or "calendar" not in account.uses
            or reader is None or hub is None or account.provider not in hub.services
        ):  # fmt: skip
            return []
        try:
            listed = await hub.open(account).calendars()
        except CalendarError:
            return []
        chosen = {c for c, _ in reader.calendars(account.id)}
        return [
            (c.id, c.name,
             c.access == "owner" or c.main if fresh or not account.used_for("calendar")
             else c.id in chosen or (c.main and chosen == {MAIN}))
            for c in listed
        ]  # fmt: skip

    @router.get("/accounts/{account_id:int}/uses")
    async def uses_page(request: Request, account_id: int, new: str = "") -> Response:
        session = kit.current(request)
        account = own(session.member, account_id)
        if account is None or not account.enabled:
            return kit.redirect("/accounts", NOT_YOURS if account is None else None)
        able = connections().can_use(account)
        service = connections().service(account.provider)
        # Everything's off until they've said; the boxes start as most people want them
        fresh = bool(new) and not any(account.uses.values())
        return kit.with_flash(
            request, "accounts/uses.html", session, account=account, fresh=fresh,
            uses=[
                (u, USES[u][0], (service.words if service else {}).get(u, USES[u][1]),
                 u in account.uses and (
                     u not in ASKED_FOR or (u == "tasks" and set(able) <= {"tasks", "groceries"})
                 ) if fresh
                 else account.uses.get(u, False))
                for u in able
            ],
            calendars=await calendars_of(account, fresh),
            senders="\n".join(account.urgent_senders) if _asks_senders(account) else None,
        )  # fmt: skip

    @router.post("/accounts/{account_id:int}/uses")
    async def save_uses(request: Request, account_id: int) -> Response:
        session, form = await kit.checked(request)
        account = own(session.member, account_id)
        if account is None or not account.enabled:
            return kit.redirect("/accounts", NOT_YOURS)
        before = account.used_for("calendar")
        if "urgent_senders" in form and _asks_senders(account):
            try:
                services.store.update_linked_account(
                    session.member, account.id,
                    urgent_senders=str(form["urgent_senders"]).replace(",", "\n").splitlines(),
                )  # fmt: skip
            except AccountsError as exc:
                return kit.redirect(f"/accounts/{account.id}/uses", str(exc))
        chosen = [str(c) for c in (await request.form()).getlist("read")]
        wanted = {u for u in USES if u in form}
        if "calendars_listed" in form and not chosen:
            wanted.discard("calendar")  # none of them is none
        try:
            account = await connections().use_for(session.member, account, wanted)
        except WrongPassword:
            return kit.redirect(
                f"/accounts/{account.id}/password",
                "The app password here doesn't open that. Make one that does, and enter it here.",
            )
        except (NoAnswer, InvalidValue):
            return kit.redirect(
                f"/accounts/{account.id}/uses", "It didn't answer, so nothing changed."
            )
        reader = services.maybe(keys.calendars)
        if reader is not None and chosen:
            reader.choose(account.id, [(c, str(form.get(f"name_{c}", c))) for c in chosen])
        if reader is not None and (chosen or account.used_for("calendar") != before):
            await reader.refresh(session.member)
        if not any(account.used_for(u) for u in USES):
            said = f"Themi stays signed in to {account.address} but reads nothing."
        else:
            said = f"Saved what Themi may use {account.address} for."
        return kit.redirect("/accounts", said)

    @router.post("/accounts/{account_id:int}/remove")
    async def remove(request: Request, account_id: int) -> Response:
        """An account at a service without a section of its own, which has its own way out."""
        session, _ = await kit.checked(request)
        account = own(session.member, account_id)
        service = connections().service(account.provider) if account else None
        if (
            account is None
            or account.kind == "link"
            or (account.kind != "password" and service is not None and service.own_section)
        ):
            return kit.redirect("/accounts", NOT_YOURS)
        try:
            then = connections().remove(session.member, account)
        except AccountsError:
            return kit.redirect("/accounts", NOT_YOURS)
        reader = services.maybe(keys.calendars)
        if reader is not None:
            await reader.refresh(session.member)
        return kit.redirect(
            "/accounts",
            f"Removed {account.address}. {then}".strip(),
        )

    return router
