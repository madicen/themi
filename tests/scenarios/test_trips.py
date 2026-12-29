"""VA1-VA9: trips and vacation mode, from chat to coming home."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from tests.fakes.catgenie import FakeCatGenie
from tests.scenarios.harness import Scenario
from tests.scenarios.test_litter_box import litter_box  # noqa: F401
from tests.scenarios.test_litter_box import seen as box_seen
from tests.scenarios.test_vacuum import robot  # noqa: F401
from themi import clock
from themi.channels.outbox import Priority
from themi.standard.day_summary import DaySummaryPreferences
from themi_home import keys
from themi_home.trip_food import TripFood
from themi_home.trip_home import TripHome
from themi_home.trips import Trip, Trips


def trips(scenario: Scenario) -> Trips:
    found = scenario.app.services.maybe(keys.trips)
    assert found is not None
    return found


def result(scenario: Scenario) -> str:
    """The last tool call's result, as the model saw it."""
    message = scenario.primary.requests[-1].messages[-1]
    return "\n".join(str(getattr(part, "content", part)) for part in message.content)


def plan(**args: Any) -> dict[str, Any]:
    return {
        "leaves": args.get("leaves", ""),
        "back": args.get("back", ""),
        "going": args.get("going", []),
        "destination": args.get("destination", ""),
        "getting_there": args.get("getting_there", ""),
        "leave_at": args.get("leave_at", ""),
        "home_at": args.get("home_at", ""),
        "minder": args.get("minder", ""),
        "sitter": args.get("sitter", ""),
        "animals_away": args.get("animals_away", []),
    }


def change(**args: Any) -> dict[str, Any]:
    return {
        "action": args.get("action", "change"),
        "leaves": args.get("leaves", ""),
        "back": args.get("back", ""),
        "leave_at": args.get("leave_at", ""),
        "home_at": args.get("home_at", ""),
        "going": args.get("going", []),
        "destination": args.get("destination", ""),
        "getting_there": args.get("getting_there", ""),
        "minder": args.get("minder", ""),
        "sitter": args.get("sitter", ""),
        "animals_away": args.get("animals_away", []),
        "animals_home": args.get("animals_home", []),
    }


async def planned(scenario: Scenario, said: str, who: str = "Erin", **args: Any) -> str:
    scenario.primary.queue_tool_call("plan_trip", plan(**args))
    scenario.primary.queue_text("Planned.")
    await scenario.say(who, said)
    return result(scenario)


async def updated(scenario: Scenario, said: str, who: str = "Erin", **args: Any) -> str:
    scenario.primary.queue_tool_call("trip_update", change(**args))
    scenario.primary.queue_text("Done.")
    await scenario.say(who, said)
    return result(scenario)


def the_trip(scenario: Scenario) -> Trip:
    found = trips(scenario).current()
    assert found is not None
    return found


# Wednesday 21 October 2026 is the harness's day; "the 24th to the 27th" is Sat to Tue.


async def test_away_the_24th_to_the_27th_both_going_the_house_empty(scenario: Scenario) -> None:
    said = await planned(
        scenario, "We're away the 24th to the 27th", leaves="the 24th", back="the 27th"
    )
    trip = the_trip(scenario)
    assert (trip.leaves_on, trip.back_on) == (date(2026, 10, 24), date(2026, 10, 27))
    assert trip.empty_house and len(trip.going) == 2
    assert "Saturday 24 Oct to Tuesday 27 Oct, 3 nights" in said
    assert "Nobody's home while you're away" in said


async def test_back_wednesday_instead_is_the_wednesday_after_they_leave(scenario: Scenario) -> None:
    """EV: on the harness's Wednesday, "back Wednesday instead" for a Saturday trip is the 28th."""
    await planned(scenario, "We're away the 24th to the 27th", leaves="the 24th", back="the 27th")
    said = await updated(scenario, "We're coming back Wednesday instead", back="Wednesday")
    assert the_trip(scenario).back_on == date(2026, 10, 28)
    assert "Wednesday 28 Oct" in said


