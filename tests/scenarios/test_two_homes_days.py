"""HH18 and HH21 (Themi Two Homes Plan, "The schedule between homes"): whose days Ivo's are,
linked or not, and the schedule both homes see."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.households import House, apart, links_of
from tests.fixtures.two_homes import Apart, homes, linked, me, meet
from themi import clock
from themi_home import keys
from themi_home.two_homes_days import OTHER, THIRD, WhoseDays, cycle_of
from themi_home.two_homes_entries import same_place
from themi_home.two_homes_settings import TwoHomesPreferences
from themi_home.two_homes_talk import for_the_child
from themi_home.two_homes_wire import HomesError

__all__ = ["apart", "homes"]

LA = ZoneInfo("America/Los_Angeles")
PAGE = "/children/days"


def days(home: House) -> WhoseDays:
    return links_of(home).days


def ivo(home: House) -> int:
    return home.child("Ivo").id


def monday() -> date:
    """The next Monday from the test's start."""
    today = clock.now().astimezone(LA).date()
    return today + timedelta(days=7 - today.weekday())


def set_days(home: House, pattern: str = "weeks", starts: date | None = None, **more: object):
    """A pattern starting at this home, from `starts`."""
    found = days(home)
    order = [found.here, found.there(ivo(home))]
    body = {
        "pattern": pattern, "starts": (starts or monday()).isoformat(), "at": "17:00",
        "place": "the school gate", "cycle": cycle_of(pattern, order), **more,
    }  # fmt: skip
    return found.suggest(me(home), ivo(home), "pattern", body)


def letters(home: House, first: date, count: int) -> str:
    """H for each day here, o for the other home, 3 for a third, - for nobody's."""
    found, said = days(home), ""
    for n in range(count):
        owner = found.owner(ivo(home), first + timedelta(days=n))
        said += "-" if owner is None else "H" if owner == found.here else (
            "3" if owner == THIRD else "o"
        )  # fmt: skip
    return said


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=LA)


async def agree(gale: House, hana: House) -> None:
    """What Gale suggested reaches Hana, who says yes."""
    await meet(gale, hana)
    for found in days(hana).waiting(ivo(hana)):
        days(hana).answer(me(hana), found.id, True)
    await meet(hana, gale)


async def asked(home: House, words: str) -> str:
    """A suggestion waits for a good moment: the message, once one comes."""
    name = me(home).name
    for _ in range(12):
        found = [m for m in home.inbox(name) if words in m]
        if found:
            return found[-1]
        await home.advance(hours=1)
    raise AssertionError(home.inbox(name))


# ----- patterns -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "fortnight"),
    [
        ("weeks", "HHHHHHHooooooo"),
        ("2-2-3", "HHooHHHooHHooo"),
        ("2-2-5-5", "HHooHHHHHooooo"),
        ("school", "HHHHHooHHHHHoo"),
    ],
)
def test_every_pattern(apart: Apart, pattern: str, fortnight: str) -> None:
    gale, starts = apart[0], monday()
    set_days(gale, pattern)
    assert letters(gale, starts, 28) == fortnight * 2
    assert letters(gale, starts - timedelta(days=1), 1) == "-"


def test_a_2_2_5_5_gives_each_home_the_same_weekdays(apart: Apart) -> None:
    """Mondays and Tuesdays always here, Wednesdays and Thursdays always there."""
    gale, starts = apart[0], monday()
    set_days(gale, "2-2-5-5")
    for week in range(4):
        assert letters(gale, starts + timedelta(weeks=week), 4) == "HHoo"


def test_days_picked_by_hand(apart: Apart) -> None:
    gale, starts = apart[0], monday()
    here, there = days(gale).here, OTHER
    picked = [here, there] * 7
    set_days(gale, "hand", cycle=picked)
    assert letters(gale, starts, 16) == "Ho" * 8


def test_nothing_is_set_until_a_parent_sets_it(apart: Apart) -> None:
    gale = apart[0]
    assert letters(gale, monday(), 7) == "-------"
    assert days(gale).is_here(ivo(gale)) and days(gale).now_words(gale.child("Ivo")) == ""


