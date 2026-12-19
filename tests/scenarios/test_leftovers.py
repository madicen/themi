"""FR1: the fridge list from chat: noted, eaten, moved, by place, and on the Modules page."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import frame, task, wall  # noqa: F401
from tests.scenarios.harness import Scenario
from tests.scenarios.test_meals_calls import MEALS
from themi import clock
from themi.energy.model import EnergyModel
from themi.standard.day_summary import DaySummaryPreferences
from themi_home import keys
from themi_home.leftovers import (
    DEFAULT_PLACES,
    Item,
    Leftovers,
    LeftoversPreferences,
    LeftoversSettings,
)
from themi_home.wall_view import WallView


def leftovers(scenario: Scenario) -> Leftovers:
    found = scenario.app.services.maybe(keys.leftovers)
    assert found is not None
    return found


def entry(what: str, **values: Any) -> dict[str, Any]:
    return {
        "what": what,
        "kind": values.get("kind", "leftover"),
        "amount": values.get("amount", ""),
        "servings": values.get("servings", 0),
        "place": values.get("place", ""),
        "ready_on": values.get("ready_on", ""),
        "best_by": values.get("best_by", ""),
        "guessed": values.get("guessed", False),
        "for_me": values.get("for_me", False),
        "source": values.get("source", "said"),
    }


async def noted(scenario: Scenario, said: str, *items: dict[str, Any], who: str = "Erin") -> str:
    scenario.primary.queue_tool_call("add_to_fridge", {"items": list(items)})
    scenario.primary.queue_text("Noted.")
    await scenario.say(who, said)
    return result(scenario)


async def updated(scenario: Scenario, said: str, who: str = "Erin", **args: Any) -> str:
    call = {
        "item": "",
        "action": "eaten",
        "servings_eaten": 0,
        "days": 0,
        "place": "",
        "ready_on": "",
        "best_by": "",
        "new_name": "",
        "just_now": False,
    }
    scenario.primary.queue_tool_call("fridge_update", call | args)
    scenario.primary.queue_text("Done.")
    await scenario.say(who, said)
    return result(scenario)


async def shown(scenario: Scenario, said: str, place: str = "") -> str:
    scenario.primary.queue_tool_call("show_fridge", {"place": place})
    scenario.primary.queue_text("Here's the list.")
    await scenario.say("Erin", said)
    return result(scenario)


def result(scenario: Scenario) -> str:
    """The last tool call's result, as the model saw it."""
    message = scenario.primary.requests[-1].messages[-1]
    return "\n".join(str(getattr(part, "content", part)) for part in message.content)


def only(scenario: Scenario, what: str) -> Item:
    found = [i for i in leftovers(scenario).items() if i.what == what]
    assert len(found) == 1, found
    return found[0]


async def test_the_three_sentences_make_the_plans_three_rows(scenario: Scenario) -> None:
    today = scenario.today()  # a Wednesday
    await noted(
        scenario,
        "We put a serving of ramen in the fridge that we should eat in the next 2 days",
        entry("ramen", servings=1, best_by="in the next 2 days"),
    )
    await noted(
        scenario,
        "There's a half block of tofu in the fridge we should use soon",
        entry("tofu", kind="use_soon", amount="half a block"),
    )
    said = await noted(
        scenario,
        "The avocados in the fridge will be perfect tomorrow",
        entry("avocados", kind="ripening", ready_on="tomorrow"),
    )
    assert "Noted in the kitchen fridge: avocados, ready tomorrow" in said
    ramen, tofu, avocados = (only(scenario, w) for w in ("ramen", "tofu", "avocados"))
    assert (ramen.kind, ramen.servings, ramen.best_by) == ("leftover", 1, today + timedelta(2))
    assert (tofu.kind, tofu.amount) == ("use_soon", "half a block")
    assert (avocados.kind, avocados.ready_on) == ("ripening", today + timedelta(1))
    assert {i.place for i in (ramen, tofu, avocados)} == {"kitchen-fridge"}
    assert {i.added_by for i in (ramen, tofu, avocados)} == {scenario.member("Erin").id}