async def test_bug_3_a_pet_sitter_and_only_the_cats_when_the_trip_is_planned(
    scenario: Scenario,
) -> None:
    """Dev report #3: "with a pet sitter. Only the cats need caring for" was saved as someone
    checking on the house, with no sitter, so the wall had no checklist."""
    said = await planned(
        scenario, "Away till Sunday with a pet sitter. Only the cats need caring for",
        leaves="today", back="sunday", sitter="yes", animals_away=["bird", "dog"],
    )  # fmt: skip
    trip = the_trip(scenario)
    assert trip.sitter and trip.minder == ""
    assert trips(scenario).animals_home(trip) == ["Cat"]
    assert "A pet sitter's coming for the cat." in said


async def test_no_sitter_said_plainly_with_the_house_empty(scenario: Scenario) -> None:
    said = await planned(scenario, "Away till Sunday", leaves="today", back="sunday")
    assert "No pet sitter." in said


# ----- VA2: away mode ----------------------------------------------------------------------


async def away_now(
    scenario: Scenario, back: str = "the 24th", going: list[str] | None = None
) -> Trip:
    """A trip leaving at 10 today (Wednesday), back on `back` at 5 pm; at 10:00 it's begun."""
    await planned(scenario, "We leave at 10 today", leaves="today", back=back, leave_at="10 am",
                  going=going or [])  # fmt: skip
    clock.advance(timedelta(hours=1))
    await scenario.run_periodic("trips.tick")
    trip = the_trip(scenario)
    assert trips(scenario).phase(trip) == "away"
    return trip


async def test_away_the_feeders_low_waits_and_out_comes_through_as_nobody_home(
    scenario: Scenario, fake_tuya: Any
) -> None:
    from tests.fakes.tuya import ACCESS_ID, SECRET
    from tests.scenarios.test_feeders import FEEDER, OUT, seen

    fake_tuya.add_feeder(FEEDER, "Cat Feeder")
    watcher = scenario.app.services.maybe(keys.tuya)
    assert watcher is not None
    await watcher.link(scenario.member("Erin"), ACCESS_ID, SECRET, "us")
    await scenario.run_periodic("devices.feeders")
    await away_now(scenario)
    seen_e, seen_h = len(scenario.inbox("Erin")), len(scenario.inbox("Husband"))

    def since() -> list[str]:
        return scenario.inbox("Erin")[seen_e:] + scenario.inbox("Husband")[seen_h:]

    await seen(scenario, fake_tuya, FEEDER, "standard_low")
    assert await scenario.advance(minutes=30) == []  # low waits for them
    assert since() == []
    await seen(scenario, fake_tuya, FEEDER, "standard_empty")  # a missed meal: at once
    nobody = " Nobody's home right now: is there anyone nearby who could look?"
    assert since() == [OUT + nobody]


async def test_the_pause_and_the_away_state_last_until_they_are_home(scenario: Scenario) -> None:
    trip = await away_now(scenario)
    erin = scenario.member("Erin")
    from themi.channels.pauses import PauseBook

    pauses = PauseBook(scenario.app.db)
    assert [p.topic for p in pauses.active(erin)] == ["trip"]
    assert pauses.active(erin)[0].until == trips(scenario).home(trip)
    states = scenario.app.db.query("SELECT * FROM energy_states WHERE member_id = ?", (erin.id,))
    assert [(s["kind"], s["ended_at"]) for s in states] == [("away", None)]
    await updated(scenario, "We're back!", action="back_now")
    assert pauses.active(erin) == []
    states = scenario.app.db.query("SELECT * FROM energy_states WHERE member_id = ?", (erin.id,))
    assert states[0]["ended_at"] is not None


async def test_held_nudges_still_open_become_lines_and_check_ins_are_dropped(
    scenario: Scenario,
) -> None:
    trip = await away_now(scenario)
    erin = scenario.member("Erin")
    outbox = scenario.app.outbox
    await outbox.send(
        erin, "The washer's done. Into the dryer?", priority=Priority.NORMAL, kind="laundry"
    )
    await outbox.send(erin, "Did you stretch today?", priority=Priority.NORMAL, kind="habit")
    await outbox.send(erin, "A note from work.", priority=Priority.NORMAL, kind="email")
    await scenario.advance(minutes=30)
    assert scenario.inbox("Erin")[-1] == "A note from work."  # not a home kind: it went
    assert "Into the dryer" not in " ".join(scenario.inbox("Erin"))
    await updated(scenario, "We're back!", action="back_now")
    away = scenario.app.services.maybe(keys.trips)
    assert away is not None
    lines = scenario.app.db.query("SELECT line FROM trip_held WHERE trip_id = ?", (trip.id,))
    assert [r["line"] for r in lines] == ["The washer's done."]
    assert outbox.queued(erin.id) == []  # nothing left to flood in


