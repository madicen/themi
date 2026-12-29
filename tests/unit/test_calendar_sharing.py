"""HH4: who may see what's on someone's calendars: just them, their partners, or the people
they picked. The wall, which anyone at home sees, is a switch of its own."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures.households import House
from tests.scenarios.harness import START
from themi.accounts import Member
from themi.core.calendar_view import CalendarPreferences, sees_details
from themi.localtime import to_utc_iso
from themi.storage import migrations
from themi.storage.db import Database
from themi.storage.secrets import Secret
from themi_google.connectors.gcal.busy import CalendarBusy

SCHEMA = Path(migrations.__file__).parent / "schema"


def sharing(house: House, name: str, details: str) -> Member:
    member = house.member(name)
    house.store.save_preferences(member, member.id, CalendarPreferences, calendar_details=details)
    return member


def seen_by(house: House, owner: str) -> list[str]:
    whose = house.member(owner)
    return [m.name for m in house.store.list_members() if sees_details(house.store, m, whose)]


@pytest.mark.parametrize(
    ("details", "seen"), [("me", ["Dana"]), ("partner", ["Dana", "Eli"]), ("people", ["Dana"])]
)
def test_a_lodger_sees_nothing_of_the_couples(
    lodgers: House, details: str, seen: list[str]
) -> None:
    sharing(lodgers, "Dana", details)
    assert seen_by(lodgers, "Dana") == seen


def test_every_partner_of_three(triad: House) -> None:
    sharing(triad, "Ada", "partner")
    assert seen_by(triad, "Ada") == ["Ada", "Bea", "Cal"]
    triad.store.ties.end(triad.member("Bea"), triad.member("Ada").id)
    assert seen_by(triad, "Ada") == ["Ada", "Cal"]


async def test_people_they_pick_on_their_page(lodgers: House) -> None:
    dana, finn = sharing(lodgers, "Dana", "people"), lodgers.member("Finn")
    await lodgers.post("Dana", "/people/calendars", **{f"person_{finn.id}": "on"})
    assert seen_by(lodgers, "Dana") == ["Dana", "Finn"]
    assert lodgers.store.ties.viewers(finn) == []
    await lodgers.post("Dana", "/people/calendars")
    assert seen_by(lodgers, "Dana") == ["Dana"]
    assert dana.name == "Dana"


def test_what_reaches_the_model_in_each_ones_chat(lodgers: House) -> None:
    dana = sharing(lodgers, "Dana", "partner")
    account = lodgers.store.add_linked_account(
        dana, dana.id, "google", "dana@example.com", Secret("x")
    )
    lodgers.store.db.execute(
        "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, title, "
        "location, starts_at, ends_at, all_day, video, busy, source, fetched_at) "
        "VALUES (?, ?, 'primary', 'e1', 'Clinic', '', ?, ?, 0, 0, 1, NULL, ?)",
        (dana.id, account.id, *[to_utc_iso(START)] * 3),
    )
    reader = CalendarBusy(lodgers.store, None)  # type: ignore[arg-type]
    told = {n: "Clinic" in reader.context(lodgers.member(n)) for n in ("Dana", "Eli", "Finn")}
    assert told == {"Dana": True, "Eli": True, "Finn": False}


@pytest.mark.parametrize(
    ("adults", "details", "wall", "told"), [(2, "partner", "true", 0), (3, "me", None, 1)]
)
def test_the_move(adults: int, details: str, wall: str | None, told: int) -> None:
    every = migrations.discover(SCHEMA)
    db = Database(":memory:")
    migrations.apply(db, [m for m in every if m.version < 228])
    for n in range(adults):
        db.execute(
            "INSERT INTO members (name, role, created_at, updated_at) VALUES (?, 'member', '', '')",
            (f"Adult {n}",),
        )
    db.execute(
        "INSERT INTO member_preferences (member_id, module, key, value, updated_at) "
        "VALUES (1, 'calendar', 'calendar_details', '\"partner\"', '')"
    )
    migrations.apply(db, every)
    kept = {r["key"]: r["value"] for r in db.query("SELECT key, value FROM member_preferences")}
    assert kept["calendar_details"] == f'"{details}"' and kept.get("wall_details") == wall
    notices = db.query("SELECT 1 FROM change_notices WHERE notice = 'calendar_details'")
    assert len(notices) == told