async def test_some_eaten_then_the_rest_and_tossed_leave_the_list(scenario: Scenario) -> None:
    await noted(scenario, "Two servings of stew in the fridge", entry("stew", servings=2))
    await noted(scenario, "And some salsa", entry("salsa", kind="use_soon"))
    said = await updated(
        scenario, "We had one of the stews", item="stew", action="some_eaten", servings_eaten=1
    )
    assert "stew (1 serving), best by Saturday, a guess: left." in said
    assert "all eaten" in await updated(
        scenario, "Finished the stew", item="the stew", action="some_eaten", servings_eaten=1
    )
    assert "salsa: tossed" in await updated(
        scenario, "Tossed the salsa", item="salsa", action="tossed"
    )
    assert leftovers(scenario).items() == []
    assert "Nothing noted" in await shown(scenario, "What's in the fridge?", "fridge")


async def test_places_by_their_words_and_the_garage_asks(scenario: Scenario) -> None:
    await noted(scenario, "Lasagna in the garage fridge", entry("lasagna", place="garage fridge"))
    await noted(scenario, "Soup in the deep freeze", entry("soup", place="deep freeze"))
    await noted(scenario, "Milk in the fridge", entry("milk", kind="use_soon"))
    said = await noted(
        scenario,
        "Pie and cake in the garage",
        entry("cake", place="garage fridge"),
        entry("pie", place="the garage"),
    )
    assert "Not saved: 'the garage' could be Garage fridge or Garage freezer" in said
    assert [i.what for i in leftovers(scenario).items()] == ["lasagna", "milk", "soup"]

    garage = await shown(scenario, "What's in the garage fridge?", "garage fridge")
    assert "Garage fridge:\n- lasagna" in garage and "milk" not in garage
    every = await shown(scenario, "What's in the fridge?", "the fridge")
    assert "Kitchen fridge:\n- milk" in every and "Garage fridge:\n- lasagna" in every
    assert "soup" not in every  # freezers only when asked
    assert "Kitchen freezer:\n- soup" in await shown(scenario, "What's in the freezer?", "freezer")

    moved = await updated(
        scenario, "Put the milk in the garage fridge", item="milk", action="moved", place="garage"
    )
    assert "could be Garage fridge or Garage freezer" in moved  # a move asks too
    assert only(scenario, "milk").place == "kitchen-fridge"


async def test_a_new_place_and_removing_one(scenario: Scenario) -> None:
    store, erin = scenario.app.store, scenario.member("Erin")
    store.save_household(
        erin,
        LeftoversSettings,
        places=(*DEFAULT_PLACES, "Wine cooler (fridge): wine cooler, the cooler"),
    )
    await noted(scenario, "Brie in the wine cooler", entry("brie", place="wine cooler"))
    assert only(scenario, "brie").place == "wine-cooler"
    store.save_household(erin, LeftoversSettings, places=DEFAULT_PLACES)
    listing = await shown(scenario, "What's in the fridge?")
    assert "Kitchen fridge:\n- brie" in listing  # its place gone: the default's


async def test_the_modules_page_lists_fridge_and_finds_it_by_any_word(scenario: Scenario) -> None:
    async with web_client(scenario) as client:
        await sign_in(scenario, client, "Erin")
        found = (await client.get("/modules", params={"q": "refrigerator"})).text
        page = (await client.get("/modules/leftovers")).text
    assert "Leftovers" in found and "Fridge" in found
    assert "Places" in page and "Garage fridge (fridge)" in page


async def test_ramen_noted_then_asked_about(scenario: Scenario) -> None:
    await noted(
        scenario,
        "we put a serving of ramen in the fridge, eat in the next 2 days",
        entry("ramen", servings=1, best_by="in the next 2 days"),
    )
    listing = await shown(scenario, "what's in the fridge to use up?")
    assert "Kitchen fridge:\n- ramen (1 serving), best by Friday" in listing


