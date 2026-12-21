"""BO8: a hello after some weeks of burnout mode, with nothing to answer, and how it is on the
partner's side."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from tests.scenarios.test_focus import WED, board, task
from themi import clock
from themi.channels.outbox import Priority
from themi.core import keys
from themi.standard import burnout_hello as words
from themi.standard.burnout_partner import YOU_TOO_TEXT
from themi.standard.burnout_plan import PAGE, BurnoutPreferences

BARE = f"{words.HELLO_TEXT} {words.OPEN_TEXT}"


async def days(scenario: Scenario, count: int) -> None:
    """Only the hours it could come in, which is all that matters here."""
    for _ in range(count):
        for hours in (3, 3, 18):  # from 9:00: noon, three, the next morning
            await scenario.advance(hours=hours)
            await scenario.run_periodic("burnout.hello")


def got(scenario: Scenario, who: str = "Erin") -> list[str]:
    opening = {"Erin": words.HELLO_TEXT, "Husband": "You've been carrying"}[who]
    return [t for t in scenario.inbox(who) if t.startswith(opening)]


def wants(scenario: Scenario) -> bool:
    erin = scenario.member("Erin")
    return scenario.app.store.preferences(erin.id, BurnoutPreferences).burnout_hello


async def test_seven_weeks_unanswered(scenario: Scenario) -> None:
    await turn_on(scenario)
    await days(scenario, 20)
    assert not got(scenario)
    await days(scenario, 2)
    assert got(scenario) == [BARE]  # nothing's owned, so nothing is said of it
    sent = [m for m in scenario.telegram.calls("sendMessage") if m["text"] == BARE]
    assert sent[0]["disable_notification"] in (True, "true")
    await days(scenario, 27)
    assert got(scenario) == [BARE]  # no second one for no answer
    await days(scenario, 5)
    assert got(scenario) == [BARE] * 2
    assert not got(scenario, "Husband")  # who carries nothing
    assert all("?" not in t for t in got(scenario))
    teaching = scenario.app.db.query("SELECT * FROM energy_signals WHERE note LIKE '%hello%'")
    assert not teaching


async def test_what_cant_wait_is_mentioned_only_when_someone_has_it(scenario: Scenario) -> None:
    await turn_on(scenario)
    await days(scenario, 19)
    await task(scenario, "Erin", "Pay the rent", WED + timedelta(days=26))
    await days(scenario, 3)
    assert got(scenario) == [f"{words.HELLO_TEXT} {words.OWNED_TEXT} {words.OPEN_TEXT}"]


async def test_not_on_a_day_with_another_message(scenario: Scenario) -> None:
    await turn_on(scenario)
    await days(scenario, 20)
    erin = scenario.member("Erin")
    await scenario.advance(hours=24)
    outbox = scenario.app.services.outbox
    await outbox.send(erin, "The parcel's here.", priority=Priority.NORMAL, kind="parcel",
                      deadline=clock.now())  # fmt: skip
    await scenario.advance()
    await scenario.advance(hours=3)
    await scenario.run_periodic("burnout.hello")
    assert not got(scenario)
    await days(scenario, 2)
    assert len(got(scenario)) == 1


async def test_a_medicine_that_day_doesnt_stop_it(scenario: Scenario) -> None:
    await turn_on(scenario)
    await days(scenario, 21)
    await scenario.app.services.outbox.send(
        scenario.member("Erin"), "Whenever it's handy: Pill.", priority=Priority.NORMAL,
        kind="medicine", deadline=clock.now(),
    )  # fmt: skip
    await days(scenario, 1)
    assert len(got(scenario)) == 1


async def test_the_buttons(scenario: Scenario) -> None:
    await turn_on(scenario)
    await days(scenario, 22)
    await scenario.tap("Erin", "Something would help")
    assert scenario.edits("Erin")[-1]["text"] == words.ANYTHING_TEXT
    await days(scenario, 30)
    await scenario.tap("Erin", "No more of these")
    assert not wants(scenario)
    await days(scenario, 35)
    assert len(got(scenario)) == 2


async def test_on_the_plans_page(scenario: Scenario) -> None:
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Erin")
        assert "A hello from Themi" in (await client.get(PAGE)).text
        shown = {"csrf": csrf, "shown": "burnout.burnout_hello"}
        await client.post(f"{PAGE}/settings", data=shown)
        assert not wants(scenario) and "Not wanted" in (await client.get(PAGE)).text
        await client.post(f"{PAGE}/settings", data={**shown, "burnout_hello": "on"})
        assert wants(scenario)


async def test_starting_again_counts_afresh(scenario: Scenario) -> None:
    await turn_on(scenario)
    await days(scenario, 15)
    await scenario.say("Erin", "/burnout off")
    await scenario.say("Erin", "/burnout")
    await days(scenario, 15)
    assert not got(scenario)
    await days(scenario, 8)
    assert len(got(scenario)) == 1


# ----- the partner ----------------------------------------------------------------------------


async def test_the_partner_is_asked_each_month_with_the_doctor_once(scenario: Scenario) -> None:
    fish = await task(scenario, "Erin", "Take the car for its service", None, importance="high")
    plan = scenario.app.services.get(keys.burnout).plan
    plan.add(scenario.member("Erin"), "partner", fish.title)
    await turn_on(scenario)
    assert board(scenario).get(fish.id).assignee == scenario.member("Husband").id
    await days(scenario, 31)
    first = words.CARRYING_TEXT.format(long="a month")
    assert got(scenario, "Husband") == [f"{first} {words.DOCTOR_TEXT}"]
    await scenario.tap("Husband", "It's fine")
    hers = len(scenario.inbox("Erin"))
    await days(scenario, 31)
    assert got(scenario, "Husband")[1:] == [words.CARRYING_TEXT.format(long="two months")]
    await scenario.tap("Husband", "It's a lot")
    assert YOU_TOO_TEXT in scenario.edits("Husband")[-1]["text"]
    signals = scenario.app.db.query("SELECT member_id, source FROM energy_signals")
    assert (scenario.member("Husband").id, "day_hint") in [
        (s["member_id"], s["source"]) for s in signals
    ]
    said = scenario.inbox("Erin")[hers:]
    assert all(t.startswith(words.HELLO_TEXT) for t in said)  # nothing of it passed on


@pytest.mark.parametrize(
    "text",
    [f"{words.HELLO_TEXT} {words.OWNED_TEXT} {words.OPEN_TEXT}", words.ANYTHING_TEXT,
     words.NO_MORE_TEXT, f"{words.CARRYING_TEXT.format(long='a month')} {words.DOCTOR_TEXT}",
     words.FINE_TEXT, YOU_TOO_TEXT],
)  # fmt: skip
async def test_the_shield_leaves_its_words_alone(scenario: Scenario, text: str) -> None:
    await scenario.app.services.outbox.send(scenario.member("Erin"), text, priority=Priority.REPLY)
    assert scenario.inbox("Erin")[-1] == text
