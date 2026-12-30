"""WM1, WM2 (Michael, 2026-12-29: "Popups and closing things right now jump between states"):
how the wall moves, on the real page with its own scripts and htmx, served for real, in a
headless Chrome. Every move is paused as it starts (`HOLD`) and ended by the test, so nothing
here waits on a time or races one. Skipped without Chrome."""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest

from tests.fixtures.chrome import CHROME, Tab, blank_tab, serving, until
from tests.integration.test_wall_alerts import kitchen
from tests.integration.test_wall_flow_browser import lists
from tests.integration.test_wall_night import at
from tests.integration.test_wall_person_drag_browser import centre, finger, mouse
from tests.integration.test_wall_screen import task, wall
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home import keys
from themi_home.wall_devices import WALL_COOKIE, WallDevices
from themi_home.wall_view import WallSettings

__all__ = ["kitchen", "wall"]  # the fixtures
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

PORTRAIT, LANDSCAPE, PHONE = (1080, 1920), (1920, 1080), (390, 844)
# each move noted and paused as it starts: what moves, how, for how long
HOLD = """
window.moves = [];
var animate = Element.prototype.animate;
Element.prototype.animate = function (frames, options) {
  var move = animate.call(this, frames, options);
  move.pause();
  window.moves.push({ el: this, move: move, ms: options.duration, frames: frames });
  return move;
};
window.held = function () { return window.moves.filter(function (m) {
  return m.move.playState === 'paused' && document.contains(m.el); }); };
window.finish = function () { window.held().forEach(function (m) { m.move.finish(); }); };
window.seen = function () { return JSON.stringify(window.held().map(function (m) {
  return [m.el.id || m.el.className.split(' ')[0] || m.el.localName, m.ms]; })); };
"""
STILL = """
var real = window.matchMedia;
window.matchMedia = function (q) {
  return /reduced-motion/.test(q) ? { matches: true, addEventListener: function () {} }
    : real.call(window, q);
};
"""
SHEET = "#wall-view .wall-sheet"


@contextlib.asynccontextmanager
async def the_frame(
    s: Scenario, size: tuple[int, int] = PORTRAIT, *, before: str = HOLD, path: str = "/wall"
) -> AsyncIterator[Tab]:
    clock.resume()
    async with serving(s.app) as (web, port), blank_tab(*size) as tab:
        origin = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web), base_url=origin
        ) as client:
            code = s.app.services.get(WallDevices).new_code(s.member("Erin"))
            paired = await client.post("/wall/pair", data={"code": code})
        await tab.call("Network.setCookie", name=WALL_COOKIE,
                       value=paired.cookies[WALL_COOKIE], url=origin)  # fmt: skip
        await tab.call("Page.enable")
        await tab.call("Page.addScriptToEvaluateOnNewDocument", source=before)
        await tab.call("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1],
                       deviceScaleFactor=1, mobile=False)  # fmt: skip
        await tab.call("Page.navigate", url=origin + path)
        assert await until(lambda: tab.value(
            "document.readyState === 'complete' && !!window.themiWallMotion && !!window.htmx"
            " && !!document.querySelector('.wall-screen')"
        ))  # fmt: skip
        yield tab


async def seen(tab: Tab) -> list[list[Any]]:
    """What's moving: [its id or first class, how long]."""
    return json.loads(await tab.value("window.seen()"))


async def finish(tab: Tab) -> None:
    await tab.value("window.finish(); true")
    assert await until(lambda: tab.value("window.held().length === 0"))


async def there(tab: Tab, selector: str) -> bool:
    return bool(await tab.value(f"!!document.querySelector({json.dumps(selector)})"))


async def click(tab: Tab, selector: str) -> None:
    """A tap, once htmx has taken the element up (a moment after it was drawn)."""
    el = f"document.querySelector({json.dumps(selector)})"
    assert await until(lambda: tab.value(
        f"!!{el} && (!{el}.matches('[hx-get], [hx-post]') || 'htmx-internal-data' in {el})"
    ))  # fmt: skip
    await tab.value(f"document.querySelector({json.dumps(selector)}).click(); true")


async def box(tab: Tab, selector: str) -> dict[str, float]:
    return json.loads(await tab.value(
        f"JSON.stringify(document.querySelector({json.dumps(selector)}).getBoundingClientRect())"
    ))  # fmt: skip


