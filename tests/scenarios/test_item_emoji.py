"""F98: an item the household list has no word for gets an emoji a model picked, once."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import SYSTEM, Member
from themi.core import keys
from themi.standard.item_emoji import emoji_for
from themi.standard.list_card import routines_data
from themi.standard.task_card import cards_text, task_cards

LINE_ART = "Find line art to color"


async def add_task(scenario: Scenario, name: str, title: str) -> Any:
    who = scenario.member(name)
    board = scenario.app.services.get(keys.taskboard)
    return await board.create(who, title, "physical", 2, nudge=False, assignee=who)


def add_step(scenario: Scenario, member: Member, title: str) -> None:
    routines = scenario.app.services.get(keys.routines)
    routines.add_item(routines.of(member)[0], title)


def answer(*emoji: str) -> dict[str, Any]:
    return {"items": [{"number": n, "emoji": e} for n, e in enumerate(emoji, 1)]}


def asked(scenario: Scenario) -> list[str]:
    return [
        r.prompt for r in scenario.primary.requests if r.op == "structured" and "to-do" in r.prompt
    ]


def shown(scenario: Scenario, title: str) -> str:
    return emoji_for(scenario.app.services, title)


async def test_tasks_and_steps_get_one_in_the_pictures(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    await add_task(scenario, "Erin", LINE_ART)
    await add_task(scenario, "Erin", "Clean the bird cage")  # on the list: never asked
    add_step(scenario, erin, "Ten minutes outside")
    assert shown(scenario, LINE_ART) == ""  # until it's picked, as before

    scenario.primary.queue_structured(answer("🎨", "🌳"))
    assert await scenario.run_periodic("tasks.emoji") == 2
    [prompt] = asked(scenario)
    assert prompt.startswith("<data ")
    assert f"1. {LINE_ART}" in prompt and "2. Ten minutes outside" in prompt
    assert "bird cage" not in prompt

    cards = task_cards(scenario.app.services, erin)
    assert cards is not None and f"- 🎨 {LINE_ART}" in cards_text(cards)
    routines = routines_data(scenario.app.services, erin)
    assert routines is not None
    assert "🌳" in [row.emoji for section in routines.sections for row in section.rows]


async def test_a_title_is_asked_about_once(scenario: Scenario) -> None:
    await add_task(scenario, "Erin", LINE_ART)
    await add_task(scenario, "Erin", "Do the thing")
    scenario.primary.queue_structured(answer("🎨", ""))  # nothing fits the second
    await scenario.run_periodic("tasks.emoji")
    await add_task(scenario, "Husband", LINE_ART.upper())
    assert await scenario.run_periodic("tasks.emoji") == 0
    assert len(asked(scenario)) == 1
    assert shown(scenario, LINE_ART.upper()) == "🎨"
    assert shown(scenario, "Do the thing") == ""


async def test_an_answer_that_isnt_a_friendly_emoji_is_none(scenario: Scenario) -> None:
    await add_task(scenario, "Erin", LINE_ART)
    await add_task(scenario, "Erin", "Do the thing")
    scenario.primary.queue_structured(answer("⚠️", "thing"))
    assert await scenario.run_periodic("tasks.emoji") == 2
    assert shown(scenario, LINE_ART) == shown(scenario, "Do the thing") == ""


async def test_a_model_thats_out_is_asked_again_an_hour_later(scenario: Scenario) -> None:
    await add_task(scenario, "Erin", LINE_ART)
    for model in (scenario.primary, scenario.fallback):
        model.fail(1, status=400, op="structured")
    assert await scenario.run_periodic("tasks.emoji") == 0
    before = len(asked(scenario))
    assert await scenario.run_periodic("tasks.emoji") == 0
    assert len(asked(scenario)) == before  # not every five minutes
    clock.advance(timedelta(minutes=61))
    scenario.primary.queue_structured(answer("🎨"))
    assert await scenario.run_periodic("tasks.emoji") == 1
    assert shown(scenario, LINE_ART) == "🎨"


async def test_titles_a_model_declines_dont_hold_up_the_rest(scenario: Scenario) -> None:
    await add_task(scenario, "Erin", LINE_ART)
    scenario.primary.queue_refusal(op="structured")
    scenario.fallback.queue_refusal(op="structured")
    assert await scenario.run_periodic("tasks.emoji") == 1  # settled: none
    await add_task(scenario, "Erin", "Do the thing")
    scenario.primary.queue_structured(answer("🎈"))
    await scenario.run_periodic("tasks.emoji")
    assert LINE_ART not in asked(scenario)[-1]
    assert shown(scenario, "Do the thing") == "🎈"


async def test_lists_are_never_sent(scenario: Scenario) -> None:
    """A list can be private notes; nothing draws an emoji beside its items anyway."""
    erin = scenario.member("Erin")
    lists = scenario.app.services.get(keys.lists)
    made = lists.create(erin, "Thoughts", personal=True)
    lists.add(made, ["Something private"], erin)
    assert await scenario.run_periodic("tasks.emoji") == 0
    assert asked(scenario) == []


# ----- F99: what the family told Themi ------------------------------------------------------

WHOOSH = "Top up the Whoosh's granules"


def remember(scenario: Scenario, name: str, fact: str, scope: Any = "family") -> Any:
    memory = scenario.app.services.get(keys.memory)
    return memory.remember(scenario.member(name), "the house", fact, scope=scope)


async def pick(scenario: Scenario, *emoji: str) -> int:
    scenario.primary.queue_structured(answer(*emoji))
    return int(str(await scenario.run_periodic("tasks.emoji")))


async def test_a_fact_said_in_chat_changes_the_emoji(scenario: Scenario) -> None:
    await add_task(scenario, "Husband", WHOOSH)
    await add_task(scenario, "Husband", "Do the thing")
    assert await pick(scenario, "✨", "🎈") == 2
    assert "family has said" not in asked(scenario)[-1]

    fact = {"subject": "litter boxes", "fact": "The Whoosh and the A.I. are our litter boxes.",
        "about": "household", "keywords": ""}  # fmt: skip
    scenario.primary.queue_tool_call("remember_fact", fact)
    scenario.primary.queue_text("Got it.")
    await scenario.say("Husband", "the Whoosh and the A.I. are our litter boxes")
    assert await pick(scenario, "🐈") == 1  # only the one it's about
    assert fact["fact"] in asked(scenario)[-1]
    assert "Do the thing" not in asked(scenario)[-1]
    assert shown(scenario, WHOOSH) == "🐈"
    assert await scenario.run_periodic("tasks.emoji") == 0  # and then it's settled


async def test_initials_are_matched_however_theyre_written(scenario: Scenario) -> None:
    remember(scenario, "Husband", "The A.I. is our other litter box.")
    await add_task(scenario, "Husband", "Check the AI - CGU7225298")
    await pick(scenario, "🐈")
    assert "other litter box" in asked(scenario)[-1]


async def test_a_corrected_or_forgotten_fact_is_asked_about_again(scenario: Scenario) -> None:
    memory = scenario.app.services.get(keys.memory)
    saved = remember(scenario, "Husband", "The Whoosh is our litter box.")
    await add_task(scenario, "Husband", WHOOSH)
    assert await pick(scenario, "🐈") == 1
    memory.pin(saved.id)  # says the same: nothing to ask
    assert await scenario.run_periodic("tasks.emoji") == 0
    memory.correct(saved.id, "The Whoosh is our boat.")
    assert await pick(scenario, "⛵") == 1
    assert shown(scenario, WHOOSH) == "⛵"
    memory.forget(saved.id)
    assert await pick(scenario, "✨") == 1
    assert shown(scenario, WHOOSH) == "✨"


async def test_someones_own_fact_is_never_used(scenario: Scenario) -> None:
    remember(scenario, "Erin", "The Whoosh is a surprise for him.", scope="member")
    await add_task(scenario, "Erin", WHOOSH)
    assert await pick(scenario, "✨") == 1
    assert "surprise" not in asked(scenario)[-1]


async def test_one_picked_before_stays_when_the_model_declines(scenario: Scenario) -> None:
    await add_task(scenario, "Erin", WHOOSH)
    await pick(scenario, "✨")
    remember(scenario, "Erin", "The Whoosh is our litter box.")
    scenario.primary.queue_refusal(op="structured")
    scenario.fallback.queue_refusal(op="structured")
    await scenario.run_periodic("tasks.emoji")
    assert shown(scenario, WHOOSH) == "✨"
    assert await scenario.run_periodic("tasks.emoji") == 0


async def test_bug_355_a_devices_own_kind_goes_with_its_name(scenario: Scenario) -> None:
    """F101j: "Check the Whoosh" with no fact: the linked devices say it's a litter box."""
    store = scenario.app.store
    for name, external in (("AI - CGU7225298", "CGU7225298"),
                           ("Whoosh - SFU8011679h", "SFU8011679")):  # fmt: skip
        store.add_device(SYSTEM, "catgenie", external, name, "litter_box")
    for title in ("Check the Whoosh", "Read up on AI", "Look at the AI"):
        await add_task(scenario, "Erin", title)
    scenario.primary.queue_structured(answer("🐈", "📖", "🐈"))
    await scenario.run_periodic("tasks.emoji")
    [prompt] = asked(scenario)
    assert "- Whoosh: a litter box, at home" in prompt and "CGU" not in prompt
    assert "- AI: a litter box, at home" in prompt
    picks = scenario.app.services.get(keys.item_emoji)
    assert picks._devices("Read up on AI") == ()
    assert shown(scenario, "Check the Whoosh") == "🐈"
    assert await scenario.run_periodic("tasks.emoji") == 0  # asked once


async def test_its_asked_on_a_clock_that_ticks(scenario: Scenario) -> None:
    """On the Pi the clock moves between two readings: a member nothing failed for isn't
    taken as waiting out a failure (no title there had ever been asked about)."""
    await add_task(scenario, "Erin", LINE_ART)
    scenario.primary.queue_structured(answer("🎨"))
    clock.resume()
    assert await scenario.run_periodic("tasks.emoji") == 1
    assert shown(scenario, LINE_ART) == "🎨"
