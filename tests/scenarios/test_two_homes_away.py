"""HH19 and HH20 (Themi Two Homes Plan, "While the child is at the other home", "Handovers"):
what waits while Ivo's away, whose reminder a medicine is, and the card before a handover."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from tests.fixtures.households import House, apart, links_of
from tests.fixtures.two_homes import Apart, give, homes, me, meds, meet, save
from tests.scenarios.test_two_homes_days import (
    PAGE,
    agree,
    at,
    days,
    ivo,
    monday,
    set_days,
    swap,
)
from themi import clock
from themi_home import keys

__all__ = ["apart", "homes"]


async def go(moment: datetime, *homes: House) -> None:
    clock.advance(moment - clock.now())
    for home in homes:
        await home.app.outbox.flush()


def daily(home: House, *times: int) -> None:
    meds(home).save(
        me(home), ivo(home), "Amoxicillin", "5ml", every_hours=8, times=tuple(map(time, times))
    )


def said(home: House, words: str) -> list[str]:
    return [m for m in home.inbox(me(home).name) if words in m]


# ----- what waits -----------------------------------------------------------------------------


async def test_a_medicine_reminder_goes_to_the_home_hes_at(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale, "2-2-3")
    daily(gale, 8)
    await agree(gale, hana)
    first, who = monday(), ""
    for n in range(8):  # a week with its handovers, Monday to Monday
        await go(at(first + timedelta(days=n), 8), gale, hana)
        before = len(said(gale, "as saved")), len(said(hana, "as saved"))
        for home in (gale, hana):
            await home.run_periodic("baby.doses")
            await home.app.outbox.flush()
        after = len(said(gale, "as saved")), len(said(hana, "as saved"))
        who += {(1, 0): "G", (0, 1): "H"}[(after[0] - before[0], after[1] - before[1])]
    # Before 5 pm on the day it changes, he's still where he was
    assert who == "GGGHHGGG"


async def test_a_reminder_isnt_left_to_a_home_that_doesnt_know_the_day_is_its(
    homes: Apart,
) -> None:
    """Hana says yes to a swap that gives Gale the day, and Gale's Themi hasn't heard."""
    gale, hana, between = homes
    first = monday()
    set_days(gale)
    daily(gale, 18)
    await agree(gale, hana)
    away = first + timedelta(days=8)  # Hana's
    swap(gale, away, away, "here")
    await meet(gale, hana)
    between.down = True
    (asked,) = days(hana).waiting(ivo(hana))
    clock.advance(timedelta(minutes=1))
    days(hana).answer(me(hana), asked.id, True)
    await go(at(away, 18), gale, hana)
    assert not days(hana).is_here(ivo(hana)) and not days(gale).is_here(ivo(gale))
    await hana.run_periodic("baby.doses")
    await hana.app.outbox.flush()
    assert said(hana, "as saved")


async def test_the_babys_card_and_the_diaper_gap_wait(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale)
    await agree(gale, hana)
    first, logs = monday(), gale.app.services.get(keys.baby_logs)
    await go(at(first + timedelta(days=6), 9), gale)
    logs.log(ivo(gale), "diaper", {"diaper": "dirty"}, by=me(gale))
    wall = gale.app.services.get(keys.baby_wall)
    assert len(wall.cards()) == 1
    await go(at(first + timedelta(days=8), 9), gale)
    assert wall.cards() == ()
    from themi_home.baby_away import hours_in, spans

    start, end = at(first + timedelta(days=6), 9), at(first + timedelta(days=14), 17)
    found = spans(logs, ivo(gale), start, end + timedelta(hours=1))
    assert [(a.left, a.back) for a in found] == [(at(first + timedelta(days=7), 17), end)]
    assert hours_in(found, start, end) == timedelta(days=7)


async def test_nothing_changes_with_no_days_set(homes: Apart) -> None:
    gale = homes[0]
    logs = gale.app.services.get(keys.baby_logs)
    assert days(gale).away_spans(ivo(gale), clock.now(), clock.now() + timedelta(days=9)) == []
    assert logs.children.with_us(ivo(gale))


def test_a_routine_with_him_waits(homes: Apart) -> None:
    from themi_home.little_routines import PictureRoutines

    gale = homes[0]
    pictures = PictureRoutines(gale.app.services)
    routines = gale.app.services.get(keys.routines)
    routine, _ = routines.set(me(gale), "Bedtime", time(19), time(20))
    pictures.mark(me(gale), routine.id, ivo(gale))
    assert not pictures.waits(routine.id, clock.now())
    gale.app.services.get(keys.children).elsewhere = lambda child, moment: True
    assert pictures.waits(routine.id, clock.now())


# ----- the handover card ----------------------------------------------------------------------


async def ticks(*homes: House) -> None:
    for home in homes:
        await home.run_periodic("two_homes.handovers")
        await home.app.outbox.flush()


async def test_both_sides_of_a_handover(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale)
    save(gale, "Amoxicillin", "5ml", 8)
    links_of(gale).handovers.set_along(me(gale), ivo(gale), "Blue blanket\n\nInhaler")
    await agree(gale, hana)
    change = monday() + timedelta(days=7)
    await go(at(change, 12), gale, hana)
    give(gale, "Amoxicillin")
    await go(at(change, 15, 55), gale, hana)
    await ticks(gale, hana)
    assert not said(gale, "handover is") and not said(hana, "comes here")
    await go(at(change, 16), gale, hana)
    await ticks(gale, hana)
    await ticks(gale, hana)  # once
    (card,) = said(gale, "handover is")
    assert card == (
        "Ivo's handover is at 5:00 pm, the school gate.\n"
        "What goes along: Blue blanket, Inhaler.\n"
        "Medicines being taken now: Amoxicillin, 5ml."
    )
    (theirs,) = said(hana, "comes here")
    assert theirs.startswith("Ivo comes here at 5:00 pm, the school gate.")
    assert "Amoxicillin, 5ml: last given 12:00, not before 8:00" in theirs
    assert "Gale" not in theirs and "Blue blanket" not in theirs
    for home in (gale, hana):
        await go(clock.now() + timedelta(hours=3), home)
        await ticks(home)
    assert len(said(gale, "handover is")) == len(said(hana, "comes here")) == 1


async def test_a_handover_changed_on_the_day(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale)
    await agree(gale, hana)
    change = monday() + timedelta(days=7)
    await go(at(change, 16), gale, hana)
    await ticks(gale)
    assert "5:00 pm" in said(gale, "handover is")[-1]
    swap(gale, change, change, "there", at="18:30", place="the library")
    await agree(gale, hana)
    await go(at(change, 17, 30), gale, hana)
    assert days(gale).is_here(ivo(gale))
    await ticks(gale)
    assert said(gale, "handover is")[-1] == "Ivo's handover is at 6:30 pm, the library."
    swap(gale, change, change, "here")  # and called off: no more about it
    clock.advance(timedelta(minutes=1))
    await agree(gale, hana)
    await go(at(change, 18), gale, hana)
    await ticks(gale)
    assert len(said(gale, "handover is")) == 2 and days(gale).is_here(ivo(gale))


async def test_the_page_keeps_what_goes_along(homes: Apart) -> None:
    gale = homes[0]
    page = await gale.post(
        "Gale", PAGE, child=str(ivo(gale)), action="along", items="Blue blanket\nInhaler"
    )
    assert "Blue blanket\nInhaler</textarea>" in page