async def poll(tab: Tab, part: str) -> None:
    """The part drawn again, as its own poll does, once its answer is in."""
    await tab.value(
        "window.polled = false; document.addEventListener('htmx:afterSettle', function () {"
        " window.polled = true; }, { once: true });"
        f"htmx.ajax('GET', '/wall/part/{part}', {{target: '#wall-{part}'}}); true"
    )
    assert await until(lambda: tab.value("window.polled"))


# ----- WM1: cards and pages ----------------------------------------------------------------


@pytest.mark.parametrize("size", [PORTRAIT, LANDSCAPE])
async def test_a_card_grows_out_of_what_was_tapped_and_goes_back(
    wall: Scenario, size: tuple[int, int]
) -> None:
    async with the_frame(wall, size) as tab:
        opener = ".wall-talk"
        x, y = await centre(tab, opener)
        await click(tab, opener)
        assert await until(lambda: there(tab, SHEET))
        assert await seen(tab) == [["wall-backdrop", 200], ["wall-sheet", 280]]
        # small, and drawn towards the tapped button: that point stays put as it grows
        small = await box(tab, SHEET)
        await finish(tab)
        full = await box(tab, SHEET)
        assert small["width"] == pytest.approx(full["width"] * 0.82, abs=1)
        assert small["left"] - x == pytest.approx((full["left"] - x) * 0.82, abs=1.5)
        assert small["top"] - y == pytest.approx((full["top"] - y) * 0.82, abs=1.5)
        # centred at the end, as it always was
        assert full["left"] + full["width"] / 2 == pytest.approx(size[0] / 2, abs=1)
        assert full["top"] + full["height"] / 2 == pytest.approx(size[1] / 2, abs=1)

        for way in (".sheet-x", ".sheet-back", ".wall-backdrop"):
            if not await there(tab, SHEET):
                await click(tab, opener)
                assert await until(lambda: there(tab, SHEET))
                await finish(tab)
            await click(tab, f"#wall-view {way}")
            assert await tab.value("document.getElementById('wall-view').innerHTML") == ""
            assert await seen(tab) == [["wall-backdrop", 200], ["wall-sheet", 200]]
            leaving = await box(tab, ".wall-leaving .wall-sheet")
            assert leaving["top"] == pytest.approx(full["top"], abs=1)
            # it takes no touches: what's under the finger is the wall
            assert not await tab.value(
                f"!!document.elementFromPoint({size[0] / 2}, {size[1] / 2})"
                ".closest('.wall-leaving')"
            )
            await finish(tab)
            assert not await there(tab, ".wall-leaving")


async def test_a_card_opened_while_one_is_closing_takes_its_place(wall: Scenario) -> None:
    erin = wall.member("Erin").id
    async with the_frame(wall) as tab:
        await click(tab, ".wall-talk")
        assert await until(lambda: there(tab, SHEET))
        await click(tab, "#wall-view .sheet-x")  # closed before it had finished opening
        await click(tab, f"#col-m{erin} .wall-col-head")
        assert await until(lambda: there(tab, "#wall-view .wall-page"))
        await finish(tab)
        assert not await there(tab, ".wall-leaving")
        page = await box(tab, SHEET)
        assert (page["left"], page["top"], page["width"]) == (0, 0, PORTRAIT[0])


async def test_a_page_drawn_again_doesnt_open_again(wall: Scenario) -> None:
    """A tick on a person's page: the row glides, the page stays where it was scrolled to."""
    for n in range(24):
        await task(wall, "Erin", f"Errand number {n}")
    async with the_frame(wall) as tab:
        await click(tab, f"#col-m{wall.member('Erin').id} .wall-col-head")
        assert await until(lambda: there(tab, "#wall-view .wall-page"))
        await finish(tab)
        await tab.value(f"document.querySelector('{SHEET}').scrollTop = 500; true")
        await click(tab, "#wall-view .page-todo .wall-item:not(.done)")
        assert await until(lambda: there(tab, "#wall-view .page-todo .wall-item.done"))
        assert await tab.value(f"document.querySelector('{SHEET}').scrollTop") == 500
        moving = await seen(tab)
        assert moving and not any(name in ("wall-sheet", "wall-backdrop") for name, _ in moving)
        await finish(tab)
        # and with nothing new, nothing moves
        await tab.value("window.moves = []; true")
        await tab.value(
            "htmx.ajax('GET', document.querySelector('#wall-view [data-reload]')"
            ".getAttribute('data-reload'), {target: '#wall-view', swap: 'innerHTML'})"
            ".then(function () { window.again = true; }); true"
        )
        assert await until(lambda: tab.value("window.again === true"))
        assert await tab.value("window.moves.length") == 0


