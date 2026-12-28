"""HH16 on: Ivo, linked between Gale's home and Hana's, and what each home has of him."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.households import Between, House, apart, link, links_of
from themi import clock
from themi.accounts import Member
from themi_home import keys
from themi_home.baby import ChildLog
from themi_home.baby_doses import ChildMedicines, Medicine
from themi_home.two_homes import Link
from themi_home.two_homes_record import Record, Shared

__all__ = ["apart"]

Apart = tuple[House, House, Between]
MED = "Amoxicillin"


@pytest.fixture
async def homes(apart: Apart) -> Apart:
    gale, hana, _ = apart
    for home in (gale, hana):
        children = home.app.services.get(keys.children)
        children.turn_on(me(home), home.child("Ivo").id, "baby")
    await link(gale, hana)
    await meet(gale, hana)
    return apart


def me(home: House) -> Member:
    return home.store.list_members()[0]


def meds(home: House) -> ChildMedicines:
    return home.app.services.get(keys.child_medicines)


def record(home: House) -> Record:
    return links_of(home).record


def linked(home: House) -> Link:
    found = links_of(home).of(home.child("Ivo").id)
    assert found is not None
    return found


def save(home: House, name: str = MED, dose: str = "5ml", every: float | None = 8) -> None:
    meds(home).save(me(home), home.child("Ivo").id, name, dose, every_hours=every)


def now_in(home: House, name: str = MED) -> Medicine | None:
    return meds(home).saved_for(home.child("Ivo").id, name)


def shown(home: House) -> Shared:
    (only,) = record(home).shared(linked(home))
    return only


def doses(home: House) -> list[ChildLog]:
    logs, now = home.app.services.get(keys.baby_logs), clock.now()
    found = logs.between(home.child("Ivo").id, now - timedelta(days=60), now + timedelta(days=1))
    return [e for e in found if e.kind == "dose"]


def give(home: House, name: str = MED) -> None:
    logs = home.app.services.get(keys.baby_logs)
    logs.log(home.child("Ivo").id, "dose", {"medicine": name, "dose": "5ml"}, by=me(home))


async def meet(*homes: House) -> None:
    """What's queued goes, as the job queue sends it."""
    for home in homes:
        assert await record(home).sync(linked(home))
        await home.app.outbox.flush()
