"""F69a (Michael, 2026-11-30): the family chooses which lists the strip at the foot of the wall
shows, which are pinned first, and their order. Before, only Groceries and the two oldest
household lists with something open ever showed. The scenario's day is Wednesday 21 October
2026, 9 am, Los Angeles."""

from __future__ import annotations

import re

from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_list_views import get, post
from tests.integration.test_wall_screen import screen, wall, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import SYSTEM
from themi.core import keys
from themi.standard.lists import NamedList
from themi_home.wall_lists import WallLists
from themi_home.wall_view import WallSettings, WallView

__all__ = ["wall"]  # the fixture


def make(s: Scenario, name: str, items: list[str], *, personal: bool = False) -> NamedList:
    lists = s.app.services.get(keys.lists)
    nl = lists.create(s.member("Erin"), name, personal=personal)
    if items:
        lists.add(nl, items, s.member("Erin"))
    return lists.reload(nl)


def four(s: Scenario) -> list[NamedList]:
    """Groceries with milk, and four household lists, oldest first."""
    s.app.services.get(keys.groceries).add(["milk"], by=s.member("Erin"))
    return [
        make(s, "Things to cook", ["Lemon chicken"]),
        make(s, "Hardware store", ["Furnace filter", "AA batteries"]),
        make(s, "Packing for Tahoe", ["Snow boots"]),
        make(s, "Birthday party", ["Balloons"]),
    ]


def names(s: Scenario) -> list[str]:
    return [small.name for small in WallView(s.app.services).smalls()]


def change(s: Scenario, key: str, op: str) -> None:
    people = WallView(s.app.services).people()
    assert WallLists(s.app.services).change(people, key, op, people[0])


def key(nl: NamedList) -> str:
    return f"list:{nl.id}"


ALL = ["Groceries", "Things to cook", "Hardware store", "Packing for Tahoe", "Birthday party"]


def test_nothing_chosen_is_groceries_pinned_then_every_list_oldest_first(wall: Scenario) -> None:
    four(wall)
    smalls = WallView(wall.app.services).smalls()
    assert [small.name for small in smalls] == ALL  # a third and fourth list reach the wall
    assert [small.pinned for small in smalls] == [True, False, False, False, False]
    assert smalls[0].key == "groceries"


def test_turning_one_off_drops_it_and_on_brings_it_back(wall: Scenario) -> None:
    hardware = four(wall)[1]
    change(wall, key(hardware), "show")
    assert "Hardware store" not in names(wall)
    change(wall, key(hardware), "show")
    assert names(wall) == ALL


def test_pinning_moves_it_ahead_of_the_unpinned_in_their_order(wall: Scenario) -> None:
    lists = four(wall)
    change(wall, key(lists[3]), "pin")
    assert names(wall) == ["Groceries", "Birthday party", *ALL[1:4]]
    change(wall, "groceries", "pin")  # unpinned, it goes back among the rest
    assert names(wall) == ["Birthday party", *ALL[:4]]


def test_up_and_down_reorder(wall: Scenario) -> None:
    lists = four(wall)
    change(wall, key(lists[2]), "up")
    assert names(wall) == ["Groceries", "Things to cook", "Packing for Tahoe", "Hardware store",
                           "Birthday party"]  # fmt: skip
    change(wall, key(lists[0]), "down")
    assert names(wall)[1:3] == ["Packing for Tahoe", "Things to cook"]
    people = WallView(wall.app.services).people()
    assert not WallLists(wall.app.services).change(people, "groceries", "up", people[0])


def test_a_new_list_arrives_shown_and_last_and_a_deleted_ones_row_goes(wall: Scenario) -> None:
    lists = four(wall)
    change(wall, key(lists[3]), "up")  # a choice is saved
    make(wall, "Gift wrap", ["Tape"])
    assert names(wall)[-1] == "Gift wrap"
    wall.app.services.get(keys.lists).delete(lists[0])
    assert "Things to cook" not in names(wall)
    change(wall, "groceries", "down")  # the next change drops its row
    keys_kept = {r["key"] for r in wall.app.db.query("SELECT key FROM wall_strip_lists")}
    assert key(lists[0]) not in keys_kept and len(keys_kept) == 5


def test_skip_empty_lists(wall: Scenario) -> None:
    make(wall, "Gift ideas", [])
    assert names(wall) == ["Groceries"]  # Groceries always shows; an empty list waits
    wall.app.store.save_household(SYSTEM, WallSettings, skip_empty_lists=False)
    assert names(wall) == ["Groceries", "Gift ideas"]


async def test_a_personal_list_and_a_purpose_list_are_never_offered(wall: Scenario) -> None:
    """F80d changed this on purpose: Things to Buy is offered now (WALL_PURPOSES), so the
    purpose list here is one with a made-up purpose, which still never is."""
    make(wall, "Erin's secret", ["a gift"], personal=True)
    other = make(wall, "Medical receipts", ["Lamp"])
    wall.app.db.execute("UPDATE lists SET purpose = 'receipts' WHERE id = ?", (other.id,))
    four(wall)
    sheet = (await get(wall, "/wall/view/lists")).text
    page = await screen(wall)
    assert "Erin&#39;s secret" not in sheet and "Erin's secret" not in sheet
    assert "secret" not in page and "Lamp" not in page and "Lamp" not in sheet
    offered = WallLists(wall.app.services).offered(WallView(wall.app.services).people())
    assert all(o.named is None or (not o.named.personal and o.named.purpose is None)
               for o in offered)  # fmt: skip
    assert (await get(wall, f"/wall/view/list/list/{other.id}")).text == ""