def test_three_homes(apart: Apart) -> None:
    gale, starts = apart[0], monday()
    order = [days(gale).here, OTHER, THIRD]
    set_days(gale, cycle=cycle_of("weeks", order), names={THIRD: "Grandma's"})
    assert letters(gale, starts, 28) == "H" * 7 + "o" * 7 + "3" * 7 + "H" * 7
    clock.advance(at(starts + timedelta(days=15), 12) - clock.now())
    assert days(gale).now_words(gale.child("Ivo")).startswith("At Grandma's until ")


def test_days_that_make_no_sense_are_refused(apart: Apart) -> None:
    gale = apart[0]
    with pytest.raises(HomesError, match="start on a Monday"):
        set_days(gale, "school", monday() + timedelta(days=1))
    with pytest.raises(HomesError, match="no pattern"):
        set_days(gale, "hand", cycle=[days(gale).here] * 14)


# ----- agreed by both -------------------------------------------------------------------------


async def test_a_pattern_counts_once_the_other_parent_agrees(homes: Apart) -> None:
    gale, hana, _ = homes
    starts = monday()
    set_days(gale)
    await meet(gale, hana)
    said = await asked(hana, "Ivo's other home suggests: Alternating weeks")
    assert "starting at the other home" in said and "Handover at 5:00 pm, the school gate" in said
    assert "Gale" not in said
    assert letters(gale, starts, 7) == letters(hana, starts, 7) == "-------"
    assert "Agreed" in (await hana.tap("Hana", "Yes"))[-1]
    await meet(hana, gale)
    assert "Agreed: Alternating weeks" in gale.inbox("Gale")[-1]
    assert letters(gale, starts, 14) == "HHHHHHHooooooo"
    assert letters(hana, starts, 14) == "oooooooHHHHHHH"


async def test_until_then_the_last_agreed_days_stand(homes: Apart) -> None:
    gale, hana, _ = homes
    starts = monday()
    set_days(gale)
    await agree(gale, hana)
    set_days(hana, "2-2-3")
    await meet(hana, gale)
    assert letters(gale, starts, 7) == "HHHHHHH"
    await asked(gale, "suggests: 2-2-3")
    assert (await gale.tap("Gale", "Not this time"))[-1] == "Okay, not this time."
    await meet(gale, hana)
    await asked(hana, "Not this time: 2-2-3")
    assert not any("suggests: Alternating" in m for m in hana.inbox("Hana"))  # answered already
    assert letters(gale, starts, 7) == "HHHHHHH" and letters(hana, starts, 7) == "ooooooo"


def swap(home: House, first: date, last: date, where: str, **more: object):
    found = days(home)
    owner = found.here if where == "here" else found.there(ivo(home))
    body = {"first": first.isoformat(), "last": last.isoformat(), "home": owner, **more}
    return found.suggest(me(home), ivo(home), "swap", body)


async def test_a_swap_across_a_months_end_and_a_clock_change(homes: Apart) -> None:
    """October 31 to November 5, 2028: the clocks go back on November 5, 2028."""
    gale, hana, _ = homes
    clock.advance(at(date(2028, 10, 20), 12) - clock.now())
    set_days(gale, starts=date(2028, 10, 23))
    await agree(gale, hana)
    first, last = date(2028, 10, 31), date(2028, 11, 5)
    swap(gale, first, last, "here")
    await agree(gale, hana)
    assert letters(gale, date(2028, 10, 30), 8) == "oHHHHHHH"
    assert letters(hana, date(2028, 10, 30), 8) == "Hooooooo"
    before = days(gale).handover_on(ivo(gale), first)
    assert before is not None and before.at == at(first, 17)
    clock.advance(timedelta(minutes=1))
    # The day it changes: 5 pm by the clock on the wall, on either side of the change
    set_days(gale, starts=date(2028, 10, 22), cycle=cycle_of("weeks", [
        days(gale).here, days(gale).there(ivo(gale))]))  # fmt: skip
    await agree(gale, hana)
    late = days(gale).handover_on(ivo(gale), date(2028, 11, 12))
    assert late is not None and late.at.astimezone(LA).hour == 17
    assert late.at.utcoffset() == timedelta(hours=-8)
    assert before.at.utcoffset() == timedelta(hours=-7)