async def test_a_weekly_chore_due_during_the_trip_moves_to_the_second_day_back(
    scenario: Scenario,
) -> None:
    from themi.standard.repeat import Repeat

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    mop = await board.create(erin, "Mop the kitchen", "physical", 2, nudge=False, assignee=erin)
    mop = await board.set_schedule(mop.id, erin, repeat=Repeat("weekly", weekdays=(4,)))  # Fri
    call = await board.create(erin, "Call the bank", "call", 1, nudge=False, assignee=erin)
    call = await board.set_schedule(call.id, erin, repeat=Repeat("weekly", weekdays=(4,)))
    assert mop.due_on == date(2026, 10, 23)
    await away_now(scenario)  # back Saturday 24th
    assert board.get(mop.id).due_on == date(2026, 10, 26)  # Monday, the second day back
    assert board.get(call.id).due_on == date(2026, 10, 23)  # a call can be made from anywhere


async def test_with_someone_staying_only_those_going_are_paused_and_chores_stay(
    scenario: Scenario,
) -> None:
    from themi.channels.pauses import PauseBook

    trip = await away_now(scenario, going=["Erin"])
    assert not trip.empty_house
    pauses = PauseBook(scenario.app.db)
    assert [p.topic for p in pauses.active(scenario.member("Erin"))] == ["trip"]
    assert pauses.active(scenario.member("Husband")) == []
    assert not trips(scenario).house_empty()


# ----- VA3: getting ready ------------------------------------------------------------------


def ready(scenario: Scenario) -> Any:
    found = scenario.app.services.maybe(keys.trip_ready)
    assert found is not None
    return found


def jobs(scenario: Scenario) -> list[tuple[str, str, str]]:
    """The trip's house jobs: title, due day, status."""
    trip = the_trip(scenario)
    return [(t.title, f"{t.due_on:%a}", t.status) for t in ready(scenario).tasks(trip)]


async def test_getting_ready_makes_the_house_jobs_as_tasks_counted_back_from_leaving(
    scenario: Scenario,
) -> None:
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    assert jobs(scenario) == [
        ("Fill all the feeders", "Fri", "open"),
        ("Prep food for the trip", "Fri", "open"),
        ("Run the dishwasher", "Sat", "open"),
        ("Take out the trash and recycling", "Sat", "open"),
        ("Lock up: doors, windows, garage", "Sat", "open"),
    ]  # no litter box or fridge list here; no sitter; the oven is Themi's to check


async def test_a_trip_further_off_waits_for_getting_ready_and_a_late_one_is_due_today(
    scenario: Scenario,
) -> None:
    await planned(scenario, "We're away the 30th to the 2nd", leaves="the 30th", back="nov 2")
    assert ready(scenario).tasks(the_trip(scenario)) == []
    said = result(scenario)
    assert "readiness list starts 3 days before" not in said  # that's show_trip's
    clock.advance(timedelta(days=6))  # Tuesday 27th: 3 days before
    await scenario.run_periodic("trips.tick")
    assert jobs(scenario)[0] == ("Fill all the feeders", "Thu", "open")
    await updated(scenario, "Actually we leave tomorrow", leaves="tomorrow")
    assert {due for _, due, _ in jobs(scenario)} == {"Tue", "Wed"}  # squeezed, never past


async def test_someone_staying_home_no_feeders_job_and_a_cancel_takes_them_away(
    scenario: Scenario,
) -> None:
    await planned(scenario, "I'm away Saturday", leaves="saturday", back="sunday", going=["me"])
    assert "Fill all the feeders" not in [t for t, _, _ in jobs(scenario)]
    await updated(scenario, "We're not going", action="cancel")
    rows = scenario.app.db.query("SELECT status FROM tasks")
    assert {r["status"] for r in rows} == {"cancelled"}


