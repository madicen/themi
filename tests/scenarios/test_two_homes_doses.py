"""HH17 (Themi Two Homes Plan, "Doses"): a dose given in one of Ivo's homes counts in the
other's double-dose guard, whether or not the other home can be reached."""

from __future__ import annotations

import asyncio
from datetime import time, timedelta

import pytest

from tests.fixtures.households import House, apart, links_of
from tests.fixtures.two_homes import (
    Apart,
    doses,
    give,
    homes,
    linked,
    me,
    meds,
    meet,
    record,
    save,
)
from themi import clock

__all__ = ["apart", "homes"]

MED = "Tylenol"
CANT = "I can't check with the other home. The last I heard from them was "


async def said_dose(home: House, *, again: bool = False) -> list[str]:
    home.primary.queue_tool_call(
        "log_child",
        {
            "child": "", "kind": "dose", "when": "", "amount": "", "side": "", "diaper": "",
            "medicine": MED, "dose": "2.5ml", "weight": "", "length": "", "note": "",
            "again": again,
        },
    )  # fmt: skip
    home.primary.queue_text("")
    return await home.say(me(home).name, f"Gave him {MED}")


async def test_nothing_recent_there_goes_on_as_usual(homes: Apart) -> None:
    gale = homes[0]
    assert (await said_dose(gale))[-1].startswith("Logged: Tylenol 2.5ml")


async def test_a_dose_there_asks_first_though_nothing_had_been_sent(homes: Apart) -> None:
    gale, hana, _ = homes
    save(hana, MED, "2.5ml", 6)
    give(hana, MED)  # not sent yet: Gale's Themi asks for it
    clock.advance(timedelta(hours=2))
    said = "\n".join(await said_dose(gale))
    assert "Ivo had Tylenol" in said and ", at the other home (2 hours before this one)" in said
    assert "every 6 hours" in said and "Hana" not in said
    assert [d.by_name for d in doses(gale)] == ["the other home"]


async def test_a_home_that_cant_be_reached_is_said_and_the_dose_can_still_be_logged(
    homes: Apart,
) -> None:
    gale, _, between = homes
    between.down = True
    clock.advance(timedelta(hours=3))
    said = "\n".join(await said_dose(gale))
    assert CANT + "at 9:00. Ask them before giving another." in said
    assert doses(gale) == []
    assert "Logged: Tylenol" in "\n".join(await said_dose(gale, again=True))
    assert len(doses(gale)) == 1


async def test_a_home_that_answers_too_late_wasnt_reached(
    homes: Apart, monkeypatch: pytest.MonkeyPatch
) -> None:
    gale, hana, between = homes
    give(hana, MED)

    async def slowly(url: str, body: dict, wait: float) -> dict:
        assert wait == 30
        await asyncio.sleep(1)
        return await between.send(url, body, wait)

    links = links_of(gale)
    links.send = slowly
    real = asyncio.timeout
    monkeypatch.setattr("themi_home.two_homes.asyncio.timeout", lambda wait: real(wait / 3000))
    await meds(gale).hear(gale.child("Ivo").id)
    assert CANT in (meds(gale).too_soon(gale.child("Ivo"), MED, clock.now()) or "")


async def test_both_gave_one_apart_and_each_home_is_told_at_once(homes: Apart) -> None:
    gale, hana, between = homes
    between.down = True
    clock.advance(timedelta(hours=14))  # 11 pm: through quiet hours
    give(gale, MED)
    clock.advance(timedelta(minutes=40))
    give(hana, MED)
    between.down = False
    await gale.run_periodic("two_homes.sync")
    for home, here, there in ((gale, "11:00", "11:40"), (hana, "11:40", "11:00")):
        (told,) = [m for m in home.inbox(me(home).name) if "two doses" in m]
        assert f"at {here} here, and at {there} at the other home, 40 minutes apart" in told
        assert "Call your pharmacist or Ivo's doctor now" in told
    await gale.run_periodic("two_homes.sync")
    await hana.run_periodic("two_homes.sync")
    assert sum("two doses" in m for m in gale.inbox("Gale")) == 1


