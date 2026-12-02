"""F69b (Michael, 2026-11-30: the list cards "are just kind of bits of text that aren't
actionable"): a list's card at the foot of the wall shows up to six items as rows to tick,
with how many are left in its head (F70d: no "+N more" line). The scenario's day is Wednesday 21
October 2026, 9 am, Los Angeles."""

from __future__ import annotations

import json
import re
from datetime import timedelta

from tests.integration.test_wall_dishes import cards
from tests.integration.test_wall_list_views import get, post, soup
from tests.integration.test_wall_screen import screen, wall, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi.standard.lists import NamedList

__all__ = ["wall"]  # the fixture

PACKING = ["Snow boots", "Tire chains", "Hand warmers", "Board games", "Sunscreen", "Hats",
           "Gloves", "Cards"]  # fmt: skip


def packing(s: Scenario, items: list[str] = PACKING) -> NamedList:
    lists = s.app.services.get(keys.lists)
    nl = lists.create(s.member("Erin"), "Packing for Tahoe", personal=False)
    lists.add(nl, items, s.member("Erin"))
    return lists.reload(nl)


def card(html: str, name: str) -> str:
    """A list's card, from the whole page or the strip's fragment."""
    found = (
        cards(html)
        if 'id="wall-smalls"' in html
        else re.findall(r'<section[^>]*class="wall-card wall-small[^"]*".*?</section>', html, re.S)
    )
    return next(c for c in found if f'aria-label="{name}"' in c)


def rows(card_html: str) -> list[tuple[str, bool]]:
    """The card's rows: (name, struck through)."""
    return [
        ("done" in classes, name)[::-1]  # type: ignore[return-value]
        for classes, name in re.findall(
            r'class="small-row([^"]*)"[^>]*>.*?<span class="small-item">([^<]+)</span>', card_html
        )
    ]


def item_id(nl: NamedList, name: str) -> str:
    return str(next(i.id for i in nl.items if i.name == name))


async def tap(s: Scenario, key: str, item: str, op: str = "tick") -> str:
    return (await post(s, "/wall/smalls/tap", list=key, id=item, op=op)).text


async def test_six_rows_and_the_head_says_how_many_are_left(wall: Scenario) -> None:
    """F70d (bug #308): no "+N more on the list" line under the rows (the space it kept made
    the strip taller than its rows); the head's count says there are 8, and opens them."""
    nl = packing(wall)
    tahoe = card(await screen(wall), "Packing for Tahoe")
    assert [name for name, _ in rows(tahoe)] == PACKING[:6]
    assert "more on the list" not in words(tahoe) and "small-more" not in tahoe
    assert re.search(r'class="small-left">8<', tahoe)
    head = f'aria-label="Open Packing for Tahoe, 8 left" hx-get="/wall/view/list/list/{nl.id}"'
    assert head in tahoe
    assert tahoe.count(f'hx-get="/wall/view/list/list/{nl.id}"') == 1  # the head


async def test_a_tick_stages_list_tick_and_stays_struck_through_for_a_while(
    wall: Scenario,
) -> None:
    nl = packing(wall, ["Snow boots", "Tire chains"])
    strip = await tap(wall, f"list:{nl.id}", item_id(nl, "Snow boots"))
    action = wall.app.db.one("SELECT * FROM pending_actions ORDER BY id DESC LIMIT 1")
    assert action is not None
    assert action["category"] == "wall_tap" and action["status"] == "done"
    payload = json.loads(action["payload"])
    assert payload["op"] == "list_tick" and payload["by"] == wall.member("Erin").id
    assert action["summary"] == "Snow boots ticked off Packing for Tahoe on the wall"
    tahoe = card(strip, "Packing for Tahoe")
    assert rows(tahoe) == [("Snow boots", True), ("Tire chains", False)]
    assert re.search(r'class="small-left">1<', tahoe)
    assert 'aria-label="Put Snow boots back"' in tahoe
    clock.advance(timedelta(minutes=11))
    assert rows(card(await screen(wall), "Packing for Tahoe")) == [("Tire chains", False)]


async def test_a_second_tap_puts_it_back(wall: Scenario) -> None:
    nl = packing(wall, ["Snow boots", "Tire chains"])
    await tap(wall, f"list:{nl.id}", item_id(nl, "Snow boots"))
    strip = await tap(wall, f"list:{nl.id}", item_id(nl, "Snow boots"), "untick")
    assert rows(card(strip, "Packing for Tahoe")) == [("Snow boots", False), ("Tire chains", False)]
    lists = wall.app.services.get(keys.lists)
    assert len(lists.reload(nl).open_items) == 2


async def test_a_grocery_tick_is_bought_and_its_row_cant_be_put_back(wall: Scenario) -> None:
    groceries = wall.app.services.get(keys.groceries)
    groceries.add(["milk", "eggs"], by=wall.member("Erin"))
    milk = str(next(g.id for g in groceries.needed() if g.name == "milk"))
    strip = await tap(wall, "groceries", milk)
    assert [g.name for g in groceries.needed()] == ["eggs"]
    card_html = card(strip, "Groceries")
    assert rows(card_html) == [("Milk", True), ("Eggs", False)]
    assert '<span class="small-row done">' in card_html  # not a button: no way back
    view = (await get(wall, "/wall/view/list/groceries")).text
    assert "Milk" not in words(view) and "Eggs" in words(view)


async def test_a_tap_on_something_not_there_changes_nothing(wall: Scenario) -> None:
    nl = packing(wall, ["Snow boots"])
    await tap(wall, f"list:{nl.id}", "99999")
    await tap(wall, "list:99999", item_id(nl, "Snow boots"))
    count = wall.app.db.scalar("SELECT COUNT(*) FROM pending_actions WHERE category = 'wall_tap'")
    assert count == 0


async def test_things_to_cook_rows_open_their_dish_and_cant_be_ticked(wall: Scenario) -> None:
    item = soup(wall)
    cook = card(await screen(wall), "Things to cook")
    assert f'hx-get="/wall/view/dish/{item}"' in cook
    assert "small-dish" in cook and 'class="ring"' not in cook
    lists = wall.app.services.get(keys.lists)
    nl = next(n for n in lists.visible(wall.member("Erin")) if n.name == "Things to cook")
    await tap(wall, f"list:{nl.id}", str(item))
    assert len(lists.reload(nl).open_items) == 2


async def test_f69c_the_strip_carries_every_list_the_first_in_the_middle(wall: Scenario) -> None:
    """F69c: every chosen list in a slot, Choose lists last, the first marked as the middle;
    each list's name flat in a tag for when it's a side card."""
    packing(wall, ["Snow boots"])
    soup(wall)
    page = await screen(wall)
    slots = re.findall(r'<div class="flow-slot( middle)?" data-flow-key="([^"]+)"', page)
    names = [k for _, k in slots]
    assert names[0] == "groceries" and names[-1] == "choose"
    assert len(slots) == 4 and [m for m, _ in slots] == [" middle", "", "", ""]
    tags = re.findall(r'<span class="flow-tag-name">([^<]+)</span>', page)
    assert tags == ["Groceries", "Packing for Tahoe", "Things to cook", "Choose lists"]
    assert 'aria-label="Bring Packing for Tahoe to the middle"' in page
