"""F70f (Michael, 1 Dec: "add dragging items between lists and reordering on the main page,
just like how the drilled in pages have it for tasks"): on the home screen's columns a chore or
to-do is held and dropped in its own column (its order), in another person's (theirs now, at
that place), in Together (the family's, at that place), or on Delete (with Undo; a repeating
chore asks first). The scenario's day is Wednesday 21 October 2026, 9 am, Los Angeles."""

from __future__ import annotations

import re

from tests.integration.test_wall_list_views import post
from tests.integration.test_wall_screen import column, screen, task, wall
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from themi.core import keys

__all__ = ["wall"]  # the fixture

URL = "/wall/columns/move"


def titles(col: str, heading: str) -> list[str]:
    """The open items' titles under a section's heading in a column's HTML."""
    part = col[col.index(f">{heading}<") :]
    end = part.find("<h3", 1)
    part = part if end < 0 else part[:end]
    return re.findall(r'<span class="wall-title">([^<]+)</span>', part)


async def move(s: Scenario, **form: str) -> str:
    return (await post(s, URL, **form)).text


def erin(s: Scenario) -> str:
    return f"m{s.member('Erin').id}"


def husband(s: Scenario) -> str:
    return f"m{s.member('Husband').id}"


async def test_the_columns_rows_can_be_held_and_dropped(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    page = await screen(wall)
    assert f'data-moves="{URL}"' in page and 'data-moves-target="#wall-columns"' in page
    col = column(page, erin(wall))
    assert f'data-drag="todos" data-task="{vet.id}"' in col
    assert 'data-drop="todos"' in col and 'data-drop="chores"' in col  # an empty one waits
    assert f'data-to="{wall.member("Erin").id}"' in page and 'data-to="family"' in page
    assert 'class="drag-delete wall-drop-delete"' in page


async def test_in_its_own_column_it_takes_its_place(wall: Scenario) -> None:
    vet, _, gate = [await task(wall, "Erin", t) for t in ("Vet", "Mail", "Gate")]
    shown = await move(wall, task=str(gate.id), to=str(wall.member("Erin").id),
                       before=str(vet.id))  # fmt: skip
    assert titles(column(shown, erin(wall)), "To-do") == ["Gate", "Vet", "Mail"]
    page = (await get(wall, f"/wall/view/person/{wall.member('Erin').id}")).text
    assert page.index("Gate") < page.index("Vet") < page.index("Mail")  # her page too


async def test_to_someone_else_at_a_place_and_they_hear(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    keys_, roof = [await task(wall, "Husband", t) for t in ("Keys", "Roof")]
    him = wall.member("Husband")
    shown = await move(wall, task=str(vet.id), to=str(him.id), before=str(roof.id))
    board = wall.app.services.get(keys.taskboard)
    assert board.get(vet.id).assignee == him.id
    assert titles(column(shown, husband(wall)), "To-do") == ["Keys", "Vet", "Roof"]
    assert "Vet" not in column(shown, erin(wall))
    await wall.app.outbox.flush()
    assert any("Vet" in t for t in wall.inbox("Husband"))  # told, as a reassignment
    assert keys_.id


async def test_to_together_its_the_familys_at_that_place(wall: Scenario) -> None:
    bins = await task(wall, "Erin", "Bins", both="shared")
    mail = await task(wall, "Erin", "Mail")
    shown = await move(wall, task=str(mail.id), to="family", before=str(bins.id))
    board = wall.app.services.get(keys.taskboard)
    assert board.get(mail.id).shared
    assert titles(column(shown, "together"), "Family to-do") == ["Mail", "Bins"]


async def test_from_together_to_a_person_its_theirs_alone(wall: Scenario) -> None:
    bins = await task(wall, "Erin", "Bins", both="shared")
    him = wall.member("Husband")
    shown = await move(wall, task=str(bins.id), to=str(him.id), before="")
    moved = wall.app.services.get(keys.taskboard).get(bins.id)
    assert moved.assignee == him.id and not moved.shared
    assert titles(column(shown, husband(wall)), "To-do") == ["Bins"]


async def test_on_delete_it_goes_and_undo_brings_it_back(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    gone = await move(wall, op="delete", task=str(vet.id))
    board = wall.app.services.get(keys.taskboard)
    assert board.get(vet.id).status == "cancelled"
    assert "Vet deleted." in gone and 'data-undo-for="8"' in gone and ">Undo</button>" in gone
    back = await move(wall, op="undo_delete", task=str(vet.id))
    assert board.get(vet.id).status == "open"
    assert "Vet" in titles(column(back, erin(wall)), "To-do")


async def test_a_repeating_chore_on_delete_asks_first(wall: Scenario) -> None:
    chore = await task(wall, "Erin", "Clean the bird cage", chore=True, due=wall.today())
    asked = await move(wall, op="delete", task=str(chore.id))
    board = wall.app.services.get(keys.taskboard)
    assert board.get(chore.id).status == "open"
    assert "Clean the bird cage repeats. Stop it repeating, or just this time?" in re.sub(
        r"\s+", " ", re.sub(r"<[^>]+>", " ", asked)
    )
    assert ">Stop it repeating</button>" in asked and ">Just this time</button>" in asked
    assert ">Keep it</button>" in asked
    await move(wall, op="stop", task=str(chore.id))
    assert board.get(chore.id).status == "cancelled"


async def test_a_task_not_on_the_columns_isnt_moved(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet", off_displays=True)
    await move(wall, task=str(vet.id), to=str(wall.member("Husband").id), before="")
    assert wall.app.services.get(keys.taskboard).get(vet.id).assignee == wall.member("Erin").id