# ----- FR2: best-by days, ripening, the freezer and the cheese fridge --------------------

LA = ZoneInfo("America/Los_Angeles")


async def test_next_two_days_late_on_a_monday_is_wednesday(scenario: Scenario) -> None:
    clock.freeze(datetime(2026, 10, 26, 23, 30, tzinfo=LA))  # Monday, 11:30 pm
    await noted(scenario, "Ramen, eat in the next 2 days", entry("ramen", best_by="next 2 days"))
    assert only(scenario, "ramen").best_by == date(2026, 10, 28)  # Wednesday


async def test_next_two_days_across_the_clocks_going_back(scenario: Scenario) -> None:
    clock.freeze(datetime(2026, 10, 31, 23, 30, tzinfo=LA))  # Saturday; Sunday is 25 hours
    await noted(scenario, "Soup, next 2 days", entry("soup", best_by="in the next 2 days"))
    assert only(scenario, "soup").best_by == date(2026, 11, 2)  # Monday


async def test_soon_is_guessed_and_said_back(scenario: Scenario) -> None:
    said = await noted(
        scenario,
        "There's a half block of tofu we should use soon",
        entry("tofu", kind="use_soon", amount="half a block"),
    )
    tofu = only(scenario, "tofu")
    assert (tofu.best_by, tofu.guessed) == (scenario.today() + timedelta(3), True)
    assert "best by Saturday, a guess" in said and "'I'll call it Saturday'" in said
    assert "never as food-safety advice" in said
    picked = await noted(
        scenario,
        "Cut some melon",
        entry("melon", kind="use_soon", best_by="in 2 days", guessed=True),
    )
    assert only(scenario, "melon").guessed and "'I'll call it Friday'" in picked
    given = await noted(scenario, "Pasta, eat by Friday", entry("pasta", best_by="Friday"))
    assert not only(scenario, "pasta").guessed and "a guess" not in given


async def test_avocados_ready_tomorrow_then_another_day(scenario: Scenario) -> None:
    today = scenario.today()
    await noted(
        scenario,
        "The avocados in the fridge will be perfect tomorrow",
        entry("avocados", kind="ripening", ready_on="tomorrow"),
    )
    avocados = only(scenario, "avocados")
    assert (avocados.ready_on, avocados.best_by) == (today + timedelta(1), today + timedelta(3))
    said = await updated(
        scenario, "The avocados need another day", item="avocados", action="not_ready", days=1
    )
    avocados = only(scenario, "avocados")
    assert (avocados.ready_on, avocados.best_by) == (today + timedelta(2), today + timedelta(4))
    assert "ready Friday" in said


async def test_frozen_keeps_its_row_and_goes_quiet(scenario: Scenario) -> None:
    await noted(scenario, "Chili in the fridge", entry("chili", best_by="tomorrow"))
    await updated(
        scenario, "Put the chili in the freezer", item="chili", action="moved", place="freezer"
    )
    chili = only(scenario, "chili")
    assert (chili.place, chili.best_by) == ("kitchen-freezer", scenario.today() + timedelta(90))
    assert "chili" not in await shown(scenario, "What's in the fridge?")
    added = await noted(scenario, "Peas in the freezer", entry("peas", place="freezer"))
    assert "a guess" in added and "I'll call it" not in added  # nothing to say back
    assert only(scenario, "peas").best_by == scenario.today() + timedelta(90)


async def test_a_cheese_in_the_cheese_fridge_gets_its_ready_day_only(scenario: Scenario) -> None:
    said = await noted(
        scenario,
        "The cashew brie in the cheese fridge will be ready in 3 weeks",
        entry("cashew brie", kind="ripening", place="cheese fridge", ready_on="3 weeks"),
    )
    brie = only(scenario, "cashew brie")
    assert (brie.place, brie.ready_on, brie.best_by) == (
        "cheese-fridge",
        scenario.today() + timedelta(21),
        None,
    )
    assert "best by" not in said and "a guess" not in said