async def test_on_the_phone_a_card_fills_the_screen_and_the_tabs_switch_at_once(
    wall: Scenario,
) -> None:
    async with the_frame(wall, PHONE) as tab:
        await click(tab, ".wall-talk")
        assert await until(lambda: there(tab, SHEET))
        assert ["wall-sheet", 280] in await seen(tab)
        await finish(tab)
        full = await box(tab, SHEET)
        assert (full["left"], full["top"], full["width"]) == (0, 0, PHONE[0])
        await click(tab, "#wall-view .sheet-x")
        await finish(tab)
        await click(tab, '.wall-tab[data-tab="people"]')
        assert await until(lambda: there(tab, "#wall-view .wall-page"))
        assert await seen(tab) == [["wall-sheet", 200]]  # nothing was tapped: it fades in
        await finish(tab)
        await click(tab, '.wall-tab[data-tab="today"]')
        assert not await there(tab, ".wall-leaving") and await seen(tab) == []


async def test_with_less_motion_nothing_moves_and_it_all_still_happens(wall: Scenario) -> None:
    await task(wall, "Erin", "Vet")
    async with the_frame(wall, before=HOLD + STILL) as tab:
        await click(tab, ".wall-talk")
        assert await until(lambda: there(tab, SHEET))
        await click(tab, "#wall-view .sheet-x")
        assert not await there(tab, SHEET) and not await there(tab, ".wall-leaving")
        await click(tab, "#wall-columns .wall-item[data-key]")
        assert await until(lambda: there(tab, "#wall-columns .wall-item.done"))
        assert await tab.value("window.moves.length") == 0


# ----- WM1: the alerts ---------------------------------------------------------------------


def timer(s: Scenario, minutes: int) -> None:
    cooking = s.app.services.maybe(keys.cooking)
    assert cooking is not None and cooking.timers is not None
    cooking.timers.start_alone(s.member("Erin"), minutes)


CARD = "#wall-alerts .wall-alert"
TUCKED = "document.body.classList.contains('alerts-tucked')"
DIMMED = "getComputedStyle(document.getElementById('wall-columns')).opacity"


async def test_an_alert_comes_in_once_and_lifts_away(kitchen: Scenario) -> None:
    async with the_frame(kitchen) as tab:
        timer(kitchen, 6)
        await poll(tab, "alerts")
        moving = await seen(tab)
        assert ["wall-alert", 400] in moving and ["wall-columns", 400] in moving
        assert float(await tab.value(DIMMED)) == 1  # fading back from here
        await finish(tab)
        assert float(await tab.value(DIMMED)) == pytest.approx(0.4)
        await tab.value("window.moves = []; true")
        await poll(tab, "alerts")
        await poll(tab, "alerts")
        assert await tab.value("window.moves.length") == 0
        # over: gone from the page at once, a copy of it lifts away and the wall comes back
        await over(tab)
        assert not await there(tab, CARD) and await there(tab, ".wall-leaving .wall-lifting")
        await finish(tab)
        assert not await there(tab, ".wall-leaving")
        assert float(await tab.value(DIMMED)) == 1


async def over(tab: Tab, left: str = "''") -> None:
    """The alerts' next poll finds none left (or the page's `left`)."""
    await tab.value(
        "(function () { var a = document.getElementById('wall-alerts');"
        " function tell(n) {"
        "  a.dispatchEvent(new CustomEvent(n, {bubbles: true, detail: {target: a}})); }"
        " tell('htmx:beforeSwap');"
        f" a.innerHTML = {left};"
        " tell('htmx:afterSwap');"
        " return true; })()"
    )


