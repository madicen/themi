"""IN1: what every calendar service must do, run on each one in
`tests/fixtures/calendar_service.py`. A test a service may not be able to pass asks
`cal.can` first, and is skipped by that, never by the service's name.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from tests.fixtures.calendar_service import HOME, HOUR, SERVICES, CalendarService
from themi import clock
from themi.calendars import AccessLost, ChangedMeanwhile, NotAnswering

KEY = "themi0123456789t12"
WEEK = timedelta(days=7)


def at(day: int, hour: int, minute: int = 0, *, month: int = 10) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=HOME)


NOON = at(22, 12)


@pytest.fixture(params=sorted(SERVICES))
async def cal(request: pytest.FixtureRequest) -> CalendarService:
    clock.freeze(at(21, 10))
    return await SERVICES[request.param](request)


def needs(able: bool) -> None:
    if not able:
        pytest.skip("this service says it can't")


async def titles(cal: CalendarService, starts: datetime, ends: datetime) -> list[str]:
    return [e.title for e in await cal.read(starts, ends)]


# ----- reading --------------------------------------------------------------------------------


async def test_calendars_say_which_can_be_written_to(cal: CalendarService) -> None:
    ours, school = cal.has_calendar("Ours"), cal.has_calendar("School", read_only=True)
    listed = await cal.calendars()
    assert listed[ours] == ("Ours", cal.can.write)
    assert listed[school] == ("School", False)
    assert cal.main in listed


async def test_a_range_is_whatever_overlaps_it(cal: CalendarService) -> None:
    cal.has_event("Over by then", at(22, 8), at(22, 9))
    cal.has_event("Already going", at(22, 8, 30), at(22, 9, 30))
    cal.has_event("Inside", at(22, 10), at(22, 11))
    cal.has_event("Starts as it ends", at(22, 12), at(22, 13))
    assert await titles(cal, at(22, 9), at(22, 12)) == ["Already going", "Inside"]


async def test_an_event_as_themi_reads_it(cal: CalendarService) -> None:
    made = cal.has_event(
        "Dentist",
        NOON,
        NOON + HOUR,
        place="12 Main St",
        notes="Bring the card",
        guests=["sam@friends.example", "ana@friends.example"],
    )
    (event,) = await cal.read(at(22, 0), at(23, 0))
    assert (event.id, event.title, event.place) == (made, "Dentist", "12 Main St")
    assert (event.starts, event.ends) == (NOON, NOON + HOUR)
    assert event.notes == "Bring the card" and event.guests == 2
    assert event.busy and not event.all_day and not event.repeats and not event.call
    assert event.mark is None
    assert await cal.get(made) == event


async def test_free_all_day_declined_and_call(cal: CalendarService) -> None:
    cal.has_event("Bin day", NOON, NOON + HOUR, free=True)
    cal.has_event("Holiday", date(2026, 10, 22), date(2026, 10, 23))
    cal.has_event("Not going", NOON, NOON + HOUR, declined=True)
    cal.has_event("Stand-up", NOON, NOON + HOUR, call=True)
    events = {e.title: e for e in await cal.read(at(22, 0), at(23, 0))}
    assert set(events) == {"Bin day", "Holiday", "Stand-up"}
    assert not events["Bin day"].busy
    assert events["Holiday"].all_day and not events["Holiday"].busy
    assert events["Holiday"].starts == at(22, 0) and events["Holiday"].ends == at(23, 0)
    assert events["Stand-up"].call and events["Stand-up"].busy


async def test_another_calendar_is_read_apart(cal: CalendarService) -> None:
    ours = cal.has_calendar("Ours")
    cal.has_event("Theirs", NOON, NOON + HOUR)
    cal.has_event("Ours", NOON, NOON + HOUR, calendar=ours)
    assert [e.title for e in await cal.read(at(22, 0), at(23, 0), ours)] == ["Ours"]


async def test_an_event_thats_gone_is_nothing(cal: CalendarService) -> None:
    assert await cal.get("nosuchevent") is None


# ----- repeating ones -------------------------------------------------------------------------


async def test_a_weekly_event_keeps_its_time_when_the_clocks_change(cal: CalendarService) -> None:
    """The clocks go back on 1 November. One date is skipped, and one is moved."""
    first = at(20, 17)
    piano = cal.has_event(
        "Piano",
        first,
        first + HOUR,
        repeats=["RRULE:FREQ=WEEKLY;COUNT=5", "EXDATE:20261104T010000Z"],  # the 3rd, at 17:00
    )
    cal.moves_one_date(piano, at(10, 17, month=11), at(11, 15, month=11))
    events = await cal.read(at(19, 0), at(30, 0, month=11))
    assert [e.starts.astimezone(HOME) for e in events] == [
        at(20, 17),
        at(27, 17),
        at(11, 15, month=11),
        at(17, 17, month=11),
    ]
    assert all(e.repeats and e.title == "Piano" for e in events)
    assert len({e.id for e in events}) == 4  # each date has its own


async def test_changing_or_removing_one_date_leaves_the_others(cal: CalendarService) -> None:
    needs(cal.can.write)
    cal.has_event("Swim", at(22, 9), at(22, 10), repeats=["RRULE:FREQ=DAILY;COUNT=3"])
    first, second, _ = await cal.read(at(22, 0), at(26, 0))
    await cal.change(first.id, title="Swim gala")
    await cal.remove(second.id)
    assert await titles(cal, at(22, 0), at(26, 0)) == ["Swim gala", "Swim"]


# ----- writing --------------------------------------------------------------------------------


async def test_what_themi_adds_is_known_as_themis(cal: CalendarService) -> None:
    needs(cal.can.write)
    made = await cal.add(KEY, "Call the plumber", NOON, NOON + HOUR, mark="task:12")
    event = await cal.get(made)
    assert event is not None
    assert (event.title, event.starts, event.ends) == ("Call the plumber", NOON, NOON + HOUR)
    assert event.mark == "task:12"


async def test_an_all_day_event(cal: CalendarService) -> None:
    needs(cal.can.write)
    day = date(2026, 10, 22)
    made = await cal.add(KEY, "Rent", day, day + timedelta(days=1), mark="task:12")
    event = await cal.get(made)
    assert event is not None and event.all_day
    assert (event.starts, event.ends) == (at(22, 0), at(23, 0))


async def test_adding_again_with_the_same_key_doesnt_make_it_twice(cal: CalendarService) -> None:
    needs(cal.can.write)
    first = await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12")
    again = await cal.add(KEY, "Rent, moved", NOON + HOUR, NOON + 2 * HOUR, mark="task:12")
    assert again == first
    (event,) = await cal.read(at(22, 0), at(23, 0))
    assert event.title == "Rent, moved" and event.starts == NOON + HOUR


async def test_a_lost_answer_and_a_retry_make_one_event(cal: CalendarService) -> None:
    needs(cal.can.write)
    cal.loses_an_answer("add")
    with pytest.raises(NotAnswering):
        await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12")
    made = await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12")
    (event,) = await cal.read(at(22, 0), at(23, 0))
    assert event.id == made


async def test_two_with_their_own_keys_are_two(cal: CalendarService) -> None:
    needs(cal.can.write)
    first = await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12")
    second = await cal.add(KEY + "3", "Rent", NOON, NOON + HOUR, mark="task:123")
    assert first != second and len(await cal.read(at(22, 0), at(23, 0))) == 2


async def test_adding_after_it_was_removed_brings_it_back(cal: CalendarService) -> None:
    needs(cal.can.write)
    await cal.remove(await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12"))
    assert await titles(cal, at(22, 0), at(23, 0)) == []
    await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12")
    assert await titles(cal, at(22, 0), at(23, 0)) == ["Rent"]


async def test_a_change_touches_only_what_its_given(cal: CalendarService) -> None:
    needs(cal.can.write)
    made = cal.has_event(
        "Lunch",
        NOON,
        NOON + HOUR,
        place="The Mill",
        notes="Upstairs",
        guests=["sam@friends.example"],
    )
    await cal.change(made, times=(NOON + HOUR, NOON + 2 * HOUR))
    event = await cal.get(made)
    assert event is not None and event.starts == NOON + HOUR
    assert (event.title, event.place, event.notes) == ("Lunch", "The Mill", "Upstairs")
    assert cal.guests_of(made) == ["sam@friends.example"]


async def test_a_change_by_someone_else_meanwhile_isnt_written_over(cal: CalendarService) -> None:
    """IN6a: a change goes to the version Themi read, or not at all."""
    needs(cal.can.write)
    made = cal.has_event("Lunch", NOON, NOON + HOUR)
    with pytest.raises(ChangedMeanwhile):
        await cal.change(
            made,
            times=(NOON + HOUR, NOON + 2 * HOUR),
            meanwhile=lambda: cal.renames(made, "Brunch"),
        )
    event = await cal.get(made)
    assert event is not None and (event.title, event.starts) == ("Brunch", NOON)


async def test_removing_is_safe_to_repeat(cal: CalendarService) -> None:
    needs(cal.can.write)
    made = cal.has_event("Lunch", NOON, NOON + HOUR)
    cal.loses_an_answer("remove")
    with pytest.raises(NotAnswering):
        await cal.remove(made)
    await cal.remove(made)
    await cal.remove("nosuchevent")
    assert await titles(cal, at(22, 0), at(23, 0)) == []


async def test_guests_arent_told_unless_themi_says_so(cal: CalendarService) -> None:
    needs(cal.can.write and cal.can.quiet)
    made = cal.has_event("Lunch", NOON, NOON + HOUR, guests=["sam@friends.example"])
    await cal.change(made, title="Late lunch")
    await cal.remove(made)
    assert cal.guests_told() == 0


async def test_moving_in_one_step_keeps_its_guests(cal: CalendarService) -> None:
    needs(cal.can.move)
    ours = cal.has_calendar("Ours")
    made = cal.has_event("Lunch", NOON, NOON + HOUR, guests=["sam@friends.example"])
    moved = await cal.move(made, ours)
    assert await titles(cal, at(22, 0), at(23, 0)) == []
    event = await cal.get(moved, ours)
    assert event is not None and event.title == "Lunch"
    assert cal.guests_of(moved) == ["sam@friends.example"] and cal.guests_told() == 0


async def test_making_a_calendar(cal: CalendarService) -> None:
    needs(cal.can.make_calendar)
    made = await cal.make_calendar("Themi")
    assert (await cal.calendars())[made] == ("Themi", True)
    await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12", calendar=made)
    assert [e.title for e in await cal.read(at(22, 0), at(23, 0), made)] == ["Rent"]


# ----- when it goes wrong ---------------------------------------------------------------------


async def test_not_answering_changes_nothing(cal: CalendarService) -> None:
    made = cal.has_event("Lunch", NOON, NOON + HOUR)
    cal.breaks()
    with pytest.raises(NotAnswering):
        await cal.read(at(22, 0), at(23, 0))
    if cal.can.write:
        with pytest.raises(NotAnswering):
            await cal.change(made, title="Dinner")
        with pytest.raises(NotAnswering):
            await cal.change(made, title="Dinner")
    assert await titles(cal, at(22, 0), at(23, 0)) == ["Lunch"]


async def test_a_refused_sign_in_is_lost_access(cal: CalendarService) -> None:
    cal.refuses()
    with pytest.raises(AccessLost):
        await cal.read(at(22, 0), at(23, 0))
    if cal.can.write:
        with pytest.raises(AccessLost):
            await cal.add(KEY, "Rent", NOON, NOON + HOUR, mark="task:12")
