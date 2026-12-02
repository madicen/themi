"""Parking and the walk in at each place (PW2, the Themi Parking and Walk-in Plan).

One entry per place on the map, shared by the family: minutes someone said (they win), or
the map's guess (PW3). A place with neither uses the person's own "parking and walk-in
when unknown". Keyed by the place's position rounded to 4 decimals (about 10 m), so
"Children's Hospital" and its street address are one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from themi import clock
from themi.connectors.travel import Place
from themi.localtime import to_utc_iso
from themi.storage import Database

MOST = 60  # minutes: the table's own limit


def spot(place: Place) -> str:
    return f"{place.lat:.4f},{place.lon:.4f}"


@dataclass(frozen=True)
class PlaceWalkIn:
    spot: str
    name: str
    minutes: int | None  # None: nothing known
    source: str  # 'said', 'estimate' or ''
    note: str
    estimated_at: datetime | None


class WalkIns:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, place: Place) -> PlaceWalkIn | None:
        row = self.db.one("SELECT * FROM place_walkins WHERE spot = ?", (spot(place),))
        return _from_row(row) if row else None

    def known(self, place: Place) -> PlaceWalkIn | None:
        """The place's minutes, said or guessed, or None when there are none."""
        found = self.get(place)
        return found if found is not None and found.minutes is not None else None

    def said(self, place: Place, name: str, minutes: int | None, note: str = "") -> None:
        """Someone told Themi (None: take what they said away; the map guesses again)."""
        now = to_utc_iso(clock.now())
        if minutes is None:
            self.db.execute(
                "UPDATE place_walkins SET minutes = NULL, source = '', estimated_at = NULL, "
                "updated_at = ? WHERE spot = ? AND source = 'said'",  # the map guesses again
                (now, spot(place)),
            )
            return
        minutes = max(0, min(int(minutes), MOST))
        self.db.execute(
            "INSERT INTO place_walkins (spot, name, minutes, source, note, updated_at) "
            "VALUES (?, ?, ?, 'said', ?, ?) ON CONFLICT (spot) DO UPDATE SET "
            "name = excluded.name, minutes = excluded.minutes, source = 'said', "
            "note = CASE WHEN excluded.note != '' THEN excluded.note ELSE place_walkins.note END, "
            "updated_at = excluded.updated_at",
            (spot(place), " ".join(name.split())[:200], minutes, " ".join(note.split())[:300], now),
        )

    def guessed(self, place: Place, name: str, minutes: int | None, note: str = "") -> None:
        """PW3: the map's guess (None: nothing found). Never over what someone said."""
        now = to_utc_iso(clock.now())
        self.db.execute(
            "INSERT INTO place_walkins (spot, name, minutes, source, note, estimated_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (spot) DO UPDATE SET "
            "minutes = excluded.minutes, source = excluded.source, note = excluded.note, "
            "estimated_at = excluded.estimated_at, updated_at = excluded.updated_at "
            "WHERE place_walkins.source != 'said'",
            (
                spot(place), " ".join(name.split())[:200],
                None if minutes is None else max(0, min(int(minutes), MOST)),
                "" if minutes is None else "estimate", note[:300], now, now,
            ),
        )  # fmt: skip


def _from_row(row: dict[str, Any]) -> PlaceWalkIn:
    return PlaceWalkIn(
        spot=row["spot"],
        name=row["name"],
        minutes=row["minutes"],
        source=row["source"],
        note=row["note"],
        estimated_at=datetime.fromisoformat(row["estimated_at"]) if row["estimated_at"] else None,
    )