async def test_packing_lists_each_their_own_and_suggestions_wait_for_a_yes(
    scenario: Scenario,
) -> None:
    await planned(
        scenario, "Glamping in La Honda Saturday to Tuesday", leaves="saturday", back="tuesday",
        destination="La Honda glamping", getting_there="drive",
    )  # fmt: skip
    lists = scenario.app.services.maybe(keys.lists)
    assert lists is not None
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    mine = [nl for nl in lists.visible(erin) if nl.name.startswith("Packing")]
    assert [nl.name for nl in mine] == ["Packing for the La Honda glamping trip"]
    assert mine[0].owner_id == erin.id
    assert [i.name for i in mine[0].items] == [
        "Clothes for 4 days",
        "Sleepwear and toiletries",
        "Phone and charger",
        "Headphones",
    ]
    theirs = [nl for nl in lists.visible(husband) if nl.name.startswith("Packing")]
    assert len(theirs) == 1 and theirs[0].id != mine[0].id
    staged = scenario.app.db.query("SELECT * FROM pending_actions WHERE category = 'list_add'")
    assert len(staged) == 2
    assert "Warm layers for cold nights" in staged[0]["summary"]
    assert "Snacks and water for the drive" in staged[0]["summary"]


async def test_the_morning_line_counts_and_says_todays_jobs(scenario: Scenario) -> None:
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    erin = scenario.member("Erin")
    found = trips(scenario).morning_line(erin, date(2026, 10, 21))
    assert found == "The trip on Saturday: 0 of 5 ready."
    friday = trips(scenario).morning_line(erin, date(2026, 10, 23))
    assert friday is not None
    assert friday.startswith("The trip is tomorrow: 0 of 5 ready. Today: fill all the feeders (")
    from themi.standard.morning import MorningMessage

    morning = scenario.app.services.maybe(MorningMessage)
    assert morning is not None
    assert morning.text(erin, date(2026, 10, 21)).endswith("\nThe trip on Saturday: 0 of 5 ready.")


# ----- VA4: will it last -------------------------------------------------------------------


async def test_sani_solution_that_wont_last_makes_the_cartridge_job_with_its_day(
    scenario: Scenario,
    litter_box: FakeCatGenie,  # noqa: F811
) -> None:
    await box_seen(scenario, litter_box, sani=9)
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    titles = [t for t, _, _ in jobs(scenario)]
    assert "Change the sani-solution cartridge" in titles
    task = next(t for t in ready(scenario).tasks(the_trip(scenario)) if "sani" in t.title)
    assert f"{task.due_on:%a}" == "Thu"
    assert ready(scenario)._detail(task) == (
        "The CatGenie: about 9 cleans left at 3 a day (a guess), so it would run out Saturday."
    )
    await box_seen(scenario, litter_box, sani=60)  # a new cartridge
    await scenario.run_periodic("trips.tick")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    assert board.get(task.id).status == "done"


async def test_plenty_of_sani_solution_no_cartridge_job(
    scenario: Scenario,
    litter_box: FakeCatGenie,  # noqa: F811
) -> None:
    await box_seen(scenario, litter_box, sani=60)
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    assert "Change the sani-solution cartridge" not in [t for t, _, _ in jobs(scenario)]


async def test_a_week_of_feeder_levels_gives_a_sure_rate(
    scenario: Scenario, fake_tuya: Any
) -> None:
    from tests.fakes.tuya import ACCESS_ID, SECRET, payload
    from tests.scenarios.test_feeders import FEEDER

    fake_tuya.add_feeder(FEEDER, "Cat Feeder")
    watcher = scenario.app.services.maybe(keys.tuya)
    assert watcher is not None
    await watcher.link(scenario.member("Erin"), ACCESS_ID, SECRET, "us")
    for level in (90, 80, 70, 60, 50, 40, 30, 20):
        status = payload("standard_low")
        next(p for p in status if p["code"] == "surplus_grain")["value"] = level
        fake_tuya.statuses[FEEDER] = status
        await scenario.run_periodic("devices.feeders")
        await scenario.run_periodic("feeders.snapshot")
        await scenario.run_periodic("feeders.snapshot")  # once a day, the first one stays
        clock.advance(timedelta(days=1))
    feeders = scenario.app.services.maybe(keys.feeders)
    assert feeders is not None
    [food] = feeders.supplies()
    assert (food.device, food.left, food.per_day, food.sure) == ("the cat feeder", 20, 10, True)
    rows = scenario.app.db.query("SELECT level FROM feeder_levels ORDER BY day")
    assert [r["level"] for r in rows] == [90, 80, 70, 60, 50, 40, 30, 20]


