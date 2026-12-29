"""The family's litter box, watched (CG1a).

`devices.litter_box`, every 10 minutes: one call lists the litter boxes with all they
report, and one reads the app's notifications. About 290 calls a day, however many boxes.

Each box's raw report is kept (`catgenie_devices`), and each notification once
(`catgenie_notifications`), so they can be looked at and captured (`themi catgenie
capture`). What a box needs (`litter_states`) is kept too, and only a change becomes a
`LitterBoxEvent` for the listeners (its chores, `themi_home.litter_box`); the first read is
only the starting point, as with the washer (30) and the feeders (32). A notification that
names an error is a problem from then until the box is seen to clean again after it.

Every read is also handed to the reading listeners (the granules' count of cycles).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from themi import clock
from themi.accounts import AccountStore, Device, Member
from themi.localtime import to_utc_iso
from themi_home.connectors.catgenie.client import CatGenieAccount, CatGenieError, SignInLost
from themi_home.connectors.catgenie.events import (
    CODES,
    Alert,
    LitterBoxReading,
    error_words,
    read_alert,
    read_device,
    settings_words,
    state_word,
)
from themi_home.machine_readings import ALERT, LITTER_KINDS, LitterReading
from themi_home.machines import Machines

log = logging.getLogger(__name__)

PROVIDER = "catgenie"
APPLIANCE = "litter_box"
# What a capture leaves out: who and where it is.
PRIVATE = frozenset(
    {
        "manufacturerId",
        "macAddress",
        "name",
        "deviceName",
        "deviceId",
        "parentDeviceId",
        "userId",
        "accountId",
        "tenantId",
        "id",
        "email",
        "phone",
        "ssid",
        "ip",
    }
)


class CatGenieWatcher:
    provider = PROVIDER
    name = "CatGenie"

    def __init__(self, store: AccountStore, account: CatGenieAccount, machines: Machines) -> None:
        self.store = store
        self.db = store.db
        self.account = account
        self.machines = machines
        machines.add(self)
        # Told once when the sign-in stops working (the chores tell the admins).
        self.broken_listeners: list[Callable[[str], Awaitable[None]]] = []
        self._logged: set[str] = set()

    # ----- linking (the Accounts page) -------------------------------------------------

    async def send_code(self, phone: str) -> str:
        return await self.account.send_code(phone)

    async def link(self, by: Member, phone: str, code: str) -> list[Device]:
        """Sign in and add the litter boxes it can see (new ones only)."""
        found = await self.account.link(by, phone, code)
        known = self.machines.linked(PROVIDER)
        added = []
        for raw in found:
            external = str(raw["manufacturerId"])
            if external not in known:
                name = str(raw.get("name") or "CatGenie")
                added.append(self.machines.link(by, PROVIDER, external, name, APPLIANCE))
                known.add(external)
        return [d for d in added if d is not None]

    async def unlink(self) -> None:
        await self.account.unlink()

    def devices(self) -> list[Device]:
        return [d for d in self.store.list_devices() if d.provider == PROVIDER]

    def states(self) -> dict[int, str]:
        ids = {d.id for d in self.devices()}
        rows = self.db.query("SELECT device_id, state FROM device_states")
        return {r["device_id"]: r["state"] for r in rows if r["device_id"] in ids}

    def raw(self, device: Device) -> dict[str, Any] | None:
        """What PetNovations last said about it, as it said it."""
        row = self.db.one("SELECT * FROM catgenie_devices WHERE device_id = ?", (device.id,))
        return json.loads(row["raw"]) if row else None

    def asked(self, device: Device, *, cleaning: bool) -> None:
        """The kept report says what was just asked of it until the next read."""
        raw = self.raw(device)
        if raw is None:
            return
        status = raw.setdefault("operationStatus", {})
        status.update({"state": 1, "progress": 0} if cleaning else {"state": 0, "progress": 255})
        self.db.execute(
            "UPDATE catgenie_devices SET raw = ? WHERE device_id = ?",
            (json.dumps(raw), device.id),
        )

    def reading(self, device: Device) -> LitterBoxReading | None:
        raw = self.raw(device)
        return read_device(raw, self.named()) if raw is not None else None

    def named(self) -> dict[str, str]:
        """F60b: the codes the family told Themi the words for (`litter_codes`)."""
        return {
            r["code"]: r["words"] for r in self.db.query("SELECT code, words FROM litter_codes")
        }

    # ----- the job --------------------------------------------------------------------

    async def poll(self) -> int:
        """Scheduler job: read every litter box, and the notifications. Returns how many
        events."""
        if not self.account.linked() or self.account.problem():
            return 0
        try:
            raws = await self.account.devices()
        except SignInLost as exc:
            await self._broken(str(exc))
            return 0
        except CatGenieError as exc:
            log.warning("Couldn't read the litter box: %s", exc)
            return 0
        try:
            await self._alerts(await self.account.notifications())
        except SignInLost as exc:
            await self._broken(str(exc))
            return 0
        except CatGenieError as exc:  # the boxes are still read
            log.warning("Couldn't read the litter box's notifications: %s", exc)
        events = 0
        found = {str(r["manufacturerId"]): r for r in raws}
        for device in self.devices():
            raw = found.get(device.external_id)
            if raw is None:  # gone from the account: not something a person can fix here
                self._keep_word(device, "not on the CatGenie account any more")
                continue
            events += (await self._saw(device, raw))[1]
        return events

    def reports(self, device: Device) -> frozenset[str]:
        return LITTER_KINDS

    async def read(self, device: Device) -> LitterReading:
        """Asked how it's doing: read now (and kept, as a poll would; its events go out too).
        CatGenieError when it can't be read."""
        try:
            raws = await self.account.devices()
        except SignInLost as exc:
            await self._broken(str(exc))
            raise
        raw = next((r for r in raws if str(r["manufacturerId"]) == device.external_id), None)
        if raw is None:
            raise CatGenieError("The litter box isn't on the CatGenie account any more.")
        return (await self._saw(device, raw))[0]

    async def capture(self) -> dict[str, Any]:
        """Each box's report read now and the notifications, for fixtures: nothing that says
        who or where."""
        raws = await self.account.devices()
        notifications = await self.account.notifications()
        return {
            "captured_at": to_utc_iso(clock.now()),
            "devices": [
                {"report": _scrub(raw), "reading": _reading_words(read_device(raw))} for raw in raws
            ],
            "notifications": [_scrub_notification(n) for n in notifications],
        }

    # ----- what changed -----------------------------------------------------------------

    async def _saw(self, device: Device, raw: dict[str, Any]) -> tuple[LitterReading, int]:
        now = clock.now()
        self.db.execute(
            "INSERT INTO catgenie_devices (device_id, raw, read_at) VALUES (?, ?, ?) "
            "ON CONFLICT(device_id) DO UPDATE SET raw = excluded.raw, read_at = excluded.read_at",
            (device.id, json.dumps(raw), to_utc_iso(now)),
        )
        reading = read_device(raw, self.named())
        for code in reading.unknown:
            if code not in self._logged:
                self._logged.add(code)
                log.warning("The litter box reported %r, which Themi has no words for", code)
        problems = dict(reading.problems)
        row = self.db.one("SELECT * FROM litter_states WHERE device_id = ?", (device.id,))
        if row is not None and row["alert"]:
            since = datetime.fromisoformat(row["alert_at"])
            cleaned = reading.last_clean is not None and reading.last_clean > since
            if cleaned and not reading.cleaning:  # it cleaned again after: sorted
                self.machines.kept.note("litter_states", device.id, alert=None, alert_at=None)
            else:
                problems[ALERT] = str(row["alert"])
        said = LitterReading(
            state_word(reading), problems, LITTER_KINDS, reading.cleaning, reading.last_clean,
            reading.sani_left, reading.cycles, settings_words(raw),
        )  # fmt: skip
        return said, await self.machines.needs(device, said)

    async def _alerts(self, notifications: list[dict[str, Any]]) -> None:
        """New notifications kept; one naming an error makes the box's alert live. The first
        read is the starting point."""
        first = not self.db.scalar("SELECT alerts_read FROM catgenie_account WHERE id = 1")
        devices = self.devices()
        now = to_utc_iso(clock.now())
        for raw in notifications:
            alert = read_alert(raw)
            if self.db.one("SELECT 1 FROM catgenie_notifications WHERE id = ?", (alert.alert_id,)):
                continue
            device = _device_for(alert, devices)
            self.db.execute(
                "INSERT INTO catgenie_notifications (id, device_id, data, created_at, first, "
                "seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    alert.alert_id,
                    device.id if device else None,
                    str(raw.get("data") or ""),
                    to_utc_iso(alert.at) if alert.at else None,
                    1 if first else 0,
                    now,
                ),
            )
            if first or device is None or not alert.error:
                continue
            named = self.named()
            if alert.error not in self._logged and alert.error not in {**CODES, **named}:
                self._logged.add(alert.error)
                log.warning("The litter box alerted %r, which Themi has no words for", alert.error)
            self.machines.kept.note(
                "litter_states",
                device.id,
                alert=error_words(alert.error, named),
                alert_at=to_utc_iso(alert.at or clock.now()),
            )
        if first:
            self.db.execute("UPDATE catgenie_account SET alerts_read = 1 WHERE id = 1")

    async def _broken(self, why: str) -> None:
        log.warning("The CatGenie sign-in stopped working: %s", why)
        await self.account.close()
        if self.account.broken(why):
            for listener in self.broken_listeners:
                try:
                    await listener(why)
                except Exception:
                    log.exception("Telling about the CatGenie sign-in failed")

    def _keep_word(self, device: Device, word: str) -> None:
        self.machines.kept.said(device.id, word, clock.now())


