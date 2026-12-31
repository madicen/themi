"""AR8c: what each device said last, and the washer, dryer and dishwasher's runs.

Every maker's watcher says what it read here, so `device_states` and `appliance_cycles` are
written in one place, whoever made the appliance.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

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

    def word(self, device_id: int) -> str | None:
        """Its state as last read."""
        return self.db.scalar("SELECT state FROM device_states WHERE device_id = ?", (device_id,))

    # ----- what one needs a person for (IN16b) ------------------------------------------

    def problems(self, table: str, device_id: int) -> dict[str, str] | None:
        """The problems it showed when last read (kind -> words); None before the first."""
        row = self.db.one(f"SELECT problems FROM {table} WHERE device_id = ?", (device_id,))
        return dict(json.loads(row["problems"])) if row else None

    def keep(
        self, table: str, device_id: int, problems: dict[str, str], more: dict[str, Any],
        at: datetime,
    ) -> None:  # fmt: skip
        values = {"problems": json.dumps(problems), "seen_at": to_utc_iso(at), **more}
        new = {"device_id": device_id, **values}
        if table == "vacuum_states":
            new["parts"] = "{}"  # none read yet
        self.db.execute(
            f"INSERT INTO {table} ({', '.join(new)}) VALUES ({', '.join('?' for _ in new)}) "
            f"ON CONFLICT(device_id) DO UPDATE SET {', '.join(f'{c} = ?' for c in values)}",
            (*new.values(), *values.values()),
        )

    def forget_problem(self, table: str, device_id: int, kind: str) -> None:
        shown = self.problems(table, device_id)
        if shown and shown.pop(kind, None) is not None:
            self.note(table, device_id, problems=json.dumps(shown))

    def forget_part(self, device_id: int, words: str) -> None:
        kept = self.db.scalar("SELECT parts FROM vacuum_states WHERE device_id = ?", (device_id,))
        left = {k: v for k, v in json.loads(kept or "{}").items() if v != words}
        self.note("vacuum_states", device_id, parts=json.dumps(left))

    def note(self, table: str, device_id: int, **values: Any) -> None:
        """Something else its source keeps about it there."""
        self.db.execute(
            f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in values)} WHERE device_id = ?",
            (*values.values(), device_id),
        )

    def parts(self, device_id: int, low: dict[str, str]) -> dict[str, str] | None:
        """A vacuum's worn parts as just read, in place of the ones before, which it returns
        (none, the first time); None when the vacuum itself hasn't been read yet."""
        row = self.db.one("SELECT * FROM vacuum_states WHERE device_id = ?", (device_id,))
        if row is None:
            return None
        self.db.execute(
            "UPDATE vacuum_states SET parts = ?, parts_read = 1 WHERE device_id = ?",
            (json.dumps(low), device_id),
        )
        return dict(json.loads(row["parts"]))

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