# ----- VA5: the leaving check --------------------------------------------------------------


async def leaving_day(scenario: Scenario) -> list[str]:
    """Saturday 24th, 9 am (no leaving time): the check goes out. Returns what Erin got."""
    seen_e = len(scenario.inbox("Erin"))
    clock.advance(datetime(2026, 10, 24, 9, 0, tzinfo=clock.now().tzinfo) - clock.now())
    await scenario.run_periodic("trips.tick")
    await scenario.app.outbox.flush()
    return [t for t in scenario.inbox("Erin")[seen_e:] if t.startswith("Leaving")]


async def test_the_leaving_check_once_to_each_going_with_whats_open(scenario: Scenario) -> None:
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    clock.advance(timedelta(days=2, hours=14))  # Friday 11 pm: not yet
    await scenario.run_periodic("trips.tick")
    assert not [t for t in scenario.inbox("Erin") if t.startswith("Leaving")]
    [check] = await leaving_day(scenario)
    assert check.startswith("Leaving today.")
    assert "Still open: fill all the feeders (" in check
    assert "lock up: doors, windows, garage (" in check
    assert [t for t in scenario.inbox("Husband") if t.startswith("Leaving today.")]
    await scenario.run_periodic("trips.tick")
    await scenario.app.outbox.flush()
    assert len([t for t in scenario.inbox("Erin") if t.startswith("Leaving")]) == 1


async def test_the_oven_left_on_is_said_with_a_button_that_turns_it_off(
    scenario: Scenario, kitchen: Any
) -> None:
    from themi_home.connectors.smarthq import LOWER
    from themi_home.connectors.smarthq import events as ov

    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    kitchen.start_by_hand(LOWER, ov.BAKE, 350)
    await scenario.run_periodic("devices.oven")
    [check] = await leaving_day(scenario)
    assert "- Lower oven: on." in check and "- Upper oven: off." in check
    assert "Turn the lower oven off" in scenario.last_buttons("Erin")
    await scenario.tap("Erin", "Turn the lower oven off")
    assert kitchen.state(LOWER) == ov.STATE_OFF


async def test_full_feeders_tick_their_own_job_uncredited(
    scenario: Scenario, fake_tuya: Any
) -> None:
    from tests.fakes.tuya import ACCESS_ID, SECRET, payload
    from tests.scenarios.test_feeders import FEEDER

    fake_tuya.add_feeder(FEEDER, "Cat Feeder")
    watcher = scenario.app.services.maybe(keys.tuya)
    assert watcher is not None
    await watcher.link(scenario.member("Erin"), ACCESS_ID, SECRET, "us")
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    assert jobs(scenario)[0] == ("Fill all the feeders", "Fri", "open")
    status = payload("standard_low")
    next(p for p in status if p["code"] == "surplus_grain")["value"] = 95
    fake_tuya.statuses[FEEDER] = status
    await scenario.run_periodic("devices.feeders")
    await scenario.run_periodic("trips.tick")
    assert jobs(scenario)[0] == ("Fill all the feeders", "Fri", "done")
    [check] = await leaving_day(scenario)
    assert "- The cat feeder: about 95% left." in check
    assert "Done: fill all the feeders." in check


# ----- VA6: food ---------------------------------------------------------------------------


async def test_fridge_food_best_by_while_away_makes_the_job_naming_it(scenario: Scenario) -> None:
    leftovers = scenario.app.services.get(keys.leftovers)
    erin = scenario.member("Erin")
    leftovers.add(erin, "the lasagna", best_by=date(2026, 10, 25))  # Sunday: while away
    leftovers.add(erin, "soup", best_by=date(2026, 10, 28))  # Wednesday: they're back
    freezer = next(p for p in leftovers.places() if p.kind == "freezer")
    leftovers.add(erin, "dumplings", place=freezer, best_by=date(2026, 10, 25))
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    task = next(t for t in ready(scenario).tasks(the_trip(scenario)) if "fridge" in t.title)
    assert (task.title, f"{task.due_on:%a}") == (
        "Eat, freeze or toss fridge food best by during the trip",
        "Thu",
    )
    assert ready(scenario)._detail(task) == "Best by while you're away: lasagna (Sunday)."


