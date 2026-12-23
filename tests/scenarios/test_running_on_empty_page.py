"""WS13: "When I'm running on empty" as four cards with counts and a line that sums it up. A
line moves to another card in one tap, with Undo; a medicine never goes to Can wait; something
can be added to any card; what comes to you when the partner rests is right below."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import httpx

from tests.fixtures.web import sign_in, undo_of
from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout_plan import chore, parts, plan
from themi.accounts import Member
from themi.standard.burnout_plan import PAGE
from themi.web.burnout_pages import summing_up


def text(page: str) -> str:
    return page.replace("&#39;", "'")


def card(page: str, part: str) -> str:
    start = page.index(f'id="{part}"')
    return page[start : page.index("</section>", start)]


def move_menu(page: str, line: int) -> str:
    start = page.index(f'id="line-{line}"')
    start = page.index('class="move-menu"', start)
    return page[start : page.index("</details>", start)]


def line_id(scenario: Scenario, words: str, name: str = "Erin") -> int:
    return next(x.id for x in plan(scenario).lines(scenario.member(name)) if x.words == words)


async def test_four_cards_with_counts_and_the_line_on_top(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    await sign_in(scenario, site, "Erin")
    plan(scenario).make(erin)
    added = [("me", "Therapy on Thursdays"), ("partner", "School lunches"), ("short", "Laundry"),
             ("rest", "The bins"), ("rest", "Mow the lawn")]  # fmt: skip
    for part, words in added:
        plan(scenario).add(erin, part, words)
    page = text((await site.get(PAGE)).text)
    for part, title in (("me", "Still comes to you"), ("partner", "Goes to Husband"),
                        ("short", "A shorter version"), ("rest", "Can wait")):  # fmt: skip
        assert f"{title} <span" in card(page, part), part
        assert f'class="card plan-card plan-{part}"' in page
    lines = plan(scenario).lines(erin)
    rest = sum(1 for x in lines if x.part == "rest")
    assert f'<span class="plan-count">{rest}</span>' in card(page, "rest")
    assert '<p class="page-line">On a burnout day, ' in page


def test_the_summing_up_line() -> None:
    sam = cast(Member, SimpleNamespace(name="Sam"))  # only the name is read
    counts = {"me": 3, "partner": 2, "short": 1, "rest": 4}
    assert summing_up(counts, sam) == (
        "On a burnout day, 3 things still come to you, 2 go to Sam, 1 is done smaller and 4 wait."
    )
    assert summing_up({"me": 1, "partner": 1, "short": 0, "rest": 0}, sam) == (
        "On a burnout day, 1 thing still comes to you and 1 goes to Sam."
    )
    assert summing_up({"me": 0, "partner": 3, "short": 0, "rest": 0}, None) == (
        "On a burnout day, nothing still comes to you."
    )


async def test_a_move_and_its_undo(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    csrf = await sign_in(scenario, site, "Erin")
    plan(scenario).add(erin, "short", "Laundry", "one load, unfolded")
    laundry = line_id(scenario, "Laundry")
    page = (await site.get(PAGE)).text
    row = move_menu(page, laundry)
    assert f'action="{PAGE}/{laundry}/move"' in row and 'name="part" value="rest"' in row
    moved = await site.post(f"{PAGE}/{laundry}/move", data={"csrf": csrf, "part": "rest"})
    assert moved.headers["location"] == f"{PAGE}#rest"
    assert parts(scenario)["Laundry"][0] == "rest"
    page = text((await site.get(moved.headers["location"])).text)
    assert "Moved Laundry to Can wait." in page
    action, fields = undo_of(page)
    assert action == f"{PAGE}/{laundry}/move" and fields["part"] == "short"
    await site.post(action, data={"csrf": csrf, **fields})
    assert parts(scenario)["Laundry"] == ("short", "one load, unfolded")  # its short kept


async def test_a_medicine_cant_wait(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    csrf = await sign_in(scenario, site, "Erin")
    plan(scenario).add(erin, "me", "Evening pills")
    pills = line_id(scenario, "Evening pills")
    page = (await site.get(PAGE)).text
    row = move_menu(page, pills)
    assert 'value="rest"' not in row and 'value="short"' in row
    edit = page[page.index(f'id="line-{pills}"') :]
    edit = edit[edit.index('<select name="part">') : edit.index("</select>")]
    assert 'value="rest"' not in edit  # nor in the row's own form
    refused = await site.post(f"{PAGE}/{pills}/move", data={"csrf": csrf, "part": "rest"})
    assert parts(scenario)["Evening pills"][0] == "me"
    page = text((await site.get(refused.headers["location"])).text)
    assert "A medicine still comes to you; it can't wait." in page
    forged = {"csrf": csrf, "words": "Evening pills", "part": "rest", "short": ""}
    await site.post(f"{PAGE}/{pills}", data=forged)
    assert parts(scenario)["Evening pills"][0] == "me"
    medicines = card(page, "me")
    assert 'id="medicines"' in medicines
    start = medicines.index('id="medicines"')
    assert "move-menu" not in medicines[start : medicines.index("</div>", start)]


async def test_adding_to_any_card(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get(PAGE)).text
    for part, words in (("me", "Therapy"), ("partner", "School lunches"), ("short", "Dishes"),
                        ("rest", "The bins")):  # fmt: skip
        assert f'<input type="hidden" name="part" value="{part}">' in card(page, part)
        added = await site.post(f"{PAGE}/add", data={"csrf": csrf, "part": part, "words": words})
        assert added.headers["location"] == f"{PAGE}#{part}"
        assert parts(scenario)[words][0] == part


async def test_the_partners_side_right_below_in_their_pronouns(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    await chore(scenario, "Laundry")
    plan(scenario).add(erin, "partner", "School lunches")
    await sign_in(scenario, site, "Husband")
    page = text((await site.get(PAGE)).text)
    below = page[page.index(f'id="theirs-{erin.id}"') :]
    assert "When Erin's running on empty" in below and "School lunches" in below
    assert erin.spoken("While she rests, these come to you, and anything of hers") in below
    assert page.index('class="plan-cards"') < page.index(f'id="theirs-{erin.id}"')
    assert "Laundry" not in below  # only what goes to him
    assert husband.id != erin.id
