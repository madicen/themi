"""IN16c: "Where machines are read from", the row on Accounts for a machine two services have.

A newly linked machine that may be one the household has is asked about, never guessed from its
name. A machine with more than one way to be read shows what each can report, and an admin
chooses. The others stay linked and unread, so going back is one tap.

There's one row, whichever connectors are on, and only when there's something to ask or choose.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi.accounts import AccountsError, Device, DeviceSource, Member
from themi.web.accounts_page import back
from themi.web.kit import Kit
from themi_home import machine_readings as r
from themi_home.machines import MINUTES_LEFT, STATE, Machines, machines_of

TEMPLATE = "accounts/machines.html"
ASKS = "One may be a machine you already have: say so below."

KINDS = {
    "washer": "washer",
    "dryer": "dryer",
    "dishwasher": "dishwasher",
    "vacuum": "robot vacuum",
    "feeder": "feeder",
    "litter_box": "litter box",
    "fridge": "fridge",
}
# What a service can say of a machine, in the order it's listed
REPORTS = {
    STATE: "whether it's running",
    MINUTES_LEFT: "how long is left",
    r.STUCK: "when it's stuck",
    r.NOT_DOCKED: "when it isn't back on its dock",
    r.JAMMED: "when something's caught in it",
    r.WATER_EMPTY: "when it needs clean water",
    r.WATER_FULL: "when its dirty water needs emptying",
    r.BIN: "when its dustbin or filter is out",
    r.FOOD: "when its food is low or out",
    r.SOLUTION: "when its sani-solution is low or out",
    r.PART: "when a part is nearly worn out",
    r.ALERT: "alerts sent to its app",
    r.ERROR: "errors",
    r.FAULT: "other faults",
}


def values(services: Any) -> Callable[[Member], dict[str, Any] | None]:
    def shown(_member: Member) -> dict[str, Any] | None:
        first = next(s for s in services.accounts_sections if s.template == TEMPLATE)
        if first.values is not shown:
            return None  # each connector adds the row; the first one's is shown
        machines = machines_of(services)
        waiting = [
            _asked(machines, s) for s in machines.waiting() if s.provider in machines.sources
        ]
        several = [
            _choice(machines, d, ways)
            for d in services.store.list_devices()
            if len(ways := machines.ways(d)) > 1
        ]
        if not waiting and not several:
            return None
        return {"machines": {"waiting": waiting, "several": several}}

    return shown


def service(machines: Machines, provider: str) -> str:
    source = machines.sources.get(provider)
    return source.name if source is not None else provider.replace("_", " ").title()


def _asked(machines: Machines, way: DeviceSource) -> dict[str, Any]:
    could_be = machines.could_be(way.provider, way.appliance or "")
    return {
        "id": way.id,
        "name": way.name,
        "kind": KINDS.get(way.appliance or "", "machine"),
        "service": service(machines, way.provider),
        "could_be": [(d.id, d.name, service(machines, d.provider)) for d in could_be],
    }


def _choice(machines: Machines, device: Device, ways: list[DeviceSource]) -> dict[str, Any]:
    says = {w.id: machines.could_report(device, w) for w in ways}
    any_says = frozenset().union(*(s for s in says.values() if s is not None))
    return {
        "name": device.name,
        "ways": [
            {
                "id": w.id,
                "service": service(machines, w.provider),
                "read": (w.provider, w.external_id) == (device.provider, device.external_id),
                "off": says[w.id] is None,
                "can": _words(says[w.id] or frozenset()),
                "cant": _words(any_says - (says[w.id] or frozenset())),
            }
            for w in ways
        ],
    }


def _words(reports: frozenset[str]) -> str:
    return ", ".join(words for report, words in REPORTS.items() if report in reports)


def unread(services: Any, provider: str) -> str:
    """The names of what a service has that isn't read from it, for its own row."""
    return ", ".join(s.name for s in machines_of(services).unread(provider))


def after_link(kit: Kit, watcher: Any, to: str, added: list[Device]) -> Response:
    """What was found, and the question about any that may be one they have."""
    said = f"Linked {watcher.name}."
    if added:
        said += f" Found {', '.join(d.name for d in added)}."
    if any(s.provider == watcher.provider for s in watcher.machines.waiting()):
        return kit.redirect(back("machines"), f"{said} {ASKS}")
    return kit.redirect(to, said)


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app
    store = app.store
    to = back("machines")

    @router.post("/family/machines/{source_id:int}/same")
    async def same(request: Request, source_id: int) -> Response:
        session, form = await kit.checked(request, admin=True)
        try:
            device = store.source_is(session.member, source_id, int(str(form.get("device", ""))))
        except (AccountsError, ValueError) as exc:
            return kit.redirect(to, f"Not saved: {exc}.")
        now = service(machines_of(app.services), device.provider)
        return kit.redirect(to, f"{device.name} is still read from {now}. Change that here.")

    @router.post("/family/machines/{source_id:int}/new")
    async def another(request: Request, source_id: int) -> Response:
        session, _form = await kit.checked(request, admin=True)
        try:
            device = store.source_is_new(session.member, source_id)
        except AccountsError as exc:
            return kit.redirect(to, f"Not saved: {exc}.")
        return kit.redirect(to, f"Added {device.name}.")

    @router.post("/family/machines/{source_id:int}/use")
    async def use(request: Request, source_id: int) -> Response:
        session, _form = await kit.checked(request, admin=True)
        machines = machines_of(app.services)
        way = next((s for s in store.device_sources() if s.id == source_id), None)
        if way is not None and way.provider not in machines.sources:
            return kit.redirect(to, "Turn that service on, on the Modules page, first.")
        try:
            device = store.use_device_source(session.member, source_id)
        except AccountsError as exc:
            return kit.redirect(to, f"Not saved: {exc}.")
        now = service(machines, device.provider)
        return kit.redirect(to, f"{device.name} is read from {now} from now on.")

    @router.post("/family/machines/{source_id:int}/apart")
    async def apart(request: Request, source_id: int) -> Response:
        session, _form = await kit.checked(request, admin=True)
        try:
            store.source_apart(session.member, source_id)
        except AccountsError as exc:
            return kit.redirect(to, f"Not saved: {exc}.")
        return kit.redirect(to, "OK, that's a different machine. Add it below.")

    return router
