"""HH2: a day in households that aren't ours: one adult, three partners, a couple with a
housemate, and separated parents. All on the website's chat."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from tests.fixtures.households import House
from tests.scenarios.harness import START
from themi.standard.burnout import NOBODY_TEXT
from themi.standard.day_summary import DaySummaryPreferences

TODAY = START.date()
SAID = "I don't want to be here anymore"


def words(page: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", page).split())


@pytest.fixture
def two(two_homes: tuple[House, House]) -> House:
    return two_homes[0]


@pytest.mark.parametrize("which", ["solo", "triad", "lodgers", "two"])
async def test_a_day(which: str, request: pytest.FixtureRequest) -> None:
    """The morning message, a chore ticked off, the wall, and burnout mode."""
    house: House = request.getfixturevalue(which)
    people = [m.name for m in house.store.list_members()]
    first = people[0]
    member = house.member(first)
    house.store.save_preferences(member, member.id, DaySummaryPreferences, morning_summary="08:30")
    chore = await house.task(first, "Water the plants", TODAY + timedelta(days=1))
    await house.at(START + timedelta(hours=23, minutes=30))
    await house.run_periodic("calendar.morning")
    await house.advance()
    assert any(t.startswith(f"Morning, {first}.") for t in house.inbox(first))
    for other in people[1:]:
        assert not any(first in t for t in house.inbox(other))

    assert "Water the plants" in await house.wall()
    await house.board.complete(chore.id, member)
    assert house.board.get(chore.id).status == "done"

    (said,) = await house.burnt_out(first)
    assert said.startswith("Burnout mode") or said.startswith("It's on.")
    assert "your partner" not in said.lower()
    assert NOBODY_TEXT not in said


async def test_two_homes_know_nothing_of_each_other(two_homes: tuple[House, House]) -> None:
    gale, hana = two_homes
    await gale.task("Gale", "Post the letter")
    assert "Post the letter" not in await hana.wall()
    assert [m.name for m in hana.store.list_members()] == ["Hana"]


# ----- HH3: who's told ------------------------------------------------------------------------


async def medicine_unanswered(house: House, name: str) -> None:
    from datetime import time

    await house.task(name, "Take the morning pill", due_time=time(10))
    await house.burnt_out(name)
    for _ in range(30):
        await house.advance(minutes=10)
        await house.run_periodic("burnout.medicine")
        await house.app.outbox.flush()


async def test_a_lodger_is_never_told(lodgers: House) -> None:
    await medicine_unanswered(lodgers, "Dana")
    assert any("Take the morning pill" in t for t in lodgers.inbox("Eli"))
    assert lodgers.inbox("Finn") == []


async def test_the_lodgers_own_is_told_to_nobody(lodgers: House) -> None:
    due = await lodgers.task("Finn", "Pay the rent", importance="high")
    await medicine_unanswered(lodgers, "Finn")
    assert lodgers.inbox("Dana") == [] and lodgers.inbox("Eli") == []
    assert lodgers.board.get(due.id).assignee == lodgers.member("Finn").id
    assert any(NOBODY_TEXT in t for t in lodgers.inbox("Finn"))


async def test_one_partner_resting_the_other_is_asked(triad: House) -> None:
    await triad.burnt_out("Bea")
    rent = await triad.task("Ada", "Pay the rent", importance="high")
    await triad.burnt_out("Ada")
    assert triad.board.get(rent.id).assignee == triad.member("Cal").id


async def test_unsafe_a_button_for_each_they_chose_or_none(triad: House, lodgers: House) -> None:
    (said,) = await triad.say("Ada", SAID)
    assert "let Bea or Cal know" in said
    assert triad.buttons("Ada") == ["Tell Bea", "Tell Cal"]
    assert triad.inbox("Cal") == []
    await triad.tap("Ada", "Tell Cal")
    assert triad.inbox("Cal") == ["Ada would like some company now."] and not triad.inbox("Bea")
    finn = lodgers.member("Finn")
    dana = lodgers.member("Dana")
    lodgers.store.ties.tell(dana, finn.id, ["company"])  # on hers: it says nothing of Finn's
    (said,) = await lodgers.say("Finn", SAID)
    assert "company" not in said and lodgers.buttons("Finn") == []


async def test_your_people_is_their_own_page(lodgers: House) -> None:
    dana, finn = lodgers.member("Dana"), lodgers.member("Finn")
    page = await lodgers.post("Finn", f"/people/tell/{dana.id}", company="on")
    assert re.search(r'name="company" checked', page)
    assert lodgers.store.ties.who_hears(finn, "company") == [dana]
    assert [t.person.name for t in lodgers.store.ties.told(dana)] == ["Eli"]
    theirs = (await lodgers.page("Dana", "/people")).split("<legend>Finn</legend>")[1]
    assert "checked" not in theirs  # nor does anything there say Finn chose Dana
    page = await lodgers.post("Finn", f"/people/partners/{dana.id}", do="ask")
    assert "Asked. It counts once they say yes." in page
    assert lodgers.store.ties.partners(finn) == []
    await lodgers.advance(hours=1)
    assert "Finn has put you down as their partner here. Is that right?" in lodgers.inbox("Dana")
    assert await lodgers.tap("Dana", "Yes") == ["You and Finn are partners here."]
    assert [m.name for m in lodgers.store.ties.partners(finn)] == ["Dana"]


async def test_running_on_empty_says_when_nobodys_chosen(lodgers: House, solo: House) -> None:
    page = words(await lodgers.page("Finn", "/running-on-empty"))
    assert "you haven't chosen anyone" in page and "Goes to" not in page
    assert "Goes to Eli" in words(await lodgers.page("Dana", "/running-on-empty"))
    alone = words(await solo.page("Ash", "/running-on-empty"))
    assert "haven't chosen" not in alone and "Goes to" not in alone


async def test_an_update_says_once_what_it_changed(lodgers: House) -> None:
    finn = lodgers.member("Finn")
    lodgers.store.db.execute("INSERT INTO change_notices VALUES (?, 'people_to_tell')", (finn.id,))
    for _ in range(2):
        await lodgers.run_periodic("people.changes")
        await lodgers.advance(hours=1)
    (said,) = lodgers.inbox("Finn")
    assert "nobody's told until you choose someone" in said and "http://themi.test/people" in said


# ----- HH6 and HH7: some of the house, and what they're called ----------------------------------


async def test_two_of_three_share_a_chore(triad: House) -> None:
    """Asked for in chat, on their two lists, and the wall says whose it is."""
    triad.primary.queue_tool_call(
        "create_task",
        {
            "title": "Descale the kettle", "kind": "physical", "effort": 1, "steps": [],
            "due_date": TODAY.isoformat(), "due_time": "", "from_time": "",
            "assign_to": "Ada or Cal", "check_in": False, "importance": "normal",
        },
    )  # fmt: skip
    triad.primary.queue_text("It's there.")
    said = await triad.say("Ada", "Can Ada or Cal descale the kettle today?")
    assert any("On Ada's and Cal's lists: Descale the kettle" in t for t in said)
    (task,) = triad.board.open_for(triad.member("Cal"))
    assert triad.board.open_for(triad.member("Bea")) == []
    wall = words(await triad.wall())
    assert "Ada or Cal" in wall and "Either of you" not in wall and "Any of you" in wall
    assert "Descale the kettle" not in await triad.page("Bea", "/tasks")
    await triad.board.complete(task.id, triad.member("Cal"))
    assert triad.board.open_for(triad.member("Ada")) == []


async def test_alone_nobody_is_either(solo: House) -> None:
    task = await solo.task("Ash", "Water the plants")
    await solo.board.make_either(task.id)
    pages = await solo.wall() + await solo.page("Ash", "/tasks")
    assert "of you" not in words(pages) and "both" not in words(pages)


# ----- HH10: a question for more than one, on any surface ---------------------------------------

FULL = "How full should the feeders be?"


async def ask(house: House, name: str, who: str = "") -> list[str]:
    house.primary.queue_tool_call(
        "flag_expectation_conflict",
        {
            "topic": "How full the feeders should be", "question": FULL,
            "option_a": "Half full", "option_b": "To the top", "who": who,
        },
    )  # fmt: skip
    house.primary.queue_text("")
    return await house.say(name, "We don't agree on how full the feeders should be")


def shown(house: House, name: str) -> str:
    return next(t for t in reversed(house.inbox(name)) if FULL in t)


def outcome(house: House) -> str | None:
    return house.store.db.scalar("SELECT outcome FROM liaison_items WHERE kind = 'alignment'")


async def test_a_question_for_everyone_in_their_own_chats(triad: House) -> None:
    said = await ask(triad, "Ada")
    assert "I've asked you all, each in your own chat." in said
    for name in ("Ada", "Bea", "Cal"):
        assert shown(triad, name) == f"A quick one for you all: {FULL}"
    await triad.tap("Bea", "Half full")
    await triad.tap("Cal", "To the top")
    for name in ("Ada", "Bea", "Cal"):  # each copy says so
        assert "So far: Bea: Half full; Cal: To the top. Waiting on Ada." in shown(triad, name)
    await triad.tap("Cal", "Half full")
    await triad.tap("Ada", "Half full")
    assert "You all picked: Half full." in shown(triad, "Bea")
    assert outcome(triad) == "agreed"


async def test_a_question_between_two_leaves_the_third_alone(triad: House) -> None:
    await ask(triad, "Ada", "Ada and Cal")
    assert triad.inbox("Bea") == []
    assert shown(triad, "Cal") == f"A quick one for Ada and Cal: {FULL}"
    await triad.tap("Cal", "Half full")
    await triad.tap("Ada", "To the top")
    assert outcome(triad) == "different"


async def test_one_never_answers_and_it_closes_after_a_week(triad: House) -> None:
    await ask(triad, "Ada")
    await triad.tap("Ada", "Half full")
    await triad.tap("Bea", "Half full")
    await triad.advance(hours=24 * 6)
    await triad.run_periodic("liaison.settle")
    assert outcome(triad) is None
    await triad.advance(hours=25)
    await triad.run_periodic("liaison.settle")
    closed = "It's been a week (Ada: Half full; Bea: Half full), so this one's closed."
    assert closed in shown(triad, "Ada") and closed in shown(triad, "Cal")
    assert outcome(triad) == "different"
    assert triad.store.db.scalar("SELECT COUNT(*) FROM rules") == 0


async def test_alone_theres_nobody_to_ask(solo: House) -> None:
    await ask(solo, "Ash")
    assert outcome(solo) is None and not any(FULL in t for t in solo.inbox("Ash"))
