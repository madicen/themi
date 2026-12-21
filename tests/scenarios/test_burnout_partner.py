"""BO5: burnout mode from the partner's side: one message a day at most, two new things in it,
a real way out, and what happens to one nobody gets to."""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest

from tests.fakes.search import FakeSearch
from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from tests.scenarios.test_focus import WED, board, task
from themi.channels.outbox import Priority
from themi.core import keys
from themi.standard import burnout_partner as words
from themi.standard.burnout_partner import last_workable


def later(days: int) -> date:
    return WED + timedelta(days=days)


async def hours(scenario: Scenario, count: int) -> None:
    for _ in range(count):
        await scenario.advance(hours=1)
        await scenario.run_periodic("burnout.hand_over")


def since(scenario: Scenario, who: str, before: int) -> list[str]:
    return scenario.inbox(who)[before:]


async def carried(scenario: Scenario, *titles: tuple[str, int]) -> list[int]:
    made = [(await task(scenario, "Erin", t, later(n))).id for t, n in titles]
    await turn_on(scenario)
    return made


def whose(scenario: Scenario, task_id: int) -> str:
    found = board(scenario).get(task_id)
    assert found.assignee is not None
    return scenario.app.services.store.get_member(found.assignee).name


async def test_one_message_for_several_and_two_new_a_day(scenario: Scenario) -> None:
    bill, vet, tax = await carried(
        scenario, ("Pay the water bill", 1), ("Ring the vet", 2), ("Post the tax form", 3)
    )
    assert scenario.inbox("Husband") == [
        "Erin's running on empty just now.\n\n"
        "Two of Erin's things can't slide this week:\n"
        "• Pay the water bill, tomorrow\n• Ring the vet, Friday\n\n"
        "One more comes tomorrow: Post the tax form, Saturday.\n\n" + words.FIRST_REST_TEXT
    ]
    labels = [b for b in scenario.last_buttons("Husband")]
    assert labels == ["I've got them", "That's too much"]
    assert [whose(scenario, i) for i in (bill, vet, tax)] == ["Husband", "Husband", "Erin"]
    await scenario.tap("Husband", "I've got them")
    assert scenario.edits("Husband")[-1]["text"].endswith(words.GOT_TEXT)

    await hours(scenario, 12)  # the rest of the day: nothing more
    assert len(scenario.inbox("Husband")) == 1
    await board(scenario).complete(bill, scenario.member("Husband"))
    await hours(scenario, 14)
    assert since(scenario, "Husband", 1) == [
        "One of Erin's things can't slide this week: Post the tax form, Saturday.\n\n"
        "Still open, and due tomorrow: Ring the vet.\n\n" + words.REST_TEXT
    ]


async def test_one_due_today_never_waits_and_one_with_a_time_keeps_its_nudge(
    scenario: Scenario,
) -> None:
    await task(scenario, "Erin", "Call the dentist", due_time=time(14))
    await carried(scenario, ("Pay the rent", 0), ("Pay the water bill", 0))
    (said,) = scenario.inbox("Husband")
    assert all(t in said for t in ("Call the dentist, today", "Pay the rent", "Pay the water bill"))
    await hours(scenario, 6)
    (nudge,) = since(scenario, "Husband", 1)
    assert "Call the dentist" in nudge and "running on empty" in nudge


async def test_one_that_turns_up_later_that_day_due_today_gets_its_own_nudge(
    scenario: Scenario,
) -> None:
    await carried(scenario, ("Pay the water bill", 1))
    new = await task(scenario, "Erin", "Pay the parking fine", WED)
    soon = await task(scenario, "Erin", "Pay the rent", later(1))
    before = len(scenario.inbox("Husband"))
    await hours(scenario, 1)
    (nudge,) = since(scenario, "Husband", before)
    assert "Pay the parking fine" in nudge and whose(scenario, new.id) == "Husband"
    assert whose(scenario, soon.id) == "Erin"  # tomorrow's message has it


async def test_too_much_is_the_partners_own_and_gives_ways_out(
    scenario: Scenario, fake_search: FakeSearch
) -> None:
    fake_search.result(
        "Renew the car registration extension or online renewal official page",
        "Renew online",
        "https://dmv.example/renew",
        "Online renewal",
    )
    party = (await task(scenario, "Erin", "Post the party invites", later(2), due_time=time(10))).id
    (reg,) = await carried(scenario, ("Renew the car registration", 1))
    await scenario.tap("Husband", "That's too much")
    answer = scenario.edits("Husband")[-1]["text"]
    assert "Fair enough. There may be an extension or an online form" in answer
    assert '"Post the party invites" could move to Friday the 30th.' in answer
    assert not fake_search.queries()  # only when tapped
    energy = scenario.app.services.store.db.query(
        "SELECT member_id, source AS kind FROM energy_signals"
    )
    assert (scenario.member("Husband").id, "day_hint") in [
        (r["member_id"], r["kind"]) for r in energy
    ]
    assert (scenario.member("Erin").id, "day_hint") not in [
        (r["member_id"], r["kind"]) for r in energy
    ]
    assert not scenario.app.services.get(keys.burnout).covered(scenario.member("Erin"))

    await scenario.tap("Husband", "Look: Renew the car registration")
    assert "https://dmv.example/renew" in scenario.edits("Husband")[-1]["text"]
    await scenario.tap("Husband", "Move: Post the party invites")
    assert board(scenario).get(party).due_on == later(9)
    await scenario.tap("Husband", "Tomorrow")
    before = len(scenario.inbox("Husband"))
    await hours(scenario, 25)
    (again,) = since(scenario, "Husband", before)
    assert "Renew the car registration" in again and "party" not in again
    assert whose(scenario, reg) == "Husband"