async def test_a_swap_nobody_answers_lapses_with_no_reminder(homes: Apart) -> None:
    gale, hana, _ = homes
    starts = monday()
    set_days(gale)
    await agree(gale, hana)
    swap(hana, starts, starts, "here")
    await meet(hana, gale)
    await asked(gale, "suggests: Mon")
    said = len(gale.inbox("Gale"))
    clock.advance(at(starts + timedelta(days=1), 9) - clock.now())
    await gale.app.outbox.flush()
    assert len(gale.inbox("Gale")) == said and days(gale).waiting(ivo(gale)) == []
    assert days(hana).waiting(ivo(hana)) == []
    assert letters(gale, starts, 1) == "H"


async def test_a_yes_said_in_time_counts_though_its_heard_late(homes: Apart) -> None:
    gale, hana, between = homes
    starts = monday()
    set_days(gale)
    await agree(gale, hana)
    swap(gale, starts, starts, "there")
    await meet(gale, hana)
    await asked(hana, "suggests: Mon")
    between.down = True
    await hana.tap("Hana", "Yes")
    clock.advance(at(starts + timedelta(days=2), 9) - clock.now())
    between.down = False
    await meet(hana, gale)
    assert letters(gale, starts, 2) == "oH" and letters(hana, starts, 2) == "Ho"


async def test_only_a_guardian_answers_and_only_the_other_homes(homes: Apart) -> None:
    gale, hana, _ = homes
    found = set_days(gale)
    await meet(gale, hana)
    with pytest.raises(HomesError, match="waiting for an answer here"):
        days(gale).answer(me(gale), found.id, True)
    theirs = days(hana).waiting(ivo(hana))[0]
    days(hana).answer(me(hana), theirs.id, True)
    with pytest.raises(HomesError, match="been answered"):
        days(hana).answer(me(hana), theirs.id, False)


async def test_ending_the_link_leaves_the_days_as_each_homes_own(homes: Apart) -> None:
    gale, hana, _ = homes
    starts = monday()
    set_days(gale)
    await agree(gale, hana)
    await links_of(gale).end(me(gale), linked(gale).id)
    assert letters(gale, starts, 14) == "HHHHHHHooooooo"
    assert letters(hana, starts, 14) == "oooooooHHHHHHH"
    clock.advance(timedelta(minutes=1))
    set_days(hana, starts=starts)  # hers to change now, without asking
    assert letters(hana, starts, 14) == "HHHHHHHooooooo"
    assert letters(gale, starts, 14) == "HHHHHHHooooooo"


# ----- where he is ----------------------------------------------------------------------------


async def test_the_day_changes_at_the_handover(homes: Apart) -> None:
    gale, hana, _ = homes
    starts = monday()
    set_days(gale)
    await agree(gale, hana)
    change = starts + timedelta(days=7)
    clock.advance(at(change, 16, 59) - clock.now())
    assert days(gale).is_here(ivo(gale)) and not days(hana).is_here(ivo(hana))
    assert days(gale).now_words(gale.child("Ivo")).startswith("Here until Mon")
    clock.advance(timedelta(minutes=1))
    assert not days(gale).is_here(ivo(gale)) and days(hana).is_here(ivo(hana))
    assert days(gale).now_words(gale.child("Ivo")).startswith("At the other home until Mon")


async def test_the_wall_says_where_he_is_and_the_morning_only_when_asked(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale)
    await agree(gale, hana)
    clock.advance(at(monday() + timedelta(days=9), 9) - clock.now())
    assert "At the other home until" in await gale.wall()
    today = clock.now().astimezone(LA).date()
    assert days(gale).morning_block(me(gale), today) is None
    gale.store.save_preferences(me(gale), me(gale).id, TwoHomesPreferences, morning=True)
    assert (days(gale).morning_block(me(gale), today) or "").startswith("Ivo: at the other home")


