"""F88 (Michael): by day the baby card is as quiet as Together's other rows; at night it's
bigger, to be read across the room. F93: two short rows, with icons for buttons.
Skipped without Chrome."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable
from datetime import timedelta

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_columns_drag_browser import home
from tests.integration.test_wall_night import at
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, baby_logs
from tests.scenarios.test_baby_wall import post_tap
from themi import clock
from themi.localtime import to_utc_iso
from themi_home.baby_doses import ChildMedicines

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


# The wall's font is whatever the device has, and they differ in width: its own, and a wide one.
FONTS = ["", "DejaVu Sans"]


async def look(tab: Tab, selector: str) -> dict[str, str]:
    return json.loads(await tab.value(
        f"(function () {{ var s = getComputedStyle(document.querySelector({json.dumps(selector)}));"
        " return JSON.stringify({border: s.borderTopWidth, back: s.backgroundColor,"
        " size: s.fontSize, weight: s.fontWeight}); })()"
    ))  # fmt: skip


@pytest.mark.parametrize("font", FONTS)
async def test_f88_the_day_card_looks_like_a_row(wall: Scenario, font: str) -> None:
    allie = allie_as_a_baby(wall)
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=wall.member("Erin"))
    await task(wall, "Erin", "Vet")
    clock.advance(timedelta(minutes=11))
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value(  # a row in the card's own column: each column has its colour
            "document.querySelector('#wall-columns .wall-baby').insertAdjacentElement('afterend',"
            " document.querySelector('#wall-columns .wall-entry').cloneNode(true)).id = 'row'; true"
        )
        row = await look(tab, "#row .wall-item")
        title = await look(tab, "#row .wall-title")
        card, name = [
            await look(tab, f"#wall-columns {part}") for part in (".wall-baby", ".wall-baby-name")
        ]
        assert (card["border"], card["back"]) == ("0px", row["back"])
        assert name["size"] == title["size"]
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert await tab.value(MISFITS) == ""


# Each button at least 44px, nothing cut off or running out of the card, and the card short.
MISFITS = """(function () {
  var card = document.querySelector('#wall-columns .wall-baby');
  var box = card.getBoundingClientRect(), bad = [];
  if (box.height >= 130) bad.push('card ' + box.height + 'px tall');
  card.querySelectorAll('button').forEach(function (b) {
    var r = b.getBoundingClientRect();
    if (r.height < 43.9 || r.width < 43.9 || r.right > box.right)
      bad.push('button ' + b.textContent.trim() + ' ' + r.width + 'x' + r.height);
  });
  card.querySelectorAll('*').forEach(function (e) {
    if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline')
      bad.push(e.textContent.trim() + ' needs ' + e.scrollWidth + ', has ' + e.clientWidth);
  });
  return bad.join('; ');
})()"""


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("ask", ["", "feed", "diaper"])
async def test_f93_two_short_rows_at_their_longest(wall: Scenario, ask: str, font: str) -> None:
    allie = allie_as_a_baby(wall)
    logs = baby_logs(wall)
    at(wall, 12, 50)
    now = clock.now()
    for hours, amount in ((8, "2.5oz"), (6, "6oz"), (0.2, "4.5oz")):
        logs.log(allie.id, "feed", {"amount": amount}, at=now - timedelta(hours=hours))
    logs.log(allie.id, "diaper", {"diaper": "wet"}, at=now - timedelta(minutes=10))
    logs.log(allie.id, "wake", at=now - timedelta(hours=11, minutes=45))
    clock.advance(timedelta(minutes=11))  # past Undo
    html = await post_tap(wall, child=str(allie.id), ask=ask) if ask else await screen(wall)
    card = re.search(r'<div class="wall-baby.*?<!-- /baby -->', html, re.S)
    assert card is not None
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value(
            "document.querySelector('#wall-columns .wall-baby').outerHTML ="
            f" {json.dumps(card[0])}; true"
        )
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert await tab.value(MISFITS) == ""


async def test_f92_her_initial_can_be_read_at_night(wall: Scenario) -> None:
    allie = allie_as_a_baby(wall)
    at(wall, 23, 33)
    baby_logs(wall).log(allie.id, "sleep", by=wall.member("Erin"))
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value("document.body.classList.add('night'); true")
        ink = (
            "(function (s) { return getComputedStyle(document.querySelector('#wall-night ' + s))"
            ".color; })"
        )
        assert await tab.value(f"{ink}('.wall-baby-initial')") == await tab.value(
            f"{ink}('.wall-baby-pill')"
        )


async def test_f91_how_much_outlasts_the_refresh_but_not_for_ever(wall: Scenario) -> None:
    allie = allie_as_a_baby(wall)
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=wall.member("Erin"))
    await task(wall, "Erin", "Vet")  # `home` waits for a to-do
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)

        async def waits(part: str) -> bool:
            """Whether the part's own refresh is put off."""
            return await tab.value(
                "!document.dispatchEvent(new CustomEvent('htmx:beforeRequest', {cancelable: true,"
                f" detail: {{elt: document.getElementById({json.dumps(part)})}}}}))"
            )

        for part in ("wall-columns", "wall-night"):
            assert not await waits(part)
            await tab.value(
                f"var asks = document.getElementById({json.dumps(part)});"
                "asks.insertAdjacentHTML('beforeend', '<div data-hold-for=\"0.5\"></div>');"
                "asks.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
            )
            assert await waits(part)
            assert await until(lambda p=part: _not(waits(p)), 3)