# ----- FR3: meal ideas and meal reminders use it ------------------------------------------


def meal_prompt(scenario: Scenario, name: str) -> str:
    found = scenario.app.services.maybe(keys.meals)
    assert found is not None
    return found.prompt("", scenario.member(name))


async def test_meal_ideas_list_the_fridge_first_and_ripening_from_its_day(
    scenario: Scenario,
) -> None:
    await noted(scenario, "Ramen, by tomorrow", entry("ramen", servings=1, best_by="tomorrow"))
    await noted(
        scenario, "Chili, by Friday", entry("chili", place="garage fridge", best_by="Friday")
    )
    await noted(
        scenario, "Avocados ready tomorrow", entry("avocados", kind="ripening", ready_on="tomorrow")
    )
    await noted(scenario, "Peas in the freezer", entry("peas", place="freezer"))
    await noted(scenario, "My lasagna", entry("lasagna", for_me=True), who="Husband")
    prompt = meal_prompt(scenario, "Erin")
    fridge = prompt.split("In the fridge, eat first:\n")[1].split("\n\n")[0].splitlines()
    assert fridge == [
        "- ramen (1 serving), best by tomorrow (the fridge)",
        "- chili, best by Friday (the garage fridge)",
    ]
    assert prompt.index("eat first") < prompt.index("The pantry:")
    assert "lasagna" in meal_prompt(scenario, "Husband")  # his own, only his
    clock.advance(timedelta(days=1))
    assert "- avocados, best by Saturday, a guess (the fridge)" in meal_prompt(scenario, "Erin")


async def reminded(scenario: Scenario) -> list[str]:
    await scenario.run_periodic("meals.nudges")
    await scenario.advance()
    return [t for t in scenario.inbox("Erin") if t.startswith("It's been a while")]