@pytest.mark.parametrize("size", [PORTRAIT, LANDSCAPE, PHONE])
async def test_tucked_and_back_ends_where_it_did(kitchen: Scenario, size: tuple[int, int]) -> None:
    timer(kitchen, 6)
    part = "#wall-week" if size != PHONE else "#wall-today"
    async with the_frame(kitchen, size) as tab:
        assert await tab.value("document.body.classList.contains('alerting')")
        assert await seen(tab) == []  # there when the page opened: it doesn't come in
        card, under = await box(tab, CARD), await box(tab, part)
        # what the page does with nothing moving
        await tab.value("document.body.classList.add('alerts-tucked'); true")
        strip, lower = await box(tab, CARD), await box(tab, part)
        await tab.value("document.body.classList.remove('alerts-tucked'); true")

        await tab.value("document.getElementById('wall-alerts').click(); true")
        assert await seen(tab) == [["wall-alert", 160]] and not await tab.value(TUCKED)
        await tab.value("window.finish(); true")
        assert await until(lambda: tab.value(TUCKED))
        assert ["wall-alert", 260] in await seen(tab)
        now = await box(tab, part)
        assert now["top"] == pytest.approx(under["top"], abs=1)  # sliding from where it was
        await finish(tab)
        assert await box(tab, CARD) == strip and await box(tab, part) == lower

        await click(tab, CARD)
        assert not await tab.value(TUCKED)
        await finish(tab)
        assert await box(tab, CARD) == card and await box(tab, part) == under


async def test_a_tucked_alert_thats_over_lifts_away_then_the_wall_comes_up(
    kitchen: Scenario,
) -> None:
    timer(kitchen, 6)
    async with the_frame(kitchen) as tab:
        await tab.value("document.getElementById('wall-alerts').click(); window.finish(); true")
        assert await until(lambda: tab.value(TUCKED))
        await finish(tab)
        await over(tab)
        assert await seen(tab) == [["wall-alert", 200]]
        assert await tab.value(TUCKED)
        await tab.value("window.finish(); true")
        assert await until(lambda: tab.value(f"!{TUCKED}"))
        await finish(tab)
        assert (await box(tab, ".wall-top"))["top"] < 60


async def test_an_alert_that_comes_while_one_folds_unfolds_them(kitchen: Scenario) -> None:
    timer(kitchen, 6)
    async with the_frame(kitchen) as tab:
        await tab.value("document.getElementById('wall-alerts').click(); true")
        await over(
            tab, 'a.innerHTML + a.innerHTML.replace(/data-alert="[^"]*/, \'data-alert="new\')'
        )
        assert await tab.value(f"document.querySelectorAll('{CARD}').length") == 2
        await finish(tab)
        assert await until(lambda: tab.value(f"!{TUCKED}"))
        await finish(tab)
        assert await tab.value("document.body.classList.contains('alerting')")


# ----- WM2: chores -------------------------------------------------------------------------


def row(t: Any) -> str:
    return f'#wall-columns .wall-entry:has([data-key="task-{t.id}"])'


async def test_a_ticked_chore_glides_from_where_it_was(wall: Scenario) -> None:
    vet, mail, gate = [await task(wall, "Erin", t) for t in ("Vet", "Mail", "Gate")]
    async with the_frame(wall) as tab:
        was = {t.id: await box(tab, row(t)) for t in (vet, mail, gate)}
        await click(tab, f"{row(vet)} .wall-item")
        assert await until(lambda: there(tab, f"{row(vet)} .wall-item.done"))
        assert ["ring", 260] in await seen(tab)
        for t in (vet, mail, gate):  # each starts from where it was, wherever it's going
            assert (await box(tab, row(t)))["top"] == pytest.approx(was[t.id]["top"], abs=1)
        # a second tick, mid-move, counts too
        await click(tab, f"{row(mail)} .wall-item")
        assert await until(lambda: there(tab, f"{row(mail)} .wall-item.done"))
        await finish(tab)
        ends = {t.id: await box(tab, row(t)) for t in (vet, mail, gate)}
        await tab.value("window.moves = []; true")
        await poll(tab, "columns")
        assert await tab.value("window.moves.length") == 0  # nothing new: nothing moves
        for t in (vet, mail, gate):
            assert await box(tab, row(t)) == ends[t.id]
    assert {wall.app.services.get(keys.taskboard).get(t.id).status for t in (vet, mail)} == {"done"}


