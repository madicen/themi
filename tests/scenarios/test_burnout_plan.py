"""BO6a: "When I'm running on empty": a plan made on a good day, which comes before the rules."""

from __future__ import annotations

from datetime import time, timedelta

import pytest

from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on, water
from tests.scenarios.test_focus import WED, board, task, tool_result
from themi import clock
from themi.channels.outbox import Priority
from themi.core import keys
from themi.localtime import to_utc_iso
from themi.standard import burnout_plan as words
from themi.standard.burnout_plan import PAGE, BurnoutPreferences, Plan, about
from themi.standard.repeat import Repeat


def plan(scenario: Scenario) -> Plan:
    return scenario.app.services.get(keys.burnout).plan


def parts(scenario: Scenario, name: str = "Erin") -> dict[str, tuple[str, str]]:
    return {x.words: (x.part, x.short) for x in plan(scenario).lines(scenario.member(name))}


async def chore(scenario: Scenario, title: str) -> int:
    """A daily one of Erin's."""
    erin = scenario.member("Erin")
    made = await task(scenario, "Erin", title)
    await board(scenario).set_schedule(made.id, erin, repeat=Repeat("daily", start=WED))
    return made.id


async def said(scenario: Scenario, about_: str, goes: str, short: str = "") -> list[str]:
    args = {"about": about_, "goes": goes, "short": short}
    scenario.primary.queue_tool_call("plan_burnout", args)
    scenario.primary.queue_text("")
    return await scenario.say("Erin", f"when I'm burnt out, {about_}: {goes} {short}")


def whose(scenario: Scenario, task_id: int) -> int | None:
    return board(scenario).get(task_id).assignee


@pytest.mark.parametrize(
    ("line", "title", "fits"),
    [
        ("the cat stuff", "Clean the litter box", True),
        ("cat stuff", "Feed the cats", True),
        ("bills", "Pay the water bill", True),
        ("school lunches and the bins", "Take the bins out", True),
        ("the dishes", "Wash the dish", True),
        ("bills", "Billiards with Sam", False),
        ("the water", "Pay the rent", False),
        ("everything", "Pay the rent", False),
    ],
)
def test_what_a_line_is_about(line: str, title: str, fits: bool) -> None:
    assert about(line, title) is fits


async def test_the_first_guess_is_made_once(scenario: Scenario) -> None:
    await chore(scenario, "Feed the fish")
    await chore(scenario, "Laundry")
    await chore(scenario, "Water the plants")
    await chore(scenario, "Morning pill")
    routines = scenario.app.services.get(keys.routines)
    erin = scenario.member("Erin")
    evening, _ = routines.set(erin, "evening", time(19), None)
    for step in ("Brush teeth", "Make the school lunches", "Wipe the counters"):
        routines.add_item(evening, step, (), None)
    plan(scenario).make(erin)
    assert parts(scenario) == {
        "Feed the fish": ("partner", ""),
        "Laundry": ("short", "one load, unfolded"),
        "Brush teeth": ("short", ""),
        "Make the school lunches": ("partner", ""),
    }
    for line in plan(scenario).lines(erin):
        plan(scenario).remove(erin, line.id)
    plan(scenario).make(erin)
    assert not parts(scenario)  # what they took off stays off


async def test_the_plan_comes_before_the_rules(scenario: Scenario) -> None:
    bill = await task(scenario, "Erin", "Pay the water bill", WED)
    mop = await task(scenario, "Erin", "Mop the floor", WED + timedelta(days=1))
    erin = scenario.member("Erin")
    plan(scenario).make(erin)
    plan(scenario).add(erin, "rest", "bills")
    plan(scenario).add(erin, "partner", "mop the floor")
    await turn_on(scenario)
    assert whose(scenario, bill.id) == erin.id
    assert whose(scenario, mop.id) == scenario.member("Husband").id


async def test_what_stays_with_them_still_comes_in_a_few_words(scenario: Scenario) -> None:
    ring = await task(scenario, "Erin", "Ring the clinic", WED, due_time=time(14))
    erin = scenario.member("Erin")
    plan(scenario).add(erin, "me", "the clinic")
    await turn_on(scenario)
    before = len(scenario.inbox("Erin"))
    await scenario.advance(hours=5, minutes=1)
    assert scenario.inbox("Erin")[before:] == ["Whenever it's handy: Ring the clinic."]
    assert not any("clinic" in t for t in scenario.inbox("Husband"))
    await scenario.tap("Erin", "Done")
    assert board(scenario).get(ring.id).status == "done"


async def test_a_pet_chore_carried_for_days_nudges_as_usual_after_the_first(
    scenario: Scenario,
) -> None:
    fish = await chore(scenario, "Feed the fish")
    await turn_on(scenario)
    husband = scenario.member("Husband")
    assert whose(scenario, fish) == husband.id and len(scenario.inbox("Husband")) == 1
    await board(scenario).complete(fish, husband)
    before = len(scenario.inbox("Husband"))
    for _ in range(24):
        await scenario.advance(hours=1)
        await scenario.run_periodic("burnout.hand_over")
    (nudge,) = scenario.inbox("Husband")[before:]
    assert "Feed the fish" in nudge and "running on empty" in nudge