async def test_no_fridge_food_while_away_no_job(scenario: Scenario) -> None:
    leftovers = scenario.app.services.get(keys.leftovers)
    leftovers.add(scenario.member("Erin"), "soup", best_by=date(2026, 10, 28))
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    assert not [t for t, _, _ in jobs(scenario) if "fridge" in t]


async def test_perishables_on_the_list_are_asked_about_once_not_taken_off(
    scenario: Scenario,
) -> None:
    from themi.autonomy import Decision

    groceries = scenario.app.services.get(keys.groceries)
    groceries.add(["milk", "strawberries", "paper towels"], by=scenario.member("Erin"))
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")

    def asks() -> list[dict[str, Any]]:
        return scenario.app.db.query(
            "SELECT * FROM pending_actions WHERE category = 'trip_groceries_off'"
        )

    await scenario.run_periodic("trips.tick")
    assert asks() == []  # Wednesday: too soon
    clock.advance(timedelta(days=2))  # Friday, the day before
    await scenario.run_periodic("trips.tick")
    await scenario.run_periodic("trips.tick")
    [ask] = asks()
    assert ask["summary"] == "Take milk and strawberries off the grocery list while you're away"
    assert {i.name for i in groceries.needed()} == {"milk", "strawberries", "paper towels"}
    await scenario.app.services.autonomy.resolve(
        ask["id"], Decision.APPROVE, by=scenario.member("Erin")
    )
    assert {i.name for i in groceries.needed()} == {"paper towels"}
    food = scenario.app.services.get(TripFood)
    assert food.taken_off(the_trip(scenario)) == ["milk", "strawberries"]


# ----- VA7: coming home --------------------------------------------------------------------


async def at(scenario: Scenario, day: int, hour: int, minute: int = 0) -> None:
    """To that October day and time, and a tick."""
    clock.advance(datetime(2026, 10, day, hour, minute, tzinfo=clock.now().tzinfo) - clock.now())
    await scenario.run_periodic("trips.tick")
    await scenario.app.outbox.flush()


def staged(scenario: Scenario, category: str) -> list[dict[str, Any]]:
    return scenario.app.db.query(
        "SELECT * FROM pending_actions WHERE category = ? ORDER BY id", (category,)
    )


async def approve(scenario: Scenario, action: dict[str, Any]) -> None:
    from themi.autonomy import Decision

    await scenario.app.services.autonomy.resolve(
        action["id"], Decision.APPROVE, by=scenario.member("Erin")
    )


async def test_the_vacuum_runs_each_day_while_empty_and_before_home(
    scenario: Scenario,
    robot: Any,  # noqa: F811
) -> None:
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    [ask] = staged(scenario, "trip_vacuum")
    assert ask["summary"] == "Run the vacuum each day while you're away (the trip)"
    await approve(scenario, ask)
    await at(scenario, 24, 11)  # Saturday, before they leave at noon
    assert robot.cleans == []
    await at(scenario, 24, 12, 10)  # gone: Saturday's run
    await at(scenario, 24, 15)
    assert len(robot.cleans) == 1
    await at(scenario, 25, 11)
    await at(scenario, 26, 11)
    await at(scenario, 27, 11)  # Tuesday, home at 5: no daily run
    assert len(robot.cleans) == 3
    await at(scenario, 27, 14)  # three hours before home
    assert len(robot.cleans) == 4


async def test_no_vacuum_with_someone_home(scenario: Scenario, robot: Any) -> None:  # noqa: F811
    await planned(scenario, "I'm away Saturday", leaves="saturday", back="tuesday", going=["me"])
    assert staged(scenario, "trip_vacuum") == []


async def test_a_vacuum_that_cant_start_is_a_line_in_the_welcome_home(
    scenario: Scenario,
    robot: Any,  # noqa: F811
) -> None:
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    await approve(scenario, staged(scenario, "trip_vacuum")[0])
    robot.start_fails = "the robot is offline"
    await at(scenario, 25, 11)
    robot.start_fails = ""
    await at(scenario, 27, 17)
    welcome = next(t for t in scenario.inbox("Erin") if t.startswith("Welcome home."))
    assert "- The vacuum couldn't start on Sunday" in welcome


