"""V1: the robot vacuum's chores. When it needs a hand (stuck, a jam, the dock's water, a worn
part) whoever has more room hears about it, 5 minutes on, with the room it's in; the robot
sorting itself takes the nudge back; once sorted, Themi offers to clear its alert and send
it home. The clock starts on Wednesday 21 October 2026, 09:00 (Los Angeles); the vacuum is
a Roborock S8 MaxV Ultra."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest

from tests.fakes.cozyla import FakeCozyla
from tests.fakes.roborock import CODE, EMAIL, FakeRoborock
from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_appliance_status import ask, tool_names
from themi import clock
from themi_home import keys
from themi_home.vacuum import CATEGORY, DONE_CATEGORY, EXPIRED_TEXT

ROBOT = "rr-duid-1"
STUCK_IN_KITCHEN = (
    "The vacuum's stuck in the kitchen (it's trapped). Free it and pop it back on the dock?"
)


@pytest.fixture
async def robot(scenario: Scenario, fake_roborock: FakeRoborock) -> FakeRoborock:
    """The vacuum, linked and read once (the starting point: on its dock)."""
    fake_roborock.add_robot(ROBOT, "Robbie")
    fake_roborock.rooms[ROBOT] = "Kitchen"
    watcher = scenario.app.services.maybe(keys.roborock)
    assert watcher is not None
    await watcher.send_code(EMAIL)
    await watcher.link(scenario.member("Erin"), EMAIL, CODE)
    await scenario.run_periodic("devices.vacuum")
    return fake_roborock


async def seen(scenario: Scenario, fake: FakeRoborock, status: str, **changes: object) -> None:
    """The robot reports `status`, and a read comes round (at most 5 minutes on)."""
    fake.set_status(ROBOT, status, **changes)
    clock.advance(timedelta(minutes=5))
    await scenario.run_periodic("devices.vacuum")
    await scenario.app.outbox.flush()


def tasks(scenario: Scenario) -> list[tuple[str, str, int]]:
    return [
        (r["title"], r["status"], r["assignee"])
        for r in scenario.app.db.query("SELECT * FROM tasks ORDER BY id")
    ]


def tired(scenario: Scenario) -> None:
    scenario.app.services.energy.record(scenario.member("Erin"), "text_note", -3, "worn out")


async def test_linking_from_the_accounts_page(
    scenario: Scenario, site: httpx.AsyncClient, fake_roborock: FakeRoborock
) -> None:
    fake_roborock.add_robot(ROBOT, "Robbie")
    await sign_in(scenario, site, "Erin")
    page = await site.get("/accounts")
    assert "Robot vacuum" in page.text and "Send code" in page.text
    asked = await site.post(
        "/family/roborock/code", data={"csrf": csrf_of(page.text), "email": EMAIL}
    )
    assert asked.status_code == 200
    assert f"The code Roborock emailed to {EMAIL}" in asked.text
    done = await site.post(
        "/family/roborock/link",
        data={"csrf": csrf_of(asked.text), "email": EMAIL, "code": CODE},
    )
    assert done.status_code == 303
    assert done.headers["location"] == "/accounts?open=roborock#roborock"
    page_text = await flash(site, "/accounts")
    assert "Linked Roborock. Found Robbie." in page_text
    assert f"Signed in as {EMAIL}" in page_text


async def test_only_an_admin_links_it(
    scenario: Scenario, site: httpx.AsyncClient, fake_roborock: FakeRoborock
) -> None:
    csrf = await sign_in(scenario, site, "Husband")
    response = await site.post("/family/roborock/code", data={"csrf": csrf, "email": EMAIL})
    assert response.status_code == 403
    assert fake_roborock.codes_sent == []


async def test_stuck_in_the_kitchen_goes_to_whoever_has_more_room(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    husband = scenario.member("Husband")
    await seen(scenario, robot, "trapped")
    assert tasks(scenario) == [("Free the stuck vacuum", "open", husband.id)]
    assert await scenario.advance(minutes=4) == []  # it might free itself
    assert await scenario.advance(minutes=1) == [STUCK_IN_KITCHEN]
    assert scenario.inbox("Husband") == [STUCK_IN_KITCHEN]
    assert scenario.last_buttons("Husband") == ["Fixed it", "Later"]  # F58d
    assert scenario.inbox("Erin") == []
    clock.advance(timedelta(minutes=1))
    await scenario.run_periodic("devices.vacuum")  # still stuck: no second task
    assert len(tasks(scenario)) == 1


async def test_freeing_itself_in_five_minutes_sends_nothing(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    await seen(scenario, robot, "trapped")
    clock.advance(timedelta(minutes=2))
    robot.set_status(ROBOT, "cleaning")
    await scenario.run_periodic("devices.vacuum")
    assert tasks(scenario)[0][1] == "cancelled"
    assert await scenario.advance(hours=1) == []
    assert scenario.app.db.query("SELECT 1 FROM outbox WHERE kind = 'vacuum'") == []
    assert scenario.app.db.query("SELECT 1 FROM pending_actions") == []  # it's cleaning: no offer


async def test_out_of_clean_water_and_the_alert_cleared_after_done(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    await seen(scenario, robot, "clean_water_empty")
    assert tasks(scenario)[0][0] == "Refill the vacuum's clean water"
    assert await scenario.advance(minutes=5) == [
        "The vacuum's dock is out of clean water. Refill the tank?"
    ]
    # Refilled; the dock's alert stays until it's cleared. F58d (bug #250): saying it's
    # done clears it then and there, with no second "Go ahead?" card.
    await scenario.tap("Husband", "Done")
    assert tasks(scenario)[0][1] == "done"
    assert scenario.inbox("Husband")[-1] == (
        "Cleared the vacuum's alert, since Refill the vacuum's clean water is done."
    )
    assert not any("Go ahead" in text for text in scenario.inbox("Husband"))
    assert robot.resolved == [(ROBOT, 38)]
    assert robot.sent_home == []  # it's on its dock
    await seen(scenario, robot, "docked")
    assert len(tasks(scenario)) == 1  # gone now; nothing new


async def test_a_done_alert_isnt_raised_again_until_its_gone(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    await seen(scenario, robot, "dirty_water_full")
    await scenario.advance(minutes=5)
    who = "Erin" if scenario.inbox("Erin") else "Husband"
    await scenario.tap(who, "Done")  # F58d: Themi clears the alert...
    await seen(scenario, robot, "dirty_water_full")  # ...but the dock still says full
    assert len(tasks(scenario)) == 1
    await seen(scenario, robot, "docked")
    await seen(scenario, robot, "dirty_water_full")  # full again: a new chore
    assert [t[0] for t in tasks(scenario)] == ["Empty the vacuum's dirty water"] * 2


async def test_the_robot_showing_it_sorted_closes_a_sent_nudge(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    await seen(scenario, robot, "clean_water_empty")
    await scenario.advance(minutes=5)
    await seen(scenario, robot, "docked")  # refilled, and cleared in the app
    assert tasks(scenario)[0][1] == "done"
    assert scenario.edits("Husband")[-1]["text"] == (
        "Marked done: Refill the vacuum's clean water. Thank you."
    )


async def test_a_jam_sorted_then_sent_home_with_a_yes(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    await seen(scenario, robot, "main_brush_jammed")
    assert await scenario.advance(minutes=5) == [
        "The vacuum needs a hand: the main brush is jammed. Tap Fixed it once it's clear, and "
        "Themi clears the alert."
    ]
    clock.advance(timedelta(minutes=10))
    robot.set_status(ROBOT, "idle_away")  # cleared, left where it stopped
    await scenario.run_periodic("devices.vacuum")
    await scenario.app.outbox.flush()
    assert tasks(scenario)[0][1] == "done"
    assert scenario.inbox("Husband")[-1] == (
        "Send the vacuum back to its dock\nGo ahead, or not now?"
    )
    await scenario.tap("Husband", "Go ahead")
    assert robot.sent_home == [ROBOT]
    # Heading home, the "not back on its dock" chore goes before it was ever sent.
    await scenario.run_periodic("devices.vacuum")
    assert await scenario.advance(hours=1) == []
    assert [t[1] for t in tasks(scenario)] == ["done", "cancelled"]


async def test_with_the_rule_on_its_sent_home_without_asking(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    scenario.app.services.autonomy.grant_tier2(CATEGORY, via_rule_id=1, by=scenario.member("Erin"))
    await seen(scenario, robot, "trapped")
    await scenario.advance(minutes=5)
    await scenario.tap("Husband", "Fixed it")  # freed, but it still shows the alert
    assert robot.resolved == [(ROBOT, 8)]
    assert robot.sent_home == [ROBOT]
    assert not any("Go ahead" in text for text in scenario.inbox("Husband"))


async def test_left_off_its_dock_waits_half_an_hour_then_names_the_room(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    robot.rooms[ROBOT] = "Erin's office"
    await seen(scenario, robot, "battery_flat_away")
    assert tasks(scenario)[0][0] == "Put the vacuum back on its dock"
    assert await scenario.advance(minutes=29) == []
    assert await scenario.advance(minutes=1) == [
        "The vacuum didn't make it back to its dock in Erin's office (its battery ran low). "
        "Carry it back?"
    ]


async def test_paused_vacuum_nudges_wait(scenario: Scenario, robot: FakeRoborock) -> None:
    tired(scenario)
    await scenario.say("Husband", "/pause vacuum 2 hours")
    await seen(scenario, robot, "trapped")
    assert STUCK_IN_KITCHEN not in await scenario.advance(minutes=30)
    assert STUCK_IN_KITCHEN in await scenario.advance(hours=2)


async def test_a_worn_part_makes_one_chore(scenario: Scenario, robot: FakeRoborock) -> None:
    tired(scenario)
    robot.set_parts(ROBOT, filter_work_time=530_000)
    for _ in range(3):
        clock.advance(timedelta(hours=6))
        await scenario.run_periodic("devices.vacuum")
    await scenario.app.outbox.flush()
    assert [t[0] for t in tasks(scenario)] == ["Replace the vacuum's filter"]
    assert scenario.inbox("Husband") == [WORN_FILTER]


WORN_FILTER = (
    "The vacuum's filter is nearly worn out. Replace it when you can? Tap Done once that's "
    "done, and Themi resets its counter."
)


async def parts_read(scenario: Scenario, robot: FakeRoborock, **counters: int) -> None:
    robot.set_parts(ROBOT, **counters)
    clock.advance(timedelta(hours=6))
    await scenario.run_periodic("devices.vacuum")
    await scenario.app.outbox.flush()


async def test_a_part_said_done_resets_its_counter(scenario: Scenario, robot: FakeRoborock) -> None:
    """F115 (Michael, 2026-12-31): checking the part's task off resets its life used."""
    tired(scenario)
    await parts_read(scenario, robot, filter_work_time=530_000, side_brush_work_time=600_000)
    await scenario.tap("Husband", "Done")
    assert robot.parts[ROBOT]["filter_work_time"] == 0
    assert robot.parts[ROBOT]["side_brush_work_time"] == 600_000  # only that part's
    assert "Reset the counter for the vacuum's filter." in scenario.inbox("Husband")
    # Worn again, a long time on: a new chore.
    await parts_read(scenario, robot)
    await parts_read(scenario, robot, filter_work_time=530_000)
    assert [t[:2] for t in tasks(scenario)] == [
        ("Replace the vacuum's filter", "done"),
        ("Replace the vacuum's filter", "open"),
    ]