async def test_nobody_is_told_of_a_medicine_when_they_say_so(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Morning pill", WED, due_time=time(10))
    erin = scenario.member("Erin")
    scenario.app.services.store.save_preferences(
        erin, erin.id, BurnoutPreferences, medicine_told="nobody"
    )
    await turn_on(scenario)
    for _ in range(12 * 5):
        await scenario.advance(minutes=5)
        await scenario.run_periodic("burnout.medicine")
    assert sum("Morning pill" in t for t in scenario.inbox("Erin")) == 2
    assert not any("pill" in t for t in scenario.inbox("Husband"))


async def test_said_in_chat(scenario: Scenario) -> None:
    await chore(scenario, "Feed the cats")
    assert await said(scenario, "the cat stuff", "partner") == [
        "For when you're running on empty: the cat stuff goes to Husband."
    ]
    assert "Feed the cats" not in parts(scenario)  # the newest word holds
    assert await said(scenario, "dinner", "short", "just soup") == [
        "For when you're running on empty: dinner is done the short way (just soup)."
    ]
    assert parts(scenario)["dinner"] == ("short", "just soup")
    assert scenario.app.services.get(keys.burnout).current(scenario.member("Erin")) is None
    await said(scenario, "dinner", "remove")
    assert "dinner" not in parts(scenario)
    await said(scenario, "the moon", "remove")
    assert "Nothing in their plan" in tool_result(scenario)


# ----- the page --------------------------------------------------------------------------------


async def test_the_page_and_what_the_partner_sees_of_it(scenario: Scenario) -> None:
    await chore(scenario, "Feed the fish")
    await chore(scenario, "Laundry")
    await chore(scenario, "Evening pill")
    water(scenario)
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Erin")
        page = (await client.get(PAGE)).text
        for text in ("Feed the fish", "one load, unfolded", "Evening pill", "Goes to Husband",
                     "The person I chose hears after two hours", "a glass of water"):  # fmt: skip
            assert text.lower() in page.lower()
        line = next(x for x in plan(scenario).lines(scenario.member("Erin")) if "fish" in x.words)
        moved = {"csrf": csrf, "words": "Feed the fish", "part": "rest", "short": "x"}
        assert (await client.post(f"{PAGE}/{line.id}", data=moved)).status_code == 303
        assert parts(scenario)["Feed the fish"] == ("rest", "")
        await client.post(
            f"{PAGE}/add", data={"csrf": csrf, "part": "partner", "words": "School lunches"}
        )
        habit = scenario.app.services.store.db.scalar(
            "SELECT id FROM habits WHERE burnout = 'held'"
        )
        await client.post(
            f"{PAGE}/check-ins/{habit}", data={"csrf": csrf, "mode": "keep", "words": "Water?"}
        )
        assert "Water?" in (await client.get(PAGE)).text
        bad = await client.post(f"{PAGE}/add", data={"csrf": csrf, "part": "me", "words": "the"})
        assert bad.headers["location"].startswith(PAGE)
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Husband")
        page = (await client.get(PAGE)).text
        assert "When Erin's running on empty" in page and "School lunches" in page
        assert not any(t in page for t in ("Feed the fish", "Evening pill", "Water?"))
        assert "burnout" not in page.split("When Erin's")[1].split("</section>")[0]
        await client.post(f"{PAGE}/{line.id}/remove", data={"csrf": csrf})
        await client.post(f"{PAGE}/{line.id}", data=moved | {"csrf": csrf, "part": "me"})
        assert parts(scenario)["Feed the fish"] == ("rest", "")  # theirs alone to change


# ----- the offer ------------------------------------------------------------------------------


async def offered(scenario: Scenario) -> list[str]:
    before = len(scenario.inbox("Erin"))
    await scenario.run_periodic("burnout.plan")
    for _ in range(24):  # it waits for a good moment
        await scenario.advance(hours=1)
    return [t for t in scenario.inbox("Erin")[before:] if "running on empty" in t]


def joined_now(scenario: Scenario) -> None:
    """The harness makes its people on the real day, not the scenario's."""
    scenario.app.db.execute("UPDATE members SET created_at = ?", (to_utc_iso(clock.now()),))


async def test_the_page_is_offered_once_on_a_steady_day(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    joined_now(scenario)
    await scenario.advance(hours=3)
    assert not await offered(scenario)  # they've only just joined
    await scenario.advance(hours=15 * 24)
    energy = scenario.app.services.energy
    monkeypatch.setattr(energy, "label", lambda member: "seems like a low stretch")
    assert not await offered(scenario)
    monkeypatch.setattr(energy, "label", lambda member: "steady")
    assert await offered(scenario) == [f"{words.OFFER_TEXT}\nhttp://themi.test{PAGE}"]
    await scenario.advance(hours=30 * 24)
    assert not await offered(scenario)


async def test_the_page_isnt_offered_while_they_rest_or_once_seen(scenario: Scenario) -> None:
    joined_now(scenario)
    await scenario.advance(hours=15 * 24 + 3)
    await turn_on(scenario)
    assert not await offered(scenario)
    await scenario.say("Erin", "/burnout off")
    plan(scenario).seen(scenario.member("Erin"))
    assert not await offered(scenario)


async def test_the_shield_leaves_its_words_alone(scenario: Scenario) -> None:
    for text in (words.OFFER_TEXT, words.KEPT_TEXT.format(title="Ring the clinic")):
        await scenario.app.services.outbox.send(
            scenario.member("Erin"), text, priority=Priority.REPLY
        )
        assert scenario.inbox("Erin")[-1] == text