async def test_the_order_home_offered_the_day_before_with_what_came_off(scenario: Scenario) -> None:
    groceries = scenario.app.services.get(keys.groceries)
    groceries.add(["milk", "paper towels"], by=scenario.member("Erin"))
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    await at(scenario, 23, 9)
    [ask] = staged(scenario, "trip_groceries_off")
    await approve(scenario, ask)
    await at(scenario, 25, 9)  # Sunday: too soon
    assert staged(scenario, "safeway_cart") == []
    await at(scenario, 26, 9)  # Monday, the day before
    await at(scenario, 26, 10)
    [order] = staged(scenario, "safeway_cart")
    assert order["summary"] == "Paper towels and milk for the Safeway cart, for coming home"


async def test_welcome_home_with_held_lines_and_the_landing_day(scenario: Scenario) -> None:
    board = scenario.app.services.get(keys.taskboard)
    erin = scenario.member("Erin")
    errand = await board.create(erin, "Return the library books", "errand", 1,
                                date(2026, 10, 25), nudge=False, assignee=erin)  # fmt: skip
    urgent = await board.create(erin, "Renew the registration", "errand", 1, date(2026, 10, 25),
                                nudge=False, assignee=erin, importance="high")  # fmt: skip
    trip = await away_now(scenario)  # back Saturday 24th at 5
    outbox = scenario.app.outbox
    await outbox.send(
        erin, "The washer's done. Into the dryer?", priority=Priority.NORMAL, kind="laundry"
    )
    await outbox.send(erin, "Did you stretch today?", priority=Priority.NORMAL, kind="habit")
    await at(scenario, 24, 17)
    [welcome] = [t for t in scenario.inbox("Erin") if t.startswith("Welcome home.")]
    assert welcome == (
        "Welcome home.\nWhile you were away:\n- The washer's done.\n"
        "Tomorrow: unpack and trip laundry, for whoever has room. "
        "1 other thing moved to Monday."
    )
    assert [t for t in scenario.inbox("Husband") if t.startswith("Welcome home.")]
    assert board.get(errand.id).due_on == date(2026, 10, 26)
    assert board.get(urgent.id).due_on == date(2026, 10, 25)
    landing = scenario.app.db.query(
        "SELECT t.title, t.due_on FROM trip_items i JOIN tasks t ON t.id = i.task_id "
        "WHERE i.trip_id = ? AND i.key LIKE 'landing-%' ORDER BY i.rowid",
        (trip.id,),
    )
    assert [(r["title"], r["due_on"]) for r in landing] == [
        ("Unpack", "2026-10-25"),
        ("Trip laundry", "2026-10-25"),
    ]


async def test_leaving_and_coming_home_days_are_travel_loads(scenario: Scenario) -> None:
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    home = scenario.app.services.get(TripHome)
    erin = scenario.member("Erin")
    tz = clock.now().tzinfo
    loads = home.loads(erin, datetime(2026, 10, 21, tzinfo=tz), datetime(2026, 10, 31, tzinfo=tz))
    assert [(f"{x.start:%a}", x.why) for x in loads] == [
        ("Sat", "leaving on a trip"),
        ("Tue", "coming home"),
    ]


# ----- VA8: the calendar, the weather ------------------------------------------------------


def all_day_event(scenario: Scenario, name: str, title: str, location: str,
                  first: date, last: date, event_id: str = "ev-trip") -> None:  # fmt: skip
    """An all-day event on their calendar, as the calendar sync keeps it."""
    from themi.accounts import SYSTEM
    from themi.localtime import to_utc_iso
    from themi.storage.secrets import Secret

    member = scenario.member(name)
    db = scenario.app.db
    account = db.scalar("SELECT id FROM linked_accounts WHERE member_id = ?", (member.id,))
    if account is None:
        account = scenario.app.store.add_linked_account(
            SYSTEM, member.id, "google", f"{name.lower()}@home.test", Secret("refresh")
        ).id
    tz = clock.now().tzinfo
    start = datetime(first.year, first.month, first.day, tzinfo=tz)
    end = datetime(last.year, last.month, last.day, tzinfo=tz) + timedelta(days=1)
    db.execute(
        "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, title, "
        "location, starts_at, ends_at, all_day, fetched_at) VALUES (?, ?, 'primary', ?, ?, ?, "
        "?, ?, 1, ?)",
        (member.id, account, event_id, title, location, to_utc_iso(start), to_utc_iso(end),
         to_utc_iso(clock.now())),
    )  # fmt: skip