async def test_the_last_workable_day_is_said_to_the_one_resting_once(scenario: Scenario) -> None:
    (bill,) = await carried(scenario, ("Pay the water bill", 4))  # Sunday; told on Thursday
    before = len(scenario.inbox("Erin"))
    await hours(scenario, 26)
    await scenario.tap("Husband", "That's too much")
    assert not since(scenario, "Erin", before)
    await hours(scenario, 29)  # Friday, past two
    assert since(scenario, "Erin", before) == [
        '"Pay the water bill" is due Sunday and nobody could get to it. '
        "It's here if there's a moment."
    ]
    husbands = len(scenario.inbox("Husband"))
    await scenario.tap("Erin", "Pay it later")
    assert scenario.edits("Erin")[-1]["text"] == words.SLIP_OK_TEXT
    await hours(scenario, 24 * 5)
    assert len(since(scenario, "Erin", before)) == 1  # then no more about it
    assert len(scenario.inbox("Husband")) == husbands  # nor to the one who said no
    assert board(scenario).get(bill).status == "open"


async def test_past_its_day_the_partner_hears_once(scenario: Scenario) -> None:
    await carried(scenario, ("Pay the water bill", 1))
    await scenario.tap("Husband", "I've got it")
    hers, his = len(scenario.inbox("Erin")), len(scenario.inbox("Husband"))
    await hours(scenario, 24 * 5)
    assert since(scenario, "Husband", his) == [
        "Past its day and still open: Pay the water bill, from Thursday.\n\n" + words.REST_TEXT
    ]
    assert not since(scenario, "Erin", hers)


@pytest.mark.parametrize("who", ["Erin", "Husband"])
async def test_done_by_either_ends_it(scenario: Scenario, who: str) -> None:
    (bill,) = await carried(scenario, ("Pay the water bill", 2))
    await board(scenario).complete(bill, scenario.member(who))
    counts = {w: len(scenario.inbox(w)) for w in ("Erin", "Husband")}
    await hours(scenario, 24 * 4)
    assert not any(since(scenario, w, n) for w, n in counts.items())


async def test_with_both_resting_nobody_is_asked_again(scenario: Scenario) -> None:
    await carried(scenario, ("Pay the water bill", 3))
    (reply,) = await scenario.say("Husband", "/burnout")
    assert "Pay the water bill" in reply and "covered" not in reply
    before = len(scenario.inbox("Husband"))
    await hours(scenario, 24)
    assert not since(scenario, "Husband", before)


async def test_given_back_by_hand_it_isnt_handed_over_again(scenario: Scenario) -> None:
    (bill,) = await carried(scenario, ("Pay the water bill", 2))
    await board(scenario).reassign(bill, scenario.member("Erin"), nudge=False)
    await hours(scenario, 25)
    assert whose(scenario, bill) == "Erin"


def test_last_workable_day() -> None:
    friday = date(2026, 10, 23)
    assert [last_workable(friday + timedelta(days=n)) for n in range(4)] == [
        friday, friday, friday, friday + timedelta(days=3)
    ]  # fmt: skip


def test_a_number_or_address_stays_out_of_the_search() -> None:
    assert words.PRIVATE.sub("", "Pay 4482-1190 for a@b.example") == "Pay  for "


@pytest.mark.parametrize(
    "text",
    [f"{words.LEAD_TEXT.format(name='Erin')}\n\n{words.FIRST_REST_TEXT}", words.REST_TEXT,
     words.TOMORROW_TEXT.format(things="Ring the vet"),
     words.LATE_TEXT.format(things="Ring the vet"),
     f"{words.MUCH_TEXT} {words.PAGE_WAY_TEXT.format(things='Pay it')} {words.WAIT_WAY_TEXT}",
     words.MOVED_TEXT.format(title="Ring", day="Friday the 30th"), words.LATER_TEXT,
     words.NO_PAGE_TEXT.format(title="Pay it"), words.SLIP_OK_TEXT,
     words.SLIP_TEXT.format(title="Pay it", day="today")],
)  # fmt: skip
async def test_the_shield_leaves_its_words_alone(scenario: Scenario, text: str) -> None:
    await scenario.app.services.outbox.send(scenario.member("Erin"), text, priority=Priority.REPLY)
    assert scenario.inbox("Erin")[-1] == text
