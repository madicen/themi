"""FR1: the fridge list from chat: noted, eaten, moved, by place, and on the Modules page."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from themi.core import keys
from themi_home.leftovers import DEFAULT_PLACES, Item, Leftovers, LeftoversSettings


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
        "for_me": values.get("for_me", False),
    }


async def noted(scenario: Scenario, said: str, *items: dict[str, Any], who: str = "Erin") -> str:
    scenario.primary.queue_tool_call("add_to_fridge", {"items": list(items)})
    scenario.primary.queue_text("Noted.")
    await scenario.say(who, said)
    return result(scenario)


async def updated(scenario: Scenario, said: str, **args: Any) -> str:
    call = {
        "item": "",
        "action": "eaten",
        "servings_eaten": 0,
        "place": "",
        "ready_on": "",
        "best_by": "",
        "new_name": "",
    }
    scenario.primary.queue_tool_call("fridge_update", call | args)
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", said)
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
    assert "stew (1 serving): left." in said
    assert "all eaten" in await updated(
        scenario, "Finished the stew", item="the stew", action="some_eaten", servings_eaten=1
    )
    assert "salsa: tossed" in await updated(scenario, "Tossed the salsa", item="salsa", action="tossed")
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