async def test_an_all_day_event_somewhere_is_offered_once_as_a_trip(
    scenario: Scenario, fake_gcal: Any
) -> None:
    first, last = date(2026, 11, 5), date(2026, 11, 8)
    all_day_event(scenario, "Erin", "Glamping", "La Honda, CA", first, last)
    all_day_event(scenario, "Husband", "Glamping", "La Honda, CA", first, last, "ev-2")
    all_day_event(scenario, "Erin", "Wedding", "Napa, CA", date(2026, 11, 14), date(2026, 11, 14))
    assert await scenario.run_periodic("trips.calendar") == 1
    await scenario.app.outbox.flush()
    offers = [t for n in ("Erin", "Husband") for t in scenario.inbox(n) if "Make it a trip" in t]
    assert offers == [
        '"Glamping" at La Honda, CA is on your calendar, Thursday 5 Nov to Sunday 8 Nov. '
        "Make it a trip, so I can help get the house ready?"
    ]
    assert await scenario.run_periodic("trips.calendar") == 0  # once per event
    await scenario.tap("Erin", "Make it a trip")
    trip = the_trip(scenario)
    assert (trip.name, trip.destination, trip.leaves_on, trip.back_on) == (
        "Glamping",
        "La Honda, CA",
        first,
        last,
    )
    assert len(trip.going) == 2
    assert await scenario.run_periodic("trips.calendar") == 0


async def test_away_the_morning_weather_is_the_destinations_and_home_is_one_line(
    scenario: Scenario, fake_weather: Any, fake_travel: Any
) -> None:
    from themi.standard.morning import MorningMessage

    scenario.app.db.execute(
        "INSERT INTO family_home (id, address, lat, lon, set_at) VALUES (1, ?, ?, ?, ?)",
        ("12 Main St", 37.70, -122.40, "2026-10-01T00:00:00+00:00"),
    )
    fake_travel.place("La Honda, CA", 37.32, -122.27)
    fake_weather.day(0, high=58, low=47)
    fake_weather.day(1, high=60, low=45)
    fake_weather.span(1, 14, 18, chance=80, rain=0.1, code=61)  # Thursday afternoon
    await planned(scenario, "We're in La Honda till Saturday", leaves="today", back="the 24th",
                  leave_at="10 am", destination="La Honda, CA")  # fmt: skip
    clock.advance(timedelta(hours=1))
    await scenario.run_periodic("trips.tick")
    morning = scenario.app.services.get(MorningMessage)
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(
        erin, erin.id, DaySummaryPreferences, morning_summary="07:15"
    )
    clock.advance(timedelta(hours=21))  # Thursday, 8 am
    text = morning.text(erin, date(2026, 10, 22))
    assert "\nIn La Honda: rain likely from about 2 pm" in text
    assert text.endswith("\nAll quiet at home.")
    await scenario.app.outbox.send(
        erin, "The washer's done.", priority=Priority.NORMAL, kind="laundry"
    )
    assert morning.text(erin, date(2026, 10, 22)).endswith(
        "\nAt home: 1 thing waiting for when you're back."
    )


async def test_packing_for_the_weather_once_the_forecast_reaches_the_trip(
    scenario: Scenario, fake_weather: Any, fake_travel: Any
) -> None:
    fake_travel.place("Tahoe, CA", 39.09, -120.03)
    for day in range(7):
        fake_weather.day(day, high=48, low=28)
    await planned(scenario, "Tahoe Saturday to Tuesday", leaves="saturday", back="tuesday",
                  destination="Tahoe, CA")  # fmt: skip
    await scenario.run_periodic("trips.tick")
    asks = scenario.app.db.query(
        "SELECT summary FROM pending_actions WHERE category = 'list_add' ORDER BY id"
    )
    assert [a["summary"] for a in asks][-2:] == [
        "Warm layers for cold nights for Packing for the Tahoe trip"
    ] * 2
    await scenario.run_periodic("trips.tick")
    assert len(scenario.app.db.query(
        "SELECT 1 FROM pending_actions WHERE category = 'list_add'"
    )) == len(asks)  # fmt: skip