async def test_child_here_counts_for_energy_only_once_a_parent_turns_it_on(homes: Apart) -> None:
    gale, hana, _ = homes
    starts = monday()
    set_days(gale)
    await agree(gale, hana)
    assert not days(gale).child_here(me(gale), starts)
    gale.store.save_preferences(me(gale), me(gale).id, TwoHomesPreferences, child_here=True)
    assert days(gale).child_here(me(gale), starts)
    assert not days(gale).child_here(me(gale), starts + timedelta(days=7))
    names = [c[0] for c in gale.app.services.energy.modifiers.conditions]  # type: ignore[attr-defined]
    assert "child_here" in names


# ----- the schedule both see ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("place", "home", "same"),
    [
        ("12 Oak Street, Springfield", "12 Oak St, Springfield, CA 90000", True),
        ("12 oak st", "12 Oak Street", True),
        ("112 Oak St", "12 Oak St", False),
        ("Dr. Lee, 40 Elm Ave", "12 Oak St", False),
        ("", "12 Oak St", False),
        ("Rosenweg", "Rosenweg", True),
    ],
)
def test_same_place(place: str, home: str, same: bool) -> None:
    assert same_place(place, home) is same


async def test_what_a_parent_adds_shows_in_both_homes_and_only_they_change_it(
    homes: Apart,
) -> None:
    gale, hana, _ = homes
    day = monday()
    ours = links_of(gale).schedule
    entry = ours.add(me(gale), ivo(gale), "Dentist", "40 Elm Ave", at(day, 15))
    await meet(gale, hana)
    assert "Dentist: " in hana.inbox("Hana")[-1]
    theirs = links_of(hana).schedule
    (seen,) = theirs.between(ivo(hana), clock.now(), at(day, 23))
    assert (seen.title, seen.place, seen.ours) == ("Dentist", "40 Elm Ave", False)
    assert "from the other home" in await hana.page("Hana", PAGE)
    with pytest.raises(HomesError, match="Only the home that added it"):
        theirs.remove(me(hana), ivo(hana), entry.uid)
    theirs.suggest(me(hana), ivo(hana), entry.uid, at(day, 16))
    await meet(hana, gale)
    await asked(gale, "suggests another time for Dentist")
    assert "Moved: Dentist" in (await gale.tap("Gale", "Yes"))[-1]
    await meet(gale, hana)
    assert theirs.get(entry.uid).starts_at == at(day, 16)  # type: ignore[union-attr]
    ours.remove(me(gale), ivo(gale), entry.uid)
    await meet(gale, hana)
    assert theirs.between(ivo(hana), clock.now(), at(day, 23)) == []


async def test_the_other_homes_entry_is_on_a_parents_day_and_the_wall(homes: Apart) -> None:
    gale, hana, _ = homes
    today = clock.now().astimezone(LA).date()
    links_of(gale).schedule.add(me(gale), ivo(gale), "Dentist", "", at(today, 15))
    await meet(gale, hana)
    summary = hana.app.services.maybe(keys.day_summary)
    if summary is not None:
        found = summary.events(me(hana), today)
        assert [(e.title, whose) for e, whose in found] == [("Dentist", " (Ivo's)")]
        assert found[0][0].on_wall


async def test_a_teen_sees_both_homes_schedule_and_a_tween_doesnt(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale)
    links_of(hana).schedule.add(me(hana), ivo(hana), "Orthodontist", "", at(monday(), 15))
    await agree(gale, hana)
    children = gale.app.services.get(keys.children)
    child = gale.child("Ivo")
    assert for_the_child(links_of(gale), child) == ""
    gale.store.db.execute("UPDATE child_stages SET stage = 'tween' WHERE child_id = ?", (child.id,))
    assert children.in_stage(child.id, "tween") and for_the_child(links_of(gale), child) == ""
    gale.store.db.execute("UPDATE child_stages SET stage = 'teen' WHERE child_id = ?", (child.id,))
    said = for_the_child(links_of(gale), child)
    assert "here" in said and "at the other home" in said and "Orthodontist" in said
    assert "Hana" not in said


# ----- holidays (HH21) ------------------------------------------------------------------------


def holiday(home: House, title: str, month: int, day: int, count: int = 1, **more: object):
    found = days(home)
    body = {
        "title": title, "month": month, "day": day, "days": count,
        "homes": [found.here, found.there(ivo(home))], "since": 2027, "at": "10:00", **more,
    }  # fmt: skip
    return found.suggest(me(home), ivo(home), "holiday", body)


