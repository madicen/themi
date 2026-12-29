"""IN17a: Home Assistant's row on Accounts, and the page where an admin says what a machine is
there. For admins only. The page lists what Home Assistant has as it's opened, and only what's
picked is kept."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import AccountsError, Member
from themi.web.accounts_page import back
from themi.web.kit import Kit
from themi_home import keys
from themi_home.connectors.homeassistant import HomeAssistantError, HomeAssistantWatcher
from themi_home.connectors.homeassistant.account import LEFT, PROVIDER, STATE, WHY, Machine
from themi_home.connectors.homeassistant.link import Entity
from themi_home.connectors.homeassistant.readings import KINDS, ROLES, likely, offered
from themi_home.machine_readings import FINISHED, IDLE, RUNNING
from themi_home.web.machine_pages import ASKS, unread

TOP = "home-assistant"
ROLE_WORDS = {STATE: "How it is", LEFT: "Time left", WHY: "What's wrong"}
ROLE_HELP = {
    STATE: "What says whether it's running.",
    LEFT: "What says how long is left, or when it ends. Leave it out if there isn't one.",
    WHY: "What says why it stopped. Leave it out if there isn't one.",
}
VACUUM_STATE_HELP = "The vacuum itself."
MEANINGS = (RUNNING, FINISHED, IDLE)
LONGEST_NAME = 60


def values(services: Any) -> Callable[[Member], dict[str, Any] | None]:
    def shown(_member: Member) -> dict[str, Any] | None:
        watcher = services.maybe(keys.home_assistant)
        if watcher is None:
            return None
        account = watcher.account
        states = {
            r["device_id"]: r["state"]
            for r in services.store.db.query("SELECT * FROM device_states")
        }
        read = {
            d.external_id: states.get(d.id)
            for d in services.store.list_devices()
            if d.provider == PROVIDER
        }
        return {
            "home_assistant": {
                "linked": account.linked(),
                "address": account.address() or "",
                "problem": account.problem(),
                "connected": watcher.connected(),
                "unread": unread(services, PROVIDER),
                "kinds": KINDS,
                "machines": [_machine(account, m, read) for m in account.machines()],
            }
        }

    return shown


def _machine(account: Any, machine: Machine, read: dict[str, str | None]) -> dict[str, Any]:
    return {
        "id": machine.id,
        "name": machine.name,
        "kind": KINDS[machine.appliance],
        "vacuum": machine.appliance == "vacuum",
        "state": read.get(str(machine.id)),
        "entities": [
            (ROLE_WORDS[r], machine.entities[r].entity_id, machine.entities[r].missing)
            for r in ROLES[machine.appliance]
            if r in machine.entities
        ],
        "gone": any(c.missing for c in machine.entities.values()),
        "words": [w.replace("_", " ") for w in account.unknown_words(machine.id)],
    }


def problems(services: Any) -> Callable[[Member], list[str]]:
    def broken(_member: Member) -> list[str]:
        watcher = services.maybe(keys.home_assistant)
        return ["Home Assistant"] if watcher is not None and watcher.account.problem() else []

    return broken


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app
    row = back(TOP)

    def watching() -> HomeAssistantWatcher:
        return app.services.get(keys.home_assistant)

    def machine(machine_id: int) -> Machine | None:
        return next((m for m in watching().account.machines() if m.id == machine_id), None)

    @router.post("/family/home-assistant/link")
    async def link(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        try:
            await watching().link(
                session.member, str(form.get("address", "")), str(form.get("token", ""))
            )
        except (HomeAssistantError, AccountsError) as exc:
            return kit.redirect(row, f"Home Assistant wasn't linked: {exc}")
        return kit.redirect(row, "Linked Home Assistant. Now choose which machines Themi reads.")

    @router.post("/family/home-assistant/unlink")
    async def unlink(request: Request) -> Response:
        await kit.checked(request, admin=True)
        await watching().unlink()
        return kit.redirect(
            row, "Unlinked Home Assistant. Deleting the token on your profile there finishes it."
        )

    async def choosing(request: Request, kind: str, chosen: Machine | None) -> Response:
        session = kit.admin(request)
        try:
            entities = await watching().offered()
        except HomeAssistantError as exc:
            return kit.redirect(row, f"Home Assistant can't be asked: {exc}")
        asks = [
            {
                "role": role,
                "words": ROLE_WORDS[role],
                "help": VACUUM_STATE_HELP if (kind, role) == ("vacuum", STATE) else ROLE_HELP[role],
                "needed": role == STATE,
                "chosen": chosen.entities[role].entity_id
                if chosen is not None and role in chosen.entities
                else "",
                **_split(entities, role, kind),
            }
            for role in ROLES[kind]
        ]
        return kit.page(
            request,
            "home_assistant_choose.html",
            member=session.member,
            csrf=session.csrf_token,
            kind=kind,
            kind_words=KINDS[kind].lower(),
            called=chosen.name if chosen is not None else KINDS[kind],
            asks=asks,
            nothing=not (asks[0]["likely"] or asks[0]["others"]),
            action=f"/family/home-assistant/machines/{chosen.id}"
            if chosen is not None
            else "/family/home-assistant/machines",
            new=chosen is None,
            back=row,
        )

    @router.get("/family/home-assistant/add/{kind}", response_class=HTMLResponse)
    async def add_page(request: Request, kind: str) -> Response:
        kit.admin(request)
        if kind not in KINDS:
            return kit.redirect(row, "Themi can't read that kind of machine from there.")
        return await choosing(request, kind, None)

    @router.get("/family/home-assistant/machines/{machine_id:int}", response_class=HTMLResponse)
    async def change_page(request: Request, machine_id: int) -> Response:
        kit.admin(request)
        chosen = machine(machine_id)
        if chosen is None:
            return kit.redirect(row, "That machine isn't there any more.")
        return await choosing(request, chosen.appliance, chosen)

    async def picked(form: dict[str, Any], kind: str) -> dict[str, str]:
        """What was picked, by role: only from what's offered. HomeAssistantError when the one
        that's needed wasn't."""
        entities = await watching().offered()
        found = {}
        for role in ROLES[kind]:
            entity_id = str(form.get(role, ""))
            if any(e.entity_id == entity_id for e in offered(entities, role, kind)):
                found[role] = entity_id
        if STATE not in found:
            raise HomeAssistantError(f"Choose what says how the {KINDS[kind].lower()} is.")
        return found

    @router.post("/family/home-assistant/machines")
    async def add(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        kind = str(form.get("kind", ""))
        if kind not in KINDS:
            return kit.redirect(row, "Themi can't read that kind of machine from there.")
        name = " ".join(str(form.get("name", "")).split())[:LONGEST_NAME] or KINDS[kind]
        try:
            device = await watching().add(session.member, name, kind, await picked(form, kind))
        except (HomeAssistantError, AccountsError) as exc:
            return kit.redirect(row, f"Not saved: {exc}")
        if device is None:
            return kit.redirect(back("machines"), f"Saved. {ASKS}")
        return kit.redirect(row, f"Themi reads {device.name} from Home Assistant now.")

    @router.post("/family/home-assistant/machines/{machine_id:int}")
    async def change(request: Request, machine_id: int) -> Response:
        _session, form = await kit.checked(request, admin=True)
        chosen = machine(machine_id)
        if chosen is None:
            return kit.redirect(row, "That machine isn't there any more.")
        try:
            await watching().choose(machine_id, await picked(form, chosen.appliance))
        except HomeAssistantError as exc:
            return kit.redirect(row, f"Not saved: {exc}")
        return kit.redirect(row, f"Saved what Themi reads for {chosen.name}.")

    @router.post("/family/home-assistant/machines/{machine_id:int}/remove")
    async def remove(request: Request, machine_id: int) -> Response:
        await kit.checked(request, admin=True)
        chosen = machine(machine_id)
        if chosen is not None:
            await watching().remove(machine_id)
        return kit.redirect(row, f"Themi no longer reads {chosen.name if chosen else 'it'} here.")

    @router.post("/family/home-assistant/machines/{machine_id:int}/word")
    async def word(request: Request, machine_id: int) -> Response:
        _session, form = await kit.checked(request, admin=True)
        said = str(form.get("word", "")).replace(" ", "_")
        means = str(form.get("means", ""))
        if means not in MEANINGS or not await watching().say(machine_id, said, means):
            return kit.redirect(row, "That word isn't waiting for an answer.")
        return kit.redirect(row, f"OK, \u201c{said.replace('_', ' ')}\u201d means {means}.")

    return router


def _split(entities: list[Entity], role: str, kind: str) -> dict[str, list[tuple[str, str]]]:
    fits = offered(entities, role, kind)
    shown = [(e, (e.entity_id, f"{e.name} (now: {e.state[:40]})")) for e in fits]
    return {
        "likely": [words for e, words in shown if likely(e, role, kind)],
        "others": [words for e, words in shown if not likely(e, role, kind)],
    }
