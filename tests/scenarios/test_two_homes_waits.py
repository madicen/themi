"""HH19 in the later stages: what a school-age or a small child's away days put off, on the
household the other children's tests use; and HH18's shared schedule, gathered from what's here."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.households import apart, link, links_of
from tests.fixtures.two_homes import Apart, homes, linked, me, meet
from tests.scenarios.harness import Scenario
from tests.scenarios.test_little import (
    at_two,
    bedtime_with_her,
    cards,
    chore,
    cues_now,
    her_week,
    tuesday_evening,
    wall,
)
from tests.scenarios.test_little import linked as google
from tests.scenarios.test_school import birds_slipped, slip_notes
from tests.scenarios.test_school_activities import allie_seven, soccer
from tests.scenarios.test_travel import at, local, ready
from tests.scenarios.test_triage import ERIN
from tests.scenarios.test_two_homes_days import ivo
from themi import clock
from themi_home import keys
from themi_home.little import LittleSettings
from themi_home.two_homes_days import OTHER

__all__ = ["apart", "at_two", "google", "homes", "ready", "wall"]

PACIFIC = ZoneInfo("America/Los_Angeles")


def away(scenario: Scenario, then: Callable[[datetime], bool] = lambda moment: True) -> None:
    scenario.app.services.get(keys.children).elsewhere = lambda child, moment: then(moment)


# ----- a small child --------------------------------------------------------------------------


async def test_no_cue_while_shes_away(scenario: Scenario, at_two: None) -> None:
    from tests.scenarios.test_little import allie_little

    allie_little(scenario)
    await chore(scenario, "Fold the laundry")
    away(scenario)
    assert await cues_now(scenario) == []
    away(scenario, lambda moment: False)
    assert await cues_now(scenario) == ["Fold the laundry today. She could match the socks."]


async def test_the_home_shes_at_takes_her_and_the_other_picks_her_up(
    scenario: Scenario, google: FakeGcal, at_two: None
) -> None:
    """The handover's at noon tomorrow: this home's drop-off, and the other's pick-up."""
    her_week(scenario)
    noon = datetime(2028, 9, 6, 12, tzinfo=PACIFIC)
    away(scenario, lambda moment: moment >= noon)
    tuesday_evening()
    await scenario.run_periodic("little.daycare")
    assert [summary for _, summary, _ in cards(scenario)] == [
        "Drop off Allie, Wednesday at 8:30 am, on your calendar"
    ]
    assert any("daycare bag" in m for m in scenario.inbox("Erin"))


async def test_a_daycare_day_from_the_other_home_puts_nothing_here(
    scenario: Scenario, google: FakeGcal, at_two: None
) -> None:
    her_week(scenario)
    away(scenario)
    tuesday_evening()
    await scenario.run_periodic("little.daycare")
    assert cards(scenario) == []
    assert not any("daycare bag" in m for m in scenario.inbox("Erin"))


async def test_a_routine_with_her_isnt_shown_or_checked(wall: Scenario) -> None:
    bedtime_with_her(wall)
    from themi_home.little_routines import PictureRoutines

    pictures = wall.app.services.get(keys.little_routines)
    assert isinstance(pictures, PictureRoutines) and pictures.cards()
    away(wall)
    assert pictures.cards() == ()
    routines, before = wall.app.services.get(keys.routines), len(wall.inbox("Erin"))
    for _ in range(12):
        clock.advance(timedelta(minutes=30))
        await routines.check()
        await wall.app.outbox.flush()
    assert not any("Bath" in m for m in wall.inbox("Erin")[before:])


# ----- at school ------------------------------------------------------------------------------


async def test_a_job_that_came_due_while_away_is_never_brought_up(scenario: Scenario) -> None:
    _, task = await birds_slipped(scenario)
    due = task.due_on
    assert due is not None
    away(scenario, lambda moment: moment.astimezone(PACIFIC).date() <= due)
    clock.advance(timedelta(hours=11))  # the evening it would be said, and she's here
    await scenario.run_periodic("school.slips")
    await scenario.app.outbox.flush()
    assert slip_notes(scenario) == []


async def test_soccer_on_the_other_homes_day_is_theirs_to_drive(
    scenario: Scenario, ready: FakeGcal
) -> None:
    await soccer(scenario, "Erin", gear=("cleats",))
    ready.add_event(ERIN, local(15), local(16), summary="Allie soccer practice",
                    location="Smile Dental")  # fmt: skip
    away(scenario)
    assert await at(scenario, 13, 5) == []
    await scenario.run_periodic("school.gear")
    assert await at(scenario, 14, 10) == []
    assert not [t for t in scenario.inbox("Erin") if "cleats" in t]