async def test_a_part_taken_off_the_list_keeps_its_counter(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    await parts_read(scenario, robot, filter_work_time=530_000)
    board = scenario.app.services.get(keys.taskboard)
    await board.cancel(scenario.app.db.scalar("SELECT id FROM tasks"), scenario.member("Erin"))
    assert robot.parts[ROBOT]["filter_work_time"] == 530_000


@pytest.mark.parametrize("how", ["offline", "ignored"])
async def test_a_counter_that_wasnt_reset_says_so(
    scenario: Scenario, robot: FakeRoborock, how: str
) -> None:
    tired(scenario)
    await parts_read(scenario, robot, filter_work_time=530_000)
    if how == "offline":
        robot.offline(ROBOT)
    else:
        robot.keeps_counters = True  # it takes the command and changes nothing
    await scenario.tap("Husband", "Done")
    assert tasks(scenario)[0][1] == "done"
    assert (
        "Replace the vacuum's filter is done, but its counter couldn't be reset. Reset it in "
        "the Roborock app."
    ) in scenario.inbox("Husband")


async def test_parts_worn_when_it_was_linked_are_a_task_each_and_one_message(
    scenario: Scenario, fake_roborock: FakeRoborock
) -> None:
    """F115: seven parts were long worn when the vacuum was linked, and nobody was told."""
    tired(scenario)
    fake_roborock.add_robot(ROBOT, "S8 MaxV Ultra")
    fake_roborock.set_parts(
        ROBOT, sensor_dirty_time=2_000_000, strainer_work_times=1432, cleaning_brush_work_times=1431
    )
    watcher = scenario.app.services.get(keys.roborock)
    await watcher.send_code(EMAIL)
    await watcher.link(scenario.member("Erin"), EMAIL, CODE)
    await scenario.run_periodic("devices.vacuum")
    await scenario.app.outbox.flush()
    husband = scenario.member("Husband").id
    assert tasks(scenario) == [
        ("Wipe the vacuum's sensors", "open", husband),
        ("Clean the vacuum dock's water filter", "open", husband),
        ("Replace the vacuum dock's cleaning brush", "open", husband),
    ]
    assert scenario.inbox("Husband") == [
        "Some of the vacuum's parts are due, so each has its own task:\n"
        "- Wipe the vacuum's sensors\n"
        "- Clean the vacuum dock's water filter\n"
        "- Replace the vacuum dock's cleaning brush\n"
        "No rush. Check one off when it's done, and Themi resets its counter."
    ]
    # Only what's replaced is something to buy.
    await scenario.tap("Husband", "Add to Things to Buy")
    buying = scenario.app.services.get(keys.buying)
    assert [i.name for i in buying.lists.things_to_buy(scenario.member("Husband")).open_items] == [
        "Vacuum dock high-speed maintenance brush (Roborock S8 MaxV Ultra)"
    ]
    # Each is checked off by itself.
    board = scenario.app.services.get(keys.taskboard)
    brush = scenario.app.db.scalar("SELECT id FROM tasks WHERE title LIKE '%brush'")
    await board.complete(brush, scenario.member("Husband"), interactive=True)
    parts = fake_roborock.parts[ROBOT]
    assert parts["cleaning_brush_work_times"] == 0 and parts["strainer_work_times"] == 1432


async def test_a_sign_in_that_stops_working_tells_the_admin_once(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    robot.expire()
    await seen(scenario, robot, "trapped")
    await seen(scenario, robot, "trapped")
    assert scenario.inbox("Erin") == [EXPIRED_TEXT]  # the admin, once
    assert scenario.inbox("Husband") == []
    assert tasks(scenario) == []


async def test_asked_how_the_vacuum_is_doing_it_looks(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    robot.set_status(ROBOT, "main_brush_jammed")
    said = await ask(scenario, "How's the robot vacuum doing?", "vacuum")
    assert "appliance_status" in tool_names(scenario)  # the words chose the devices group
    assert "Robbie (vacuum), read just now: stopped with a problem, battery 55%" in said
    assert "it needs a hand: the main brush is jammed" in said


WATER = "The vacuum's dock is out of clean water. Refill the tank?"


async def test_out_of_water_overnight_its_for_either_of_you(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    """F23d: at 4:47 am it went to Erin, asked at 8; Michael saw nothing of it."""
    clock.advance(timedelta(hours=19, minutes=40))  # Thu 4:40 am: both asleep
    await seen(scenario, robot, "clean_water_empty")
    (row,) = scenario.app.db.query("SELECT * FROM tasks")
    assert row["either"] and row["shared"]
    assert await scenario.advance(hours=2, minutes=10) == []  # 6:55: still his quiet hours
    assert await scenario.advance(minutes=10) == [WATER]  # 7:05: they ended at 7
    assert scenario.inbox("Husband") == [WATER] and scenario.inbox("Erin") == []
    await scenario.tap("Husband", "Done")
    assert tasks(scenario)[0][1] == "done"
    await scenario.advance(hours=1, minutes=30)  # past 8 am
    assert WATER not in scenario.inbox("Erin")


async def test_out_of_water_overnight_both_are_asked(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    clock.advance(timedelta(hours=19, minutes=40))
    await seen(scenario, robot, "clean_water_empty")
    await scenario.advance(hours=3, minutes=30)  # 8:15 am, nobody has answered
    assert scenario.inbox("Husband") == [WATER]
    assert scenario.inbox("Erin") == [WATER]


async def test_asked_how_the_vacuum_is_the_chore_and_whose_it_is(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)  # Michael has more room: it's his
    await seen(scenario, robot, "clean_water_empty")
    said = await ask(scenario, "What's the state of the vacuum?", "vacuum")
    assert "Open chore: Refill the vacuum's clean water, Husband's, not asked yet" in said
    await scenario.advance(minutes=5)
    said = await ask(scenario, "And now?", "vacuum")
    assert "Open chore: Refill the vacuum's clean water, Husband's, asked at 9:10 am" in said


async def on_wall(scenario: Scenario, fake_cozyla: FakeCozyla) -> list[str]:
    await scenario.run_periodic("vacuum.wall")
    await scenario.run_periodic("cozyla.sync")
    return [t["todoTitle"] for t in fake_cozyla.in_list(scenario.cozyla_list)]


async def test_a_chore_goes_on_the_wall_once_its_nudge_does(
    scenario: Scenario, robot: FakeRoborock, fake_cozyla: FakeCozyla
) -> None:
    """F23d (Michael, 2026-11-03): "I would also like to see vacuum chores on the wall"."""
    await seen(scenario, robot, "clean_water_empty")
    assert await on_wall(scenario, fake_cozyla) == []  # it may sort itself out
    await scenario.advance(minutes=5)
    assert await on_wall(scenario, fake_cozyla) == ["Refill the vacuum's clean water"]
    await seen(scenario, robot, "docked")  # refilled and cleared: the robot shows it gone
    await on_wall(scenario, fake_cozyla)
    assert fake_cozyla.titles(scenario.cozyla_list, done=True) == [
        "Refill the vacuum's clean water"
    ]


async def test_sorted_before_its_nudge_it_never_reaches_the_wall(
    scenario: Scenario, robot: FakeRoborock, fake_cozyla: FakeCozyla
) -> None:
    await seen(scenario, robot, "trapped")
    robot.set_status(ROBOT, "cleaning")
    clock.advance(timedelta(minutes=2))
    await scenario.run_periodic("devices.vacuum")
    clock.advance(timedelta(minutes=10))
    assert await on_wall(scenario, fake_cozyla) == []


async def test_a_worn_part_goes_on_the_wall_too(
    scenario: Scenario, robot: FakeRoborock, fake_cozyla: FakeCozyla
) -> None:
    robot.set_parts(ROBOT, filter_work_time=530_000)
    for _ in range(3):  # parts are read every few hours
        clock.advance(timedelta(hours=6))
        await scenario.run_periodic("devices.vacuum")
    assert await on_wall(scenario, fake_cozyla) == ["Replace the vacuum's filter"]


async def test_a_routine_item_about_it_is_checked_off_when_its_sorted(
    scenario: Scenario, robot: FakeRoborock, fake_cozyla: FakeCozyla
) -> None:
    """F25a (Michael, 2026-11-03): the chore moved to him, then into his routine (F23e), so no
    task is left; the robot showing it sorted checks the item off, as the dishwasher does."""
    refill = fake_cozyla.add_routine("m-husband", "Refill vacuum water", "Evening")
    chore = fake_cozyla.add_routine("m-husband", "Vacuum upstairs bedroom", "Evening")
    tired(scenario)
    await seen(scenario, robot, "clean_water_empty")
    await scenario.advance(minutes=5)
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task_id = scenario.app.db.scalar("SELECT id FROM tasks")
    await board.cancel(task_id, scenario.member("Husband"))  # it's the routine item now
    await seen(scenario, robot, "docked")  # refilled, and cleared in the app
    assert scenario.inbox("Husband")[-1] == (
        "The vacuum's dock has clean water again: check off Refill vacuum water on the wall\n"
        "Go ahead, or not now?"
    )
    await scenario.tap("Husband", "Go ahead")
    day = clock.now().date().isoformat()
    assert fake_cozyla.routine_ticks == {(refill, day)}
    assert (chore, day) not in fake_cozyla.routine_ticks


async def test_with_the_rule_on_a_routine_item_is_ticked_without_asking(
    scenario: Scenario, robot: FakeRoborock, fake_cozyla: FakeCozyla
) -> None:
    routine = fake_cozyla.add_routine("m-husband", "Empty the robot's dirty water", "Morning")
    scenario.app.services.autonomy.grant_tier2(
        DONE_CATEGORY, via_rule_id=1, by=scenario.member("Erin")
    )
    await seen(scenario, robot, "dirty_water_full")
    await seen(scenario, robot, "docked")  # sorted before anyone was asked
    assert fake_cozyla.routine_ticks == {(routine, clock.now().date().isoformat())}
    assert scenario.inbox("Husband") == []


async def test_a_chore_made_by_hand_about_it_is_checked_off_when_its_sorted(
    scenario: Scenario, robot: FakeRoborock, fake_cozyla: FakeCozyla
) -> None:
    """Michael, 2026-11-07: the robot's chore went into his routine for that day only, so
    he made his own "Refill the vacuum's clean water" chore that evening. The next morning
    the robot showed the tank refilled, but that chore stayed open: only the problem's own
    task and today's routine items were checked off."""
    husband = scenario.member("Husband")
    tired(scenario)
    await seen(scenario, robot, "clean_water_empty")
    await scenario.advance(minutes=5)
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    robots = scenario.app.db.scalar("SELECT id FROM tasks")
    await board.cancel(robots, husband)  # into his routine, just for today
    own = await board.create(
        husband, "Refill the vacuum's clean water", "physical", 1, assignee=husband, nudge=False
    )
    other = await board.create(
        husband, "Vacuum upstairs bedroom", "physical", 2, assignee=husband, nudge=False
    )
    clock.advance(timedelta(hours=3))  # later that day
    await seen(scenario, robot, "docked")  # refilled, and cleared in the app
    assert scenario.inbox("Husband")[-1] == (
        "The vacuum's dock has clean water again: mark Refill the vacuum's clean water done\n"
        "Go ahead, or not now?"
    )
    await scenario.tap("Husband", "Go ahead")
    assert board.get(own.id).status == "done"
    assert board.get(other.id).status == "open"


async def test_with_the_rule_on_a_chore_made_by_hand_is_done_without_asking(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    scenario.app.services.autonomy.grant_tier2(
        DONE_CATEGORY, via_rule_id=1, by=scenario.member("Erin")
    )
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    own = await board.create(
        erin, "Empty the robot's dirty water", "physical", 1, assignee=erin, nudge=False
    )
    await seen(scenario, robot, "dirty_water_full")
    await seen(scenario, robot, "docked")
    assert board.get(own.id).status == "done"
    robots = [t for t in tasks(scenario) if t[0] == "Empty the vacuum's dirty water"]
    assert [t[1] for t in robots] == ["cancelled"]  # its own task, sorted before anyone was asked


async def test_stopping_themi_closes_the_vacuum_session(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    """Left open, the library's MQTT session kept a restart from ever finishing (13 Nov)."""
    from themi.runtime import close_all

    assert robot.sessions and not robot.sessions[-1].closed
    await close_all(scenario.app.services.closers)
    assert robot.sessions[-1].closed


# ----- F58d (bug #250): saying it's fixed clears the alert, so the chore ticks off ---------

DOCK_JAM = (
    "The vacuum needs a hand: the dock's cleaning brush is jammed. Tap Fixed it once it's "
    "clear, and Themi clears the alert."
)


async def jammed_dock(scenario: Scenario, robot: FakeRoborock) -> None:
    """The dock's cleaning brush jams (code 42), with the robot on its dock, as on 22 Nov."""
    tired(scenario)
    await seen(scenario, robot, "docked", dock_error_status=42)
    assert tasks(scenario)[0][0] == "Unjam the vacuum"
    assert await scenario.advance(minutes=5) == [DOCK_JAM]
    assert scenario.last_buttons("Husband") == ["Fixed it", "Later"]


async def test_fixed_it_clears_the_docks_alert_with_no_second_card(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    await jammed_dock(scenario, robot)
    await scenario.tap("Husband", "Fixed it")
    assert robot.resolved == [(ROBOT, 42)]
    assert tasks(scenario)[0][1] == "done"
    (problem,) = scenario.app.db.query("SELECT status FROM vacuum_problems")
    assert problem["status"] == "done"
    assert scenario.inbox("Husband")[-1] == (
        "Cleared the vacuum's alert, since Unjam the vacuum is done."
    )
    assert not any("Go ahead" in text for text in scenario.inbox("Husband"))
    assert scenario.app.db.query("SELECT 1 FROM pending_actions WHERE status = 'pending'") == []


async def test_an_unreachable_vacuum_still_marks_it_done_and_says_the_alert_is_showing(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    await jammed_dock(scenario, robot)
    robot.offline(ROBOT)
    await scenario.tap("Husband", "Fixed it")
    assert tasks(scenario)[0][1] == "done"
    assert robot.resolved == []
    assert scenario.inbox("Husband")[-1] == (
        "Unjam the vacuum is done, but the vacuum couldn't be reached, so its alert is still "
        "showing. Clear it in the Roborock app."
    )


async def test_ticked_on_the_wall_or_said_in_chat_clears_it_too(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    await jammed_dock(scenario, robot)
    (task,) = scenario.app.db.query("SELECT id FROM tasks")
    board = scenario.app.services.get(keys.taskboard)
    await board.complete(task["id"], scenario.member("Husband"), ticked_on="the wall")
    await scenario.app.outbox.flush()
    assert robot.resolved == [(ROBOT, 42)]
    assert "Cleared the vacuum's alert, since Unjam the vacuum is done." in (
        scenario.inbox("Husband")
    )


async def test_a_robot_off_its_dock_still_gets_the_send_home_card(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    await seen(scenario, robot, "main_brush_jammed")
    await scenario.advance(minutes=5)
    await scenario.tap("Husband", "Fixed it")
    assert robot.resolved == []  # waits for the yes: it'd be sent home too
    assert scenario.inbox("Husband")[-1].endswith("Go ahead, or not now?")


async def test_not_back_on_its_dock_keeps_done(scenario: Scenario, robot: FakeRoborock) -> None:
    tired(scenario)
    await seen(scenario, robot, "battery_flat_away")
    await scenario.advance(minutes=30)
    assert scenario.last_buttons("Husband") == ["Done", "Later"]


async def test_asked_about_it_says_the_alert_stays_until_cleared(
    scenario: Scenario, robot: FakeRoborock
) -> None:
    tired(scenario)
    await seen(scenario, robot, "docked", dock_error_status=42)
    said = await ask(scenario, "Is the vacuum still jammed?", "vacuum")
    assert "The alert stays on the robot until it's cleared; once it's fixed, say so" in said
