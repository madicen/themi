"""HH8: "my wife", "him", "we" and "in-laws" in a home of one, two, three or lodgers."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.fixtures.households import House
from tests.scenarios.harness import START
from themi.ai import ToolCall
from themi.core.partner import NotOne, about_partner_at, around, named, who_is
from themi.core.tools import ToolContext
from themi.standard.places import _kin_of
from themi.standard.tasks import TasksPreferences
from themi_home import keys as home_keys

TODAY = START.date()


def meant(house: House, by: str, said: str) -> str | None:
    member = house.member(by)
    found = named(said, member, house.store.list_members(), around(house.store, member))
    return found.name if found is not None else None


def pronouns(house: House, **theirs: str) -> None:
    for name, said in theirs.items():
        house.store.db.execute("UPDATE members SET pronouns = ? WHERE name = ?", (said, name))


async def use(house: House, by: str, said: str, tool: str, **args: object) -> str:
    ctx = ToolContext(house.member(by), house.app.services, request_text=said)
    return (await house.app.services.tools.run(ToolCall("t", tool, args), ctx)).content


def test_the_one_partner_they_fit(triad: House, lodgers: House, solo: House) -> None:
    pronouns(triad, Bea="she", Cal="he")
    assert meant(triad, "Ada", "What's on my wife's plate?") == "Bea"
    assert meant(triad, "Ada", "What's on his plate?") == "Cal"
    assert meant(triad, "Ada", "What has my partner got on?") is None
    assert meant(triad, "Ada", "Does Cal have her keys?") == "Cal"
    assert meant(lodgers, "Dana", "What's on his plate?") == "Eli"  # never the lodger
    assert meant(lodgers, "Finn", "Tell him I'm out") is None
    assert meant(solo, "Ash", "What's on their plate, and hers?") is None


def test_after_a_child_or_someone_else_a_pronoun_is_theirs(triad: House) -> None:
    pronouns(triad, Bea="she", Cal="he")
    assert meant(triad, "Ada", "Theo's got a cold. What does he have today?") is None
    assert meant(triad, "Ada", "My sister called, what's on her plate?") is None
    assert meant(triad, "Ada", "What's on his plate, and is Theo free?") == "Cal"
    said = "Theo's crying and she's exhausted"
    ada = triad.member("Ada")
    everyone = triad.store.list_members()
    beside = around(triad.store, ada)
    assert about_partner_at(said, said.index("exhausted"), ada, everyone, beside)


def test_a_tools_word_for_someone(triad: House, lodgers: House) -> None:
    ada = triad.member("Ada")
    assert who_is("cal", ada, triad.store).name == "Cal"
    assert who_is("me", ada, triad.store) == ada
    with pytest.raises(NotOne, match="could be Bea or Cal"):
        who_is("partner", ada, triad.store)
    with pytest.raises(NotOne, match="nobody called Zed"):
        who_is("Zed", ada, triad.store)
    assert who_is("my husband", lodgers.member("Dana"), lodgers.store).name == "Eli"


async def test_the_tools_ask_which(triad: House) -> None:
    note = {"to": "partner", "message": "Late", "urgency": "whenever"}
    for words, tool, args in (
        ("Tell my partner I am late", "relay_to_partner", note),
        ("Any I could take off my partner?", "tasks_i_could_take", {"whose": "partner"}),
        ("What is on for my partner?", "day_summary", {"date": "", "whose": "partner"}),
    ):
        said = await use(triad, "Ada", words, tool, **args)
        assert "Bea or Cal" in said, (tool, said)


async def test_each_tool_takes_a_name(triad: House) -> None:
    await triad.task("Cal", "Book the vet")
    said = await use(triad, "Ada", "What could I take off Cal's plate?", "tasks_i_could_take",
                     whose="Cal")  # fmt: skip
    assert "Book the vet" in said
    await use(triad, "Ada", "What's on Cal's plate?", "day_summary", date="", whose="Cal")
    assert "Book the vet" in triad.inbox("Ada")[-1]


def new(title: str, to: str) -> dict[str, object]:
    return {
        "title": title, "kind": "physical", "effort": 1, "steps": [], "due_date": "",
        "due_time": "", "from_time": "", "assign_to": to, "check_in": False,
        "importance": "normal",
    }  # fmt: skip


async def test_we_is_who_was_spoken_of_else_who_shares_the_chores(lodgers: House) -> None:
    def on(title: str) -> list[str]:
        everyone = lodgers.store.list_members()
        return [m.name for m in everyone for t in lodgers.board.open_for(m) if t.title == title]

    await use(lodgers, "Dana", "Finn and I need to fix the gate", "create_task",
              **new("Fix the gate", "both"))  # fmt: skip
    assert on("Fix the gate") == ["Dana", "Finn"]
    await use(lodgers, "Dana", "We need to sweep up", "create_task", **new("Sweep up", "both"))
    assert on("Sweep up") == ["Dana", "Eli", "Finn"]
    finn = lodgers.member("Finn")
    lodgers.store.save_preferences(finn, finn.id, TasksPreferences, shares_chores=False)
    await use(lodgers, "Dana", "We need to mop", "create_task", **new("Mop", "both"))
    assert on("Mop") == ["Dana", "Eli"]
    await use(lodgers, "Dana", "Can someone else dust?", "create_task",
              **new("Dust", "someone else"))  # fmt: skip
    assert on("Dust") == ["Eli"]
    for _ in range(3):
        assert lodgers.board.matcher.roomiest("physical", 1).assignee.name != "Finn"


def test_in_laws_are_the_one_partners() -> None:
    family = [(1, "Dana"), (2, "Eli"), (3, "Finn")]
    assert _kin_of("in-laws", 1, family, [2]) == ("parent", 2)
    assert _kin_of("in-laws", 1, family, [2, 3]) == ("parent", None)
    assert _kin_of("in-laws", 1, family) == ("parent", None)


async def test_nights_go_round_three(triad: House) -> None:
    ada = triad.member("Ada")
    theo = triad.child("Theo")
    triad.app.services.get(home_keys.children).turn_on(ada, theo.id, "baby")
    shifts = triad.app.services.get(home_keys.baby_shifts)

    def week(start: date) -> str:
        nights = [shifts.on_shift(start + timedelta(days=n)) for n in range(5)]
        return "".join(m.name[0] for m in nights if m is not None)

    said = await use(triad, "Ada", "take turns", "baby_shift",
                     action="alternate", who="Cal, Ada, Bea", night="tonight")  # fmt: skip
    assert said == "Alternating nights: Cal tonight, you tomorrow, then Bea, and so on."
    assert week(shifts.tonight()) == "CABCA"
    await use(triad, "Ada", "alternate nights", "baby_shift",
              action="alternate", who="", night="tonight")  # fmt: skip
    assert week(shifts.tonight()) == "ABCAB"
    triad.store.db.execute("DELETE FROM baby_shift_turns")  # one made before HH8
    assert week(shifts.tonight()) == "ABABA"
    with pytest.raises(ValueError, match="each once"):
        shifts.alternate(ada, ada, ada, starts=TODAY)