# ----- F80d (bug #323): Things to Buy can be on the wall --------------------------------------


def things_to_buy(s: Scenario, items: list[str]) -> NamedList:
    lists = s.app.services.get(keys.lists)
    buy = lists.things_to_buy(s.member("Erin"))
    lists.add(buy, items, s.member("Husband"))
    return lists.reload(buy)


def test_bug_323_things_to_buy_is_on_the_wall_after_groceries(wall: Scenario) -> None:
    buy = things_to_buy(wall, ["Mimi food", "AA batteries"])
    four(wall)
    smalls = WallView(wall.app.services).smalls()
    assert [s.name for s in smalls][:2] == ["Groceries", "Things to Buy"]
    people = WallView(wall.app.services).people()
    strip = WallLists(wall.app.services)
    offered = next(o for o in strip.offered(people) if o.key == key(buy))
    page_rows = [r.name for r in strip.card_rows(offered, clock.now())]
    assert page_rows == ["Mimi food", "AA batteries"]  # names only
    change(wall, key(buy), "pin")
    change(wall, key(buy), "show")
    assert "Things to Buy" not in names(wall)


def test_bug_323_chosen_before_it_comes_after_groceries_not_last(wall: Scenario) -> None:
    lists = four(wall)
    change(wall, key(lists[3]), "up")  # the family chose before Things to Buy was offered
    things_to_buy(wall, ["Mimi food"])
    assert names(wall)[:2] == ["Groceries", "Things to Buy"]
    change(wall, key(lists[0]), "down")  # the next change keeps it where it is
    assert names(wall)[:2] == ["Groceries", "Things to Buy"]


async def test_bug_323_its_view_ticks_and_adds_as_telegram_does(wall: Scenario) -> None:
    buy = things_to_buy(wall, ["Mimi food"])
    path = f"/wall/view/list/list/{buy.id}"
    view = (await get(wall, path)).text
    assert "Things to Buy" in view and "Mimi food" in view
    item = buy.open_items[0]
    await post(wall, path, op="tick", id=str(item.id))
    lists = wall.app.services.get(keys.lists)
    assert not lists.reload(buy).open_items  # Lists.tick: the same as tick_list_items
    await post(wall, path, op="add", text="Light bulbs")
    assert [i.name for i in lists.reload(buy).open_items] == ["Light bulbs"]
    assert wall.app.services.get(keys.buying).kind_of("Light bulbs") == "other"


async def test_choose_lists_is_after_the_cards_and_opens_the_sheet(wall: Scenario) -> None:
    four(wall)
    page = await screen(wall)
    strip = page[page.index('id="wall-smalls"') :]
    assert 'hx-get="/wall/view/lists"' in strip
    assert "Choose lists 5 on the wall" in words(strip)
    sheet = words((await get(wall, "/wall/view/lists")).text)
    assert "Lists at the bottom" in sheet and "Household lists · 5 on the wall" in sheet
    assert "Groceries 1 item Pinned" in sheet
    assert "Things to cook 1 idea Pin" in sheet and "Hardware store 2 items Pin" in sheet


async def test_the_sheet_turns_a_list_off_and_the_strip_reloads(wall: Scenario) -> None:
    hardware = four(wall)[1]
    response = await post(wall, "/wall/view/lists", op="show", key=key(hardware))
    assert response.headers["HX-Trigger"] == "wall-refresh"
    assert "Hardware store 2 items · not on the wall" in words(response.text)
    assert "Household lists · 4 on the wall" in words(response.text)
    assert "Hardware store" not in names(wall)
    switch = re.search(r'aria-checked="(\w+)" aria-label="Show Hardware store', response.text)
    assert switch and switch[1] == "false"
    skipped = await post(wall, "/wall/view/lists", op="skip")
    assert 'aria-checked="false" aria-label="Skip empty lists"' in skipped.text
    assert not wall.app.store.household(WallSettings).skip_empty_lists


async def test_the_wall_frames_page_saves_the_same_choices(wall: Scenario) -> None:
    lists = four(wall)
    async with web_client(wall) as phone:
        csrf = await sign_in(wall, phone, "Erin")
        frames = (await phone.get("/wall/frames")).text
        assert "Lists at the foot of the wall" in frames
        response = await phone.post(
            "/wall/frames/lists", data={"csrf": csrf, "change": f"{key(lists[3])}:pin"}
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/wall/frames#lists"
        frames = (await phone.get("/wall/frames")).text
    assert "Birthday party</strong> · pinned" in frames
    assert names(wall)[:2] == ["Groceries", "Birthday party"]