async def test_a_holiday_by_turns_over_three_years(homes: Apart) -> None:
    gale, hana, _ = homes
    holiday(gale, "New Year", 12, 31, 2)
    await agree(gale, hana)
    for year, who in ((2027, "H"), (2028, "o"), (2029, "H")):
        eve = date(year, 12, 31)
        assert letters(gale, eve - timedelta(days=1), 4) == f"-{who}{who}-"
        assert letters(hana, eve, 1) == ("o" if who == "H" else "H")


def test_a_holiday_on_the_nth_weekday(apart: Apart) -> None:
    gale = apart[0]
    holiday(gale, "Thanksgiving", 11, 3, nth=4, homes=[OTHER])
    assert letters(gale, date(2027, 11, 25), 1) == letters(gale, date(2028, 11, 23), 1) == "o"
    assert letters(gale, date(2027, 11, 18), 1) == "-"
    holiday(gale, "thanksgiving", 11, 3, nth=-1, homes=[OTHER])  # takes the old one's place
    (kept,) = days(gale).agreed(ivo(gale), "holiday")
    assert days(gale).said(kept) == (
        "thanksgiving, the last Thursday of November: each year at the other home."
    )


def test_a_holiday_comes_before_the_pattern_and_a_swap_before_both(apart: Apart) -> None:
    """Across a handover: the pattern's Monday change is inside it."""
    gale, starts = apart[0], monday()
    set_days(gale)
    first = starts + timedelta(days=5)
    holiday(gale, "The fair", first.month, first.day, 4, homes=[OTHER])
    assert letters(gale, starts, 10) == "HHHHHooooo"
    change = days(gale).handover_on(ivo(gale), first)
    assert change is not None and change.at == at(first, 10)
    assert days(gale).handover_on(ivo(gale), starts + timedelta(days=7)) is None
    swap(gale, first, first, "here")
    assert letters(gale, starts, 10) == "HHHHHHoooo"


# ----- the page and chat ----------------------------------------------------------------------


async def test_a_parent_alone_sets_days_on_the_page(apart: Apart) -> None:
    gale, starts = apart[0], monday()
    page = await gale.page("Gale", PAGE)
    assert "None set." in page and "court order" in page
    said = await gale.post(
        "Gale", PAGE, child=str(ivo(gale)), action="pattern", pattern="2-2-3",
        starts=starts.isoformat(), first="there", at="17:00", place="Library",
    )  # fmt: skip
    assert "Saved." in said and "at the other home, from" not in said.split("The days")[0]
    assert letters(gale, starts, 7) == "ooHHooo"
    await gale.post(
        "Gale", PAGE, child=str(ivo(gale)), action="swap", first=starts.isoformat(), home="here"
    )
    assert letters(gale, starts, 7) == "HoHHooo"
    await gale.post(
        "Gale", PAGE, child=str(ivo(gale)), action="holiday", title="Lantern night", month="3",
        day="3", nth="0", weekday="0", days="1", whose="turns_here", since="2027",
    )  # fmt: skip
    page = await gale.page("Gale", PAGE)
    assert "Lantern night, March 3: by turns" in page
    bad = await gale.post(
        "Gale", PAGE, child=str(ivo(gale)), action="holiday", title="No such day", month="2",
        day="31", nth="0", weekday="0", days="1", whose="here", since="2027",
    )  # fmt: skip
    assert "Check the dates and the time." in bad


async def test_whose_day_it_is_in_chat(homes: Apart) -> None:
    gale, hana, _ = homes
    set_days(gale)
    links_of(hana).schedule.add(me(hana), ivo(hana), "Swim lesson", "", at(monday(), 15))
    await agree(gale, hana)
    gale.primary.queue_tool_call("whose_days", {"child": "Ivo"})
    gale.primary.queue_text("He's here.")
    assert (await gale.say("Gale", "Who has Ivo on Monday?"))[-1] == "He's here."
    told = str(gale.primary.requests[-1])
    assert "at the other home" in told and "Swim lesson" in told and "<data" in told