async def test_the_bag_list_is_the_home_shes_at(scenario: Scenario) -> None:
    allie = allie_seven(scenario)
    evening = clock.now().astimezone(PACIFIC).replace(hour=18, minute=5)
    clock.advance(evening - clock.now())
    tomorrow = (evening + timedelta(days=1)).date()
    scenario.app.db.execute(
        "INSERT INTO child_bag_items (child_id, day, item, made_at) VALUES (?, ?, ?, ?)",
        (allie.id, tomorrow.isoformat(), "library book", "2026-10-20T10:00:00"),
    )
    away(scenario)
    await scenario.run_periodic("school.bag")
    await scenario.app.outbox.flush()
    assert not any("library book" in m for m in scenario.inbox("Erin"))
    away(scenario, lambda moment: False)
    await scenario.run_periodic("school.bag")
    await scenario.app.outbox.flush()
    assert any("library book" in m for m in scenario.inbox("Erin"))


# ----- the shared schedule --------------------------------------------------------------------


async def test_what_crosses_is_the_childs_and_never_this_homes_address(
    scenario: Scenario, fake_two_homes: bool, ready: FakeGcal
) -> None:
    from tests.scenarios.test_travel import HOME

    allie = await soccer(scenario, "Erin")
    ready.add_event(ERIN, local(15), local(16), summary="Allie soccer practice",
                    location="Smile Dental")  # fmt: skip
    ready.add_event(ERIN, local(17), local(18), summary="Soccer team snack", location=HOME)
    ready.add_event(ERIN, local(11), local(12), summary="Lawyer", location="Smile Dental")
    await scenario.run_periodic("calendar.busy")
    found = scenario.app.services.get(keys.two_homes).schedule.own(allie.id)
    assert [(e.title, e.place) for e in found] == [("Soccer", "Smile Dental"), ("Soccer", "")]


async def test_daycare_days_cross_and_a_changed_one_follows(homes: Apart) -> None:
    gale, hana, _ = homes
    child, children = ivo(gale), gale.app.services.get(keys.children)
    children.turn_on(me(gale), child, "little")
    daycare = gale.app.services.get(keys.daycare)
    gale.store.save_household(me(gale), LittleSettings, daycare_place="Little Acorns")
    daycare.set_day(me(gale), child, 4, time(8, 30), me(gale).id, time(17), None)
    await gale.run_periodic("two_homes.schedule")
    await meet(gale, hana)
    theirs, now = links_of(hana).schedule, clock.now()
    seen = theirs.between(ivo(hana), now, now + timedelta(days=20))
    assert [(e.title, e.place, e.ours) for e in seen] == [("Daycare", "Little Acorns", False)] * 2
    assert "Gale" not in str([e.title for e in seen]) and len(hana.inbox("Hana")) > 0
    assert not any("Daycare" in m for m in hana.inbox("Hana"))  # shown, never sent about
    assert hana.app.services.get(keys.day_summary).events(me(hana), seen[0].starts_at.date()) == []
    daycare.set_day(me(gale), child, 4, time(9), me(gale).id, time(15), None)
    await gale.run_periodic("two_homes.schedule")
    await meet(gale, hana)
    after = theirs.between(ivo(hana), now, now + timedelta(days=20))
    assert [e.uid for e in after] == [e.uid for e in seen]
    assert after[0].starts_at.astimezone(PACIFIC).hour == 9
    daycare.set_day(me(gale), child, 4, None, None, None, None)
    await gale.run_periodic("two_homes.schedule")
    await meet(gale, hana)
    assert theirs.between(ivo(hana), now, now + timedelta(days=20)) == []


async def test_a_new_link_gets_the_schedule_the_old_one_had(homes: Apart) -> None:
    gale, hana, _ = homes
    when = clock.now() + timedelta(days=10)
    links_of(gale).schedule.add(me(gale), ivo(gale), "Dentist", "", when)
    await meet(gale, hana)
    await links_of(gale).end(me(gale), linked(gale).id)
    hana.store.db.execute("DELETE FROM two_homes_entries")
    await link(gale, hana)
    await meet(gale, hana)
    found = links_of(hana).schedule.between(ivo(hana), clock.now(), when + timedelta(days=1))
    assert [e.title for e in found] == ["Dentist"]
    assert links_of(hana).days.there(ivo(hana)) != OTHER
