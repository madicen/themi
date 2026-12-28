"""HH6: a task for some of the house, and HH7: the words for however many that is."""

from __future__ import annotations

import pytest

from tests.fixtures.households import House
from tests.scenarios.harness import START
from themi.accounts import SYSTEM, Role
from themi.accounts.together import Together, together
from themi.standard.repeat import parse
from themi.standard.tasks import SHARED_OVERDUE_TEXT
from tools.check_words import in_page, in_python, in_template

TODAY = START.date()


def on(house: House, title: str) -> list[str]:
    return [
        m.name
        for m in house.store.list_members()
        if title in [t.title for t in house.board.open_for(m)]
    ]


def ids(house: House, *names: str) -> set[int]:
    return {house.member(n).id for n in names}


async def shared_by(house: House, title: str, *names: str):
    task = await house.task("Ada", title)
    return await house.board.make_either(task.id, ids(house, *names))


async def test_only_its_people_have_it_and_are_asked(triad: House) -> None:
    task = await shared_by(triad, "Descale the kettle", "Bea", "Cal")
    assert on(triad, "Descale the kettle") == ["Bea", "Cal"]
    assert task.assignee in ids(triad, "Bea", "Cal")  # not Ada, who isn't among them
    assert triad.board.whose_list(task) == "Bea's and Cal's lists"
    await triad.advance(hours=3)
    assert any("kettle" in t for t in triad.inbox("Cal"))
    assert not any("kettle" in t for t in triad.inbox("Ada"))
    await triad.board.complete(task.id, triad.member("Cal"))
    assert on(triad, "Descale the kettle") == []
    lately = {
        m.name: [t.title for t, _ in triad.board.done_lately(m)] for m in triad.store.list_members()
    }
    assert lately == {"Ada": [], "Bea": ["Descale the kettle"], "Cal": ["Descale the kettle"]}


async def test_all_of_them_is_everyone(triad: House) -> None:
    task = await shared_by(triad, "Sweep up", "Ada", "Bea", "Cal")
    assert not task.for_some and triad.board.whose_list(task) == "everyone's lists"
    with pytest.raises(ValueError):
        await triad.board.make_either(task.id, {999})


async def test_given_away_it_forgets_them(triad: House) -> None:
    task = await shared_by(triad, "Sweep up", "Bea", "Cal")
    task = await triad.board.reassign(task.id, triad.member("Ada"))
    assert (task.for_some, task.people, on(triad, "Sweep up")) == (False, frozenset(), ["Ada"])
    task = await triad.board.reassign(task.id, None, shared=True)
    assert on(triad, "Sweep up") == ["Ada", "Bea", "Cal"]


async def test_overdue_it_goes_to_those_two_and_back_to_its_owner(triad: House) -> None:
    ada = triad.member("Ada")
    task = await triad.task("Ada", "Clean the hob")
    task = await triad.board.set_schedule(
        task.id,
        ada,
        repeat=parse("every 3 days", TODAY),
        escalate_days=5,
        escalate_to="both",
        people=ids(triad, "Bea"),
    )
    assert on(triad, "Clean the hob") == ["Ada"]
    assert "it goes to Ada and Bea" in triad.board.summary(task)
    await triad.advance(hours=24 * 6)
    await triad.board.check_schedules()
    assert on(triad, "Clean the hob") == ["Ada", "Bea"]
    await triad.advance(hours=3)
    start = SHARED_OVERDUE_TEXT.split("{title}")[0].format(all_of_you="Ada and Bea")
    assert any(t.startswith(start) for t in triad.inbox("Bea"))
    assert not any("hob" in t for t in triad.inbox("Cal"))
    await triad.board.complete(task.id, triad.member("Bea"))
    assert on(triad, "Clean the hob") == ["Ada"]


async def test_someone_leaving_goes_from_it(triad: House) -> None:
    task = await shared_by(triad, "Sweep up", "Bea", "Cal")
    triad.store.db.execute("DELETE FROM members WHERE id = ?", (triad.member("Cal").id,))
    assert triad.board.get(task.id).people == ids(triad, "Bea")


@pytest.mark.parametrize(
    ("names", "words"),
    [
        ("A", ("you", "you", "you", "your list", "Chores")),
        ("AB", ("either of you", "both of you", "you both", "both lists", "Either of you")),
        ("ABC", ("any of you", "all of you", "you all", "everyone's lists", "Any of you")),
    ],
)
def test_the_words_by_number(names: str, words: tuple[str, ...]) -> None:
    who = Together(tuple(names))
    assert (who.any_of_you, who.all_of_you, who.you_all, who.lists, who.heading) == words


def test_the_words_for_a_few(triad: House) -> None:
    few = together(triad.store, ids(triad, "Ada", "Cal"))
    assert (few.any_of_you, few.all_of_you) == ("Ada or Cal", "Ada and Cal")
    assert together(triad.store, ids(triad, "Cal")).lists == "Cal's list"
    triad.store.create_member(SYSTEM, "Dov", Role.MEMBER)
    assert together(triad.store).any_of_you == "any of you"


def test_the_lint_finds_them() -> None:
    assert in_python('"""Either of you."""\nx = "for both of you"\n') == [(2, "both of you")]
    assert in_python('x = "you both"  # words-ok: two answered\n') == []
    assert in_python('x = "ask Erin"  # Michael said\n') == [(1, "Erin")]
    assert in_template('# Erin\nx = "Michael"\n') == [(2, "Michael")]
    assert in_page("<p>\n{# you both #}\nOn both lists</p>") == [(3, "On both lists")]