async def write_captures(watcher: CatGenieWatcher, folder: Path) -> Path:
    """`themi catgenie capture`: the boxes' reports and the notifications, in one file."""
    folder.mkdir(parents=True, exist_ok=True)
    captured = await watcher.capture()
    stamp = clock.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"catgenie-{stamp}.json"
    path.write_text(json.dumps(captured, indent=1, sort_keys=True) + "\n")
    return path


def _device_for(alert: Alert, devices: list[Device]) -> Device | None:
    """The box an alert is about; with only one box, an alert naming none is about it."""
    for device in devices:
        if device.external_id == alert.manufacturer_id:
            return device
    return devices[0] if len(devices) == 1 and not alert.manufacturer_id else None


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if k not in PRIVATE}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _scrub_notification(raw: dict[str, Any]) -> dict[str, Any]:
    kept = _scrub(raw)
    try:
        data = json.loads(raw.get("data") or "{}")
    except (TypeError, ValueError):
        data = None
    kept["data"] = _scrub(data) if isinstance(data, dict) else None
    return kept


def _reading_words(reading: LitterBoxReading) -> dict[str, Any]:
    return {
        "problems": reading.problems,
        "said": state_word(reading),
        "cycles": reading.cycles,
        "unknown": list(reading.unknown),
    }