async def test_two_doses_far_enough_apart_or_long_ago_say_nothing(homes: Apart) -> None:
    gale, hana, between = homes
    give(gale, MED)
    clock.advance(timedelta(hours=5))
    give(hana, MED)
    await meet(gale, hana)
    between.down = True
    clock.advance(timedelta(hours=5))
    give(gale, MED)
    give(hana, MED)
    clock.advance(timedelta(days=5))
    between.down = False
    await meet(gale, hana)
    assert not any("two doses" in m for h in (gale, hana) for m in h.inbox(me(h).name))


async def test_while_the_intervals_differ_every_dose_is_asked_about(homes: Apart) -> None:
    gale, hana, between = homes
    between.down = True
    save(gale, MED, "2.5ml", 4)
    save(hana, MED, "2.5ml", 6)
    between.down = False
    await meet(gale, hana)
    said = "\n".join(await said_dose(gale))
    assert "The homes differ on Tylenol: every 4 hours here, every 6 hours at the other" in said
    assert doses(gale) == []
    give(hana, MED)
    clock.advance(timedelta(hours=5))
    said = "\n".join(await said_dose(gale))  # inside the longer of the two
    assert "5 hours before this one" in said and "saved instructions" not in said
    (only,) = record(gale).shared(linked(gale))
    record(gale).agree(me(gale), linked(gale), only.id, 6)
    clock.advance(timedelta(hours=2))
    assert (await said_dose(gale))[-1].startswith("Logged: Tylenol")


async def test_a_reminder_asks_the_other_home_first(homes: Apart) -> None:
    gale, hana, between = homes
    at = time(12, 30)
    meds(gale).save(me(gale), gale.child("Ivo").id, MED, "2.5ml", every_hours=6, times=(at,))
    await meet(gale)
    clock.advance(timedelta(hours=3))
    give(hana, MED)
    clock.advance(timedelta(minutes=30))
    await gale.run_periodic("baby.doses")
    await gale.app.outbox.flush()
    assert "Last given 12:00, at the other home." in gale.inbox("Gale")[-1]
    # Given: one there already, so it asks, and never refuses
    assert "Did you give another one?" in (await gale.tap("Gale", "Given"))[-1]
    assert len(doses(gale)) == 1
    assert (await gale.tap("Gale", "Yes, log it"))[0].startswith("Logged: Tylenol")
    assert len(doses(gale)) == 2
    clock.advance(timedelta(days=1))
    between.down = True
    await gale.run_periodic("baby.doses")
    await gale.app.outbox.flush()
    assert CANT + "yesterday at 12:30." in gale.inbox("Gale")[-1]


async def test_the_wall_asks_again_when_the_other_home_cant_be_reached(homes: Apart) -> None:
    from themi_home import keys
    from themi_home.baby_wall import BabyWall

    gale, _, between = homes
    save(gale, MED, "2.5ml", 6)
    wall: BabyWall = gale.app.services.get(keys.baby_wall)
    ivo, now = gale.child("Ivo"), clock.now()
    (given,) = meds(gale).active(ivo.id)
    form = {"child": str(ivo.id), "medicine": str(given.id), "at": ""}
    between.down = True
    clock.advance(timedelta(minutes=5))
    await meds(gale).hear(ivo.id)
    assert not wall.give(form, None) and doses(gale) == []
    asked = wall.dose_ask(ivo, given, None, now)
    assert asked.soon and CANT in asked.line
    assert wall.give({**form, "seen": asked.seen}, None) and len(doses(gale)) == 1
    assert not wall.give({**form, "seen": asked.seen}, None)  # a second tap


async def test_an_ended_link_is_said_at_each_dose_until_the_medicine_stops(homes: Apart) -> None:
    gale, hana, _ = homes
    save(gale, MED, "2.5ml", 6)
    await meet(gale)
    await links_of(gale).end(me(gale), linked(gale).id)
    gone = "Doses given at the other home won't be known here any more."
    for home in (gale, hana):
        await home.app.outbox.flush()
        assert gone in home.inbox(me(home).name)
        assert f"{gone} Log this dose?" in "\n".join(await said_dose(home))
    save(gale, MED, "2.5ml", 6)  # its own now
    assert (await said_dose(gale))[-1].startswith("Logged: Tylenol")
    meds(hana).stop(me(hana), hana.child("Ivo").id, MED)
    assert (await said_dose(hana))[-1].startswith("Logged: Tylenol")
