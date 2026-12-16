"""AR8c: what each device said last, and the washer, dryer and dishwasher's runs.

Every maker's watcher says what it read here, so `device_states` and `appliance_cycles` are
written in one place, whoever made the appliance.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from themi.localtime import to_utc_iso
from themi.storage.db import Database


class DeviceLog:
    def __init__(self, db: Database) -> None:
        self.db = db

    def said(self, device_id: int, state: str, at: datetime) -> None:
        """Its state as just read, in place of the one before."""
        self.db.execute(
            "INSERT INTO device_states (device_id, state, seen_at) VALUES (?, ?, ?) "
            "ON CONFLICT(device_id) DO UPDATE SET state = excluded.state, "
            "seen_at = excluded.seen_at",
            (device_id, state, to_utc_iso(at)),
        )

    # ----- a run, from start to end (a cycle) -------------------------------------------

    def running(self, device_id: int) -> bool:
        return bool(
            self.db.scalar(
                "SELECT COUNT(*) FROM appliance_cycles WHERE device_id = ? AND ended_at IS NULL",
                (device_id,),
            )
        )

    def started(self, device_id: int, at: datetime) -> None:
        self.db.execute(
            "INSERT INTO appliance_cycles (device_id, started_at) VALUES (?, ?)",
            (device_id, to_utc_iso(at)),
        )

    def ended(self, device_id: int, at: datetime) -> None:
        """Its run is over. Nothing when none was going."""
        self.db.execute(
            "UPDATE appliance_cycles SET ended_at = ? WHERE device_id = ? AND ended_at IS NULL",
            (to_utc_iso(at), device_id),
        )

    def ends_in(self, device_id: int, now: datetime, minutes: int) -> None:
        """F40b: the running cycle should end `minutes` from now (the latest read wins)."""
        self.db.execute(
            "UPDATE appliance_cycles SET ends_at = ? WHERE device_id = ? AND ended_at IS NULL",
            (to_utc_iso(now + timedelta(minutes=minutes)), device_id),
        )

    def end_unknown(self, device_id: int) -> bool:
        """It's running, and nobody has said until when."""
        return bool(
            self.db.scalar(
                "SELECT COUNT(*) FROM appliance_cycles "
                "WHERE device_id = ? AND ended_at IS NULL AND ends_at IS NULL",
                (device_id,),
            )
        )