async def test_one_added_elsewhere_fades_in_and_moves_only_whats_under_it(wall: Scenario) -> None:
    his = await task(wall, "Husband", "Roof")
    hers = await task(wall, "Erin", "Vet")
    async with the_frame(wall) as tab:
        new = await task(wall, "Erin", "Mail")
        await poll(tab, "columns")
        fading = await tab.value(
            f"window.held().filter(m => m.el === document.querySelector({json.dumps(row(new))})"
            " && m.frames[0].opacity === 0).length"
        )
        assert fading == 1
        still = f"window.held().some(m => m.el === document.querySelector({json.dumps(row(his))}))"
        assert not await tab.value(still)
        await finish(tab)
        # and one that's gone fades where it was, over the list and out of its way
        old = await box(tab, row(hers))
        wall.app.db.execute("DELETE FROM tasks WHERE id = ?", (hers.id,))
        await poll(tab, "columns")
        assert not await there(tab, row(hers))
        gone = await box(tab, ".wall-gone > li")
        assert gone["top"] == pytest.approx(old["top"], abs=1)
        assert gone["left"] == pytest.approx(old["left"], abs=1)
        await finish(tab)
        assert not await there(tab, ".wall-gone")


async def test_a_refresh_keeps_a_scrolled_column_still(wall: Scenario) -> None:
    for n in range(30):
        await task(wall, "Erin", f"Errand number {n}", chore=True, due=wall.today())
    body = f"#col-m{wall.member('Erin').id} .wall-col-body"
    async with the_frame(wall) as tab:
        await tab.value(f"document.querySelector({json.dumps(body)}).scrollTop = 200; true")
        await poll(tab, "columns")
        assert await tab.value(f"document.querySelector({json.dumps(body)}).scrollTop") == 200
        assert await tab.value("window.moves.length") == 0


async def test_a_list_ticked_on_its_card_and_on_the_wall(wall: Scenario) -> None:
    lists(wall)
    async with the_frame(wall) as tab:
        assert await tab.value(
            "[...document.querySelectorAll('.small-rows li')].every(e => e.dataset.key)"
        )
        await click(tab, ".flow-slot.middle button.small-row:not(.done)")
        assert await until(lambda: there(tab, ".flow-slot.middle .small-row.done"))
        assert ["ring", 260] in await seen(tab)
        await finish(tab)


# ----- WM2: dragging -----------------------------------------------------------------------


async def pick_up(tab: Tab, selector: str) -> tuple[float, float]:
    x, y = await centre(tab, selector)
    await mouse(tab, "mousePressed", x, y)
    assert await until(lambda: there(tab, ".held"))
    return x, y