async def _not(check: Awaitable[bool]) -> bool:
    return not await check


@pytest.mark.parametrize("font", FONTS)
async def test_kb11_the_card_opens_below_itself_and_fits(wall: Scenario, font: str) -> None:
    """Closed it's the size it was; opened, its first rows stay where they were."""
    at(wall, 12, 50)
    allie = allie_as_a_baby(wall)
    logs, now = baby_logs(wall), clock.now()
    logs.log(allie.id, "diaper", {"diaper": "both"}, at=now - timedelta(hours=26))
    logs.log(allie.id, "feed", {"amount": "4.5oz"}, at=now - timedelta(minutes=12))
    logs.log(allie.id, "wake", at=now - timedelta(minutes=45))
    clock.advance(timedelta(minutes=11))
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        tall = "document.querySelector('#wall-columns .wall-baby').getBoundingClientRect().height"
        row = "document.querySelector('#wall-columns .wall-baby-row').getBoundingClientRect().top"
        closed, first = await tab.value(tall), await tab.value(row)
        assert closed < 130
        clock.freeze(now + timedelta(minutes=11))
        picked = to_utc_iso(clock.now().replace(second=0, microsecond=0) - timedelta(hours=2))
        html = await post_tap(
            wall, child=str(allie.id), kind="diaper", diaper="both", open="1", at=picked
        )
        clock.resume()
        await tab.value(
            f"document.querySelector('#wall-columns').innerHTML = {json.dumps(html)}; true"
        )
        assert await tab.value(f"{tall} > {closed} + 100")
        assert abs(await tab.value(row) - first) < 1
        assert await tab.value(MISFITS.replace(">= 130", ">= 480")) == ""


async def they_fit(s: Scenario, page: str, font: str, drawn: list[str]) -> None:
    """Each way the opened card can be drawn, in the wall's column: nothing cut off."""
    clock.resume()
    async with page_in_chrome(s, s.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        for html in drawn:
            await tab.value(
                f"document.querySelector('#wall-columns').innerHTML = {json.dumps(html)}; true"
            )
            assert await tab.value(MISFITS.replace(">= 130", ">= 480")) == ""


@pytest.mark.parametrize("font", FONTS)
async def test_kb12_her_medicines_fit(wall: Scenario, font: str) -> None:
    at(wall, 12, 50)
    allie = allie_as_a_baby(wall)
    erin, child = wall.member("Erin"), str(allie.id)
    baby_logs(wall).log(allie.id, "wake", at=clock.now() - timedelta(minutes=45))
    medicines = wall.app.services.get(ChildMedicines)
    long = medicines.save(erin, allie.id, "Infant acetaminophen", "2.5ml by syringe", every_hours=6)
    dose = {"medicine": "Infant acetaminophen"}
    one = {"child": child, "open": "1", "medicine": str(long.id)}
    page = await screen(wall)
    drawn = [await post_tap(wall, ask="dose", **one)]
    baby_logs(wall).log(
        allie.id, "dose", dose, at=clock.now() - timedelta(hours=1, minutes=10), by=erin
    )
    drawn += [
        await post_tap(wall, child=child, pick="1", open="1"),
        await post_tap(wall, child=child, ask="meds", open="1"),
        await post_tap(wall, ask="dose", **one),
    ]
    await they_fit(wall, page, font, drawn)


@pytest.mark.parametrize("font", FONTS)
async def test_kb13_away_is_the_size_it_was(wall: Scenario, font: str) -> None:
    at(wall, 12, 50)
    allie, now = allie_as_a_baby(wall), clock.now()
    child, logs = str(allie.id), baby_logs(wall)
    logs.log(allie.id, "feed", {"amount": "4.5oz"}, at=now - timedelta(hours=14))
    logs.log(allie.id, "bath", at=now - timedelta(hours=14))
    where = await post_tap(wall, child=child, ask="away", open="1")
    logs.log(allie.id, "away", {"place": "grandparents'"}, at=now - timedelta(hours=11.8))
    clock.advance(timedelta(minutes=11))
    page = await screen(wall)
    drawn = [
        where,
        await post_tap(wall, child=child, pick="1", open="1"),
        await post_tap(wall, child=child, ask="home"),
    ]
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert await tab.value(MISFITS) == ""  # closed, the usual size
        for html in drawn:
            await tab.value(
                f"document.querySelector('#wall-columns').innerHTML = {json.dumps(html)}; true"
            )
            assert await tab.value(MISFITS.replace(">= 130", ">= 480")) == ""


@pytest.mark.parametrize("font", FONTS)
async def test_kb14_every_way_shes_fed_fits(wall: Scenario, font: str) -> None:
    at(wall, 12, 50)
    allie, logs = allie_as_a_baby(wall), baby_logs(wall)
    child, page = str(allie.id), ""
    drawn = []
    for feed in ({"side": "both"}, {"amount": "120ml"}):  # nursing, then a bottle too
        logs.log(allie.id, "feed", feed, at=clock.now() - timedelta(hours=14))
        page = await screen(wall)
        drawn += [
            await post_tap(wall, child=child, back="1"),
            await post_tap(wall, child=child, ask="feed"),
        ]
    clock.advance(timedelta(minutes=1))
    drawn.append(await post_tap(wall, child=child, kind="feed", side="right"))
    await they_fit(wall, page, font, drawn)