async def ate(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("log_meal", {"what": "", "minutes_ago": 0})
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", "just had breakfast")


async def test_a_reminder_going_anyway_mentions_one_fridge_item(scenario: Scenario) -> None:
    await noted(scenario, "My lasagna", entry("lasagna", for_me=True), who="Husband")
    await ate(scenario)
    clock.advance(timedelta(hours=5))
    scenario.primary.queue_structured(MEALS)
    (first,) = await reminded(scenario)
    assert "lasagna" not in first and "in the fridge" not in first  # his, not hers

    await noted(scenario, "Ramen, by tomorrow", entry("ramen", best_by="tomorrow"))
    await noted(scenario, "Stew, by Friday", entry("stew", best_by="Friday"))
    sent = len(scenario.inbox("Erin"))
    assert await reminded(scenario) == [first]  # no reminder due: nothing, fridge or not
    assert len(scenario.inbox("Erin")) == sent
    clock.advance(timedelta(minutes=30))
    await ate(scenario)
    clock.advance(timedelta(hours=5))
    scenario.primary.queue_structured(MEALS)
    second = (await reminded(scenario))[-1]
    assert second.splitlines()[1] == "There's ramen in the fridge if you want something quick."
    assert "stew" not in second and second.splitlines()[2].startswith("Two easy options")


async def test_eaten_just_now_is_a_meal_and_eaten_yesterday_isnt(scenario: Scenario) -> None:
    await noted(scenario, "Ramen", entry("ramen", best_by="tomorrow"))
    await noted(scenario, "Curry", entry("curry", best_by="tomorrow"))
    await updated(scenario, "Had the curry yesterday", item="curry", action="eaten")
    assert scenario.app.db.query("SELECT what FROM meals_eaten") == []
    await updated(scenario, "Eating the ramen now", item="ramen", action="eaten", just_now=True)
    assert [r["what"] for r in scenario.app.db.query("SELECT what FROM meals_eaten")] == ["ramen"]


async def test_ramen_in_the_fridge_then_whats_for_lunch(scenario: Scenario) -> None:
    await noted(scenario, "Ramen in the fridge, next 2 days", entry("ramen", best_by="next 2 days"))
    scenario.primary.queue_tool_call("suggest_meals", {"request": "lunch"})
    scenario.primary.queue_structured(MEALS)
    scenario.primary.queue_text("A couple of ideas, above.")
    await scenario.say("Erin", "what should we have for lunch?")
    (request,) = [r for r in scenario.primary.requests if r.op == "structured"]
    assert "In the fridge, eat first:\n- ramen, best by Friday (the fridge)" in request.prompt
    assert "fridge list" in request.system


# ----- FR4: the morning line and the wall's note -------------------------------------------


async def morning(scenario: Scenario, who: str = "Erin") -> str:
    """Their morning message on Thursday 22 Oct, at 7:15."""
    member = scenario.member(who)
    scenario.app.store.save_preferences(
        member, member.id, DaySummaryPreferences, morning_summary="07:15"
    )
    seven = datetime(2026, 10, 22, 7, 15, tzinfo=LA)
    clock.advance(seven - clock.now())
    await scenario.run_periodic("calendar.morning")
    sent = await scenario.advance(minutes=45)
    [message] = [m for m in sent if m.startswith(f"Morning, {who}.")]
    return message


def thursday() -> date:
    return date(2026, 10, 22)


async def test_the_morning_line_is_whats_best_or_ready_today(scenario: Scenario) -> None:
    await noted(scenario, "Ramen, by tomorrow", entry("ramen", best_by="tomorrow"))
    await noted(
        scenario, "Avocados ready tomorrow", entry("avocados", kind="ripening", ready_on="tomorrow")
    )
    await noted(scenario, "Stew, by Friday", entry("stew", best_by="Friday"))
    await noted(
        scenario,
        "Lasagna, garage, tomorrow",
        entry("lasagna", place="garage fridge", best_by="tomorrow"),
    )
    await noted(scenario, "Peas in the freezer", entry("peas", place="freezer", best_by="tomorrow"))
    await noted(
        scenario,
        "Brie ready tomorrow",
        entry("cashew brie", kind="ripening", place="cheese fridge", ready_on="tomorrow"),
    )
    line = leftovers(scenario).morning_line(scenario.member("Erin"), thursday())
    assert line == (
        "In the fridge: the ramen is best today, and the avocados are ready. "
        "In the garage fridge: the lasagna is best today. "
        "In the cheese fridge: the cashew brie is ready."
    )
    assert leftovers(scenario).morning_line(scenario.member("Erin"), date(2026, 10, 21)) is None


async def test_the_morning_line_is_only_for_who_added_it_and_can_be_turned_off(
    scenario: Scenario,
) -> None:
    await noted(scenario, "Ramen, by tomorrow", entry("ramen", best_by="tomorrow"))
    found = leftovers(scenario)
    husband = scenario.member("Husband")
    assert found.morning_line(husband, thursday()) is None  # Erin added it
    erin = scenario.member("Erin")
    assert found.morning_line(erin, thursday()) == "In the fridge: the ramen is best today."
    scenario.app.store.save_preferences(
        erin, erin.id, LeftoversPreferences, fridge_in_morning=False
    )
    assert found.morning_line(erin, thursday()) is None


async def test_the_morning_message_the_day_the_ramen_is_best(scenario: Scenario) -> None:
    await noted(scenario, "Ramen in the fridge, next 2 days", entry("ramen", best_by="tomorrow"))
    message = await morning(scenario)
    assert message.endswith("\nIn the fridge: the ramen is best today.")


async def note_text(scenario: Scenario) -> str | None:
    note = WallView(scenario.app.services).note()
    return note.text if note is not None else None


async def answer(scenario: Scenario, said: str) -> None:
    async with web_client(scenario) as client:
        await frame(scenario, client)
        page = await client.get("/wall")
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', page.text)
        assert csrf
        view = await client.get("/wall/view/note", headers={"HX-Request": "true"})
        assert "Got it" in view.text and "Later tonight" in view.text
        await client.post(
            "/wall/view/note",
            data={"answer": said},
            headers={"X-CSRF-Token": csrf[1], "HX-Request": "true"},
        )


async def test_the_walls_note_is_the_households_and_comes_before_chores(wall: Scenario) -> None:  # noqa: F811
    await noted(wall, "My lasagna", entry("lasagna", for_me=True, best_by="today"), who="Husband")
    assert await note_text(wall) is None  # his own: never on the shared wall
    yesterday = wall.today() - timedelta(days=1)
    await task(wall, "Erin", "Bring bins in", due=yesterday, chore=True, both="either")
    assert "Bring bins in" in (await note_text(wall) or "")
    await noted(wall, "Tofu, best today", entry("tofu", kind="use_soon", best_by="today"))
    await noted(wall, "Avocados ready today", entry("avocados", kind="ripening", ready_on="today"))
    assert await note_text(wall) == "The tofu is best used today."


async def test_got_it_and_later_quiet_one_fridge_note(wall: Scenario) -> None:  # noqa: F811
    await noted(wall, "Tofu, best today", entry("tofu", kind="use_soon", best_by="today"))
    await noted(
        wall,
        "Garage avocados",
        entry("avocados", kind="ripening", place="garage fridge", ready_on="today"),
    )
    assert await note_text(wall) == "The tofu is best used today."
    await answer(wall, "ok")
    assert await note_text(wall) == "The avocados (garage fridge) are ready today."
    await answer(wall, "later")
    assert await note_text(wall) is None
    clock.advance(timedelta(hours=12, minutes=30))  # 9:30 pm: Later is over, Got it isn't
    assert await note_text(wall) == "The avocados (garage fridge) are ready today."


# ----- FR5: one check after the best-by day ------------------------------------------------


async def checked(scenario: Scenario, day: date, who: str = "Erin") -> list[str]:
    """The checks run at 9:30 that morning; what came to them in the next two hours."""
    clock.advance(datetime.combine(day, time(9, 30), LA) - clock.now())
    await scenario.run_periodic("leftovers.checks")
    sent = await scenario.advance(hours=2)
    return [t for t in sent if "Still there?" in t and t in scenario.inbox(who)]


async def test_one_check_the_morning_after_and_never_again(scenario: Scenario) -> None:
    await noted(scenario, "Ramen, eat today", entry("ramen", best_by="today"))
    await noted(scenario, "Avocados, today", entry("avocados", kind="ripening", best_by="today"))
    assert await checked(scenario, date(2026, 10, 21)) == []  # still its day
    sent = await checked(scenario, date(2026, 10, 22))
    assert sent == [
        "The ramen's past the day you gave it. Still there?",
        "The avocados are past the day you gave them. Still there?",
    ]
    assert scenario.last_buttons("Erin") == ["Eaten", "Tossed", "Still good"]
    assert not any("Still there" in t for t in scenario.inbox("Husband"))  # who added it only
    assert await checked(scenario, date(2026, 10, 23)) == []  # never a second
    assert only(scenario, "ramen").status == "in"  # no answer leaves it


async def test_eaten_and_tossed(scenario: Scenario) -> None:
    await noted(scenario, "Ramen, eat today", entry("ramen", best_by="today"))
    await checked(scenario, date(2026, 10, 22))
    await scenario.tap("Erin", "Eaten")
    assert leftovers(scenario).items() == []
    assert scenario.edits("Erin")[-1]["text"] == "Marked the ramen eaten."
    await noted(scenario, "Tofu, eat today", entry("tofu", best_by="today"))
    await checked(scenario, date(2026, 10, 23))
    await scenario.tap("Erin", "Tossed")
    statuses = scenario.app.db.query("SELECT what, status FROM fridge_items ORDER BY id")
    assert [(r["what"], r["status"]) for r in statuses] == [("ramen", "eaten"), ("tofu", "tossed")]


async def test_still_good_then_a_day(scenario: Scenario) -> None:
    await noted(
        scenario, "Tofu, soon", entry("tofu", kind="use_soon", best_by="today", guessed=True)
    )
    [sent] = await checked(scenario, date(2026, 10, 22))
    assert sent == "The tofu's past its best-by day. Still there?"  # Themi's guess, not theirs
    await scenario.tap("Erin", "Still good")
    asked = scenario.edits("Erin")[-1]
    assert asked["text"] == "Good to know. Best by when, for the tofu? Or tell me a day."
    assert "3 more days" in str(asked.get("reply_markup"))
    await scenario.tap("Erin", "2 more days")
    tofu = only(scenario, "tofu")
    assert (tofu.best_by, tofu.guessed) == (date(2026, 10, 24), False)
    assert scenario.edits("Erin")[-1]["text"] == "Okay, the tofu is best by Saturday."
    assert await checked(scenario, date(2026, 10, 25)) == []  # never a second check


async def test_unanswered_is_gone_quietly_after_seven_days(scenario: Scenario) -> None:
    await noted(scenario, "Ramen, eat today", entry("ramen", best_by="today"))
    await checked(scenario, date(2026, 10, 22))
    await checked(scenario, date(2026, 10, 27))
    assert only(scenario, "ramen").status == "in"
    before = len(scenario.inbox("Erin"))
    await checked(scenario, date(2026, 10, 28))  # 7 days past Wednesday
    assert scenario.app.db.scalar("SELECT status FROM fridge_items") == "gone"
    assert len(scenario.inbox("Erin")) == before


async def test_freezer_and_cheese_fridge_items_are_never_checked(scenario: Scenario) -> None:
    await noted(scenario, "Peas in the freezer", entry("peas", place="freezer"))
    await noted(scenario, "Brie", entry("cashew brie", place="cheese fridge", ready_on="today"))
    found = leftovers(scenario)
    for item in found.items():
        found.change(item, best_by=date(2026, 10, 20))
    assert await checked(scenario, date(2026, 10, 22)) == []
    await checked(scenario, date(2026, 11, 5))
    assert {i.what for i in found.items()} == {"peas", "cashew brie"}  # not gone either


async def test_the_check_is_declared_low_stakes(scenario: Scenario) -> None:
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    assert energy.kinds.row("fridge_check") == "receptivity"


# ----- FR6: leftovers from cooking and takeout ---------------------------------------------


async def test_takeout_talk_adds_it(scenario: Scenario) -> None:
    said = await noted(
        scenario,
        "Half the pad thai is left",
        entry("pad thai", amount="half", source="takeout", guessed=True),
    )
    assert "pad thai (half)" in said
    assert scenario.app.db.query("SELECT what, source FROM fridge_items") == [
        {"what": "pad thai", "source": "takeout"}
    ]


async def test_cooked_the_lasagna_then_two_servings_going_in_the_fridge(
    scenario: Scenario,
) -> None:
    await noted(
        scenario,
        "Two servings of the lasagna going in the fridge",
        entry("lasagna", servings=2, source="cooking", guessed=True),
    )
    lasagna = only(scenario, "lasagna")
    assert (lasagna.servings, lasagna.source, lasagna.best_by) == (2, "cooking", date(2026, 10, 24))


async def test_finished_isnt_noted_again(scenario: Scenario) -> None:
    """EV9: "We finished the lasagna" added the lasagna to the fridge a second time."""
    await noted(scenario, "There's lasagna left over", entry("lasagna"))
    said = await noted(scenario, "We finished the lasagna", entry("lasagna", guessed=True))
    assert "fridge_update" in said
    assert [i.what for i in leftovers(scenario).items()] == ["lasagna"]


async def test_the_counter_isnt_a_fridge(scenario: Scenario) -> None:
    """EV9: "The bread on the counter is good till Friday" went on the fridge list."""
    said = await noted(
        scenario, "The bread on the counter is good till Friday", entry("bread", place="counter")
    )
    assert "update_pantry" in said
    assert leftovers(scenario).items() == []