async def test_a_drop_glides_into_its_place_and_its_answer_doesnt_jump(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    roof = await task(wall, "Husband", "Roof")
    him = wall.member("Husband").id
    async with the_frame(wall) as tab:
        await pick_up(tab, row(vet))
        tx, ty = await centre(tab, row(roof))
        for back in (60, 40, 20):
            await mouse(tab, "mouseMoved", tx, ty - back)
        assert await there(tab, f"#col-m{him} .drag-gap")
        assert await seen(tab)  # his row makes room
        await finish(tab)
        await tab.value("window.sent = 0;"
                        "document.addEventListener('htmx:beforeRequest', function (e) {"
                        " if (e.detail.requestConfig.path === '/wall/columns/move')"
                        " window.sent++; }); true")  # fmt: skip
        gap = await box(tab, ".drag-gap")
        await mouse(tab, "mouseReleased", tx, ty - 20)
        assert await tab.value("window.sent") == 1  # at the drop, not after the move
        assert await until(lambda: there(tab, f"#col-m{him} [data-key='task-{vet.id}']"))
        await finish(tab)
        landed = await box(tab, row(vet))
        assert landed["top"] == pytest.approx(gap["top"], abs=3)
        assert not await there(tab, ".held") and not await there(tab, ".drag-gap")


async def test_a_drop_that_gets_no_answer_still_lands(wall: Scenario) -> None:
    vet, mail = [await task(wall, "Erin", t) for t in ("Vet", "Mail")]
    async with the_frame(wall) as tab:
        await tab.value("htmx.ajax = function () { return Promise.reject('gone'); }; true")
        x, _ = await pick_up(tab, row(mail))
        top = await box(tab, row(vet))
        await mouse(tab, "mouseMoved", x, top["top"] + 5)
        await finish(tab)
        await mouse(tab, "mouseReleased", x, top["top"] + 5)
        assert await there(tab, ".held")  # on its way
        await finish(tab)
        assert not await there(tab, ".held") and not await there(tab, ".drag-gap")
        assert (await box(tab, row(mail)))["top"] < (await box(tab, row(vet)))["top"]
        # on Delete it fades there, and with no answer it's back
        await pick_up(tab, row(vet))
        dx, dy = await centre(tab, ".wall-drop-delete")
        await mouse(tab, "mouseMoved", dx, dy)
        await finish(tab)
        await mouse(tab, "mouseReleased", dx, dy)
        assert await until(lambda: tab.value("!document.querySelector('.held, .drag-gap')"))
        assert float(await tab.value(
            f"getComputedStyle(document.querySelector({json.dumps(row(vet))})).opacity"
        )) == 1  # fmt: skip


async def test_undo_slides_up_and_away(wall: Scenario) -> None:
    vet, mail = [await task(wall, "Erin", t) for t in ("Vet", "Mail")]
    async with the_frame(wall) as tab:
        await tab.value(
            "window.waits = []; var later = window.setTimeout;"
            " window.setTimeout = function (f, ms) {"
            " if (ms === 8000) { window.waits.push(f); return 0; } return later(f, ms); }; true"
        )
        delete = (f"htmx.ajax('POST', '/wall/columns/move', {{target: '#wall-columns',"
                  f" values: {{task: '{vet.id}', op: 'delete'}}}}); true")  # fmt: skip
        await tab.value(delete)
        assert await until(lambda: there(tab, "#wall-columns .wall-bar"))
        assert ["wall-bar", 260] in await seen(tab)
        await finish(tab)
        await click(tab, ".wall-bar .sheet-button")  # Undo
        assert await until(lambda: there(tab, row(vet)))
        assert not [name for name, _ in await seen(tab) if name == "wall-bar"]  # it says it's back
        await finish(tab)
        await click(tab, f"{row(mail)} .wall-item")
        assert await until(lambda: there(tab, f"{row(mail)} .wall-item.done"))
        assert ["wall-bar", 200] in await seen(tab)
        assert not await there(tab, "#wall-columns [data-undo-for]")  # its copy holds no poll up
        await finish(tab)
        assert not await there(tab, ".wall-bar")
        await tab.value(delete)
        assert await until(lambda: there(tab, "#wall-columns .wall-bar"))
        await finish(tab)
        await tab.value("window.waits[window.waits.length - 1](); true")  # its 8 seconds are up
        assert await seen(tab) == [["wall-bar", 200]]
        await finish(tab)
        assert not await there(tab, ".wall-bar")


# ----- WM2: days and the night -------------------------------------------------------------


async def test_the_next_day_comes_from_the_right_and_the_card_stays(wall: Scenario) -> None:
    async with the_frame(wall) as tab:
        tomorrow = wall.today().toordinal() + 1
        day = type(wall.today()).fromordinal(tomorrow).isoformat()
        await tab.value(f"htmx.ajax('GET', '/wall/view/day/{day}', {{target: '#wall-view'}}); true")
        assert await until(lambda: there(tab, SHEET))
        await finish(tab)
        title = "document.querySelector('#wall-view .sheet-title').textContent"
        for label, sign in (("The day after", 1), ("The day before", -1)):
            await tab.value(f"window.was = {title}; true")
            await click(tab, f'#wall-view [aria-label="{label}"]')
            assert await until(lambda: tab.value(f"window.was !== {title}"))
            assert await seen(tab) == [["sheet-head", 220], ["cal-dayplan", 220]]
            from_x = await tab.value("window.held()[0].frames[0].transform")
            assert from_x.startswith("translateX(-") == (sign < 0)
            await finish(tab)


ASLEEP = "getComputedStyle(document.querySelector('.wall-screen')).display === 'none'"


async def test_it_dims_to_the_night_and_the_waking_touch_is_only_that(wall: Scenario) -> None:
    await task(wall, "Erin", "Vet")
    at(wall, 22, 0)
    async with the_frame(wall) as tab:
        assert not await tab.value("document.body.classList.contains('night')")
        await tab.value(
            "window.ticks = 0; document.addEventListener('click', function (e) {"
            " if (e.target.closest('.wall-item[data-key]')) window.ticks++; }); true"
        )
        x, y = await centre(tab, "#wall-columns .wall-item[data-key]")
        colour = "getComputedStyle(document.body).getPropertyValue('--card')"
        day = await tab.value(colour)
        clock.shift(timedelta(hours=1, minutes=33))
        await poll(tab, "night")
        assert await seen(tab) == [["wall-night", 1200]]
        assert await tab.value(colour) == day  # the colours change once it's dark
        assert not await tab.value(ASLEEP)  # the wall is still under it
        # a touch now, mid-fade, brings it back and ticks nothing
        await finger(tab, "touchStart", x, y)
        await finger(tab, "touchEnd", x, y)
        assert await tab.value("document.body.classList.contains('awake')")
        assert await seen(tab) == [["wall-night", 600]]
        assert await tab.value("window.ticks") == 0
        await finish(tab)
        assert not await tab.value(ASLEEP)
        await finger(tab, "touchStart", x, y)
        await finger(tab, "touchEnd", x, y)
        assert await until(lambda: tab.value("window.ticks === 1"))


async def test_the_app_is_told_of_the_night_once_a_change(wall: Scenario) -> None:
    """AP7: the Themi app dims its own screen; anywhere else there's nobody to tell."""
    await task(wall, "Erin", "Vet")
    at(wall, 22, 0)
    async with the_frame(wall) as tab:
        x, y = await centre(tab, "#wall-columns .wall-item[data-key]")
        await tab.value(
            "window.told = []; window.themiApp = { postMessage: function (m) { told.push(m); } }; 1"
        )
        clock.shift(timedelta(hours=1, minutes=33))
        await poll(tab, "night")
        await finish(tab)
        assert await until(lambda: tab.value("told.join() === 'night 30'"))
        await poll(tab, "night")
        assert await tab.value("told.join()") == "night 30"
        await finger(tab, "touchStart", x, y)
        await finger(tab, "touchEnd", x, y)
        assert await until(lambda: tab.value("told.join() === 'night 30,day'"))


async def test_as_bright_as_by_day_tells_the_app_nothing(wall: Scenario) -> None:
    wall.app.store.save_household(wall.member("Erin"), WallSettings, app_dim=100)
    at(wall, 23, 33)
    async with the_frame(wall) as tab:
        await tab.value(
            "window.told = []; window.themiApp = { postMessage: function (m) { told.push(m); } }; 1"
        )
        await poll(tab, "night")
        await finish(tab)
        assert await until(lambda: tab.value(ASLEEP))
        assert await tab.value("told.length") == 0


async def test_once_dark_its_the_night_as_it_was(wall: Scenario) -> None:
    at(wall, 22, 0)
    async with the_frame(wall) as tab:
        clock.shift(timedelta(hours=1, minutes=33))
        await poll(tab, "night")
        await finish(tab)
        assert await until(lambda: tab.value(ASLEEP))
        assert await tab.value("document.body.className") == "wall night"
        assert await tab.value(
            "getComputedStyle(document.getElementById('wall-night')).position"
        ) == "static"  # fmt: skip
        await tab.value("window.moves = []; true")
        await poll(tab, "night")
        assert await tab.value("window.moves.length") == 0


NIGHT_NOW = "Number(getComputedStyle(document.getElementById('wall-night')).opacity)"


async def test_waking_from_the_dark_the_clock_melts_away_over_the_wall(wall: Scenario) -> None:
    """Michael, 2026-12-29: the night went in a blink where it had come slowly."""
    await task(wall, "Erin", "Vet")
    at(wall, 23, 33)
    async with the_frame(wall) as tab:
        assert await tab.value(ASLEEP)
        await finger(tab, "touchStart", 540, 1700)
        await finger(tab, "touchEnd", 540, 1700)
        assert await seen(tab) == [["wall-night", 600]]
        assert not await tab.value(ASLEEP)  # the wall is there, under the clock
        assert await tab.value(NIGHT_NOW) == 1
        await tab.value("window.held()[0].move.currentTime = 100; true")
        assert await tab.value(NIGHT_NOW) > 0.7  # not most of the way there in a few frames
        await finish(tab)
        assert await tab.value("document.body.className") == "wall night awake"


async def test_the_morning_comes_as_slowly_as_the_night(wall: Scenario) -> None:
    at(wall, 23, 33)
    async with the_frame(wall) as tab:
        assert await tab.value(ASLEEP)
        clock.shift(timedelta(hours=10))
        await poll(tab, "night")
        assert await seen(tab) == [["wall-night", 1200]]
        assert not await tab.value(ASLEEP)
        await finish(tab)
        assert await tab.value("document.body.className") == "wall"
