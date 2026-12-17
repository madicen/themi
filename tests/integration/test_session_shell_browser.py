"""BD6a: the body double's page on the cook screen's shell, in a real (headless) Chrome: it
fits each size without scrolling the page, a question's answers are large, the break's chat is
a sheet with the countdown in sight, and the music plays on with its sheet closed. Skipped
without Chrome."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.integration.test_cook_screen_browser import FIVE_SIZES, LAYOUT
from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys as core_keys
from themi_home import keys
from themi_home.body_double import (
    GUIDED,
    SILENT,
    SPRINT,
    BodyDouble,
    BodyDoublePreferences,
    Session,
)

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
SHELL = LAYOUT.replace(".cook ", ".session ").replace(
    ".session-scene svg",
    ".session-frame",  # the scene fills its frame, cut off at its edges
)
MOVES = "[...document.querySelectorAll('.session-moves button')].filter(b => b.offsetHeight)"
ANSWERS = "[...document.querySelectorAll('.session-answers button')]"
WORDS = ".map(b => b.textContent.trim()).join()"


def bd(scenario: Scenario) -> BodyDouble:
    return scenario.app.services.get(keys.body_double)


async def at(scenario: Scenario, place: str) -> Session:
    """A session at one of its places: quiet, a sprint, its end, a break."""
    clock.unfreeze()
    erin, double = scenario.member("Erin"), bd(scenario)
    mode = SILENT if place == "quiet" else SPRINT
    session, _, _ = await double.start(erin, mode=mode, label="Fold the laundry")
    if place == "end":
        await double._ask(session, "work_end")
    elif place == "break":
        await double.act(session, "break")
    current = double.current(erin)
    assert current is not None
    return current


@pytest.mark.parametrize(("width", "height"), FIVE_SIZES)
async def test_every_place_fits(scenario: Scenario, width: int, height: int) -> None:
    erin = scenario.member("Erin")
    await at(scenario, "quiet")
    async with page_in_chrome(scenario, erin, width=width, height=height) as tab:

        async def shown(place: str, name: str) -> None:
            session = await at(scenario, place)
            await tab.value("window.themiSession.poll(); true")
            drawn = f"(document.querySelector('#session') || {{}}).dataset.id === '{session.id}'"
            assert await until(lambda: tab.value(f"{drawn} && {name}")), place
            assert await tab.value(SHELL) == "", place

        beside = width > height
        frame = "document.querySelector('.session-frame').getBoundingClientRect()"
        text = "document.querySelector('.session-words').getBoundingClientRect()"
        await shown("quiet", f"{MOVES}{WORDS} === 'Not finished,Done'")
        assert await tab.value(
            f"{frame}.right <= {text}.left" if beside else f"{frame}.bottom <= {text}.top"
        )
        assert not await tab.value("!!document.querySelector('.session-clock')")  # no big clock
        size = "parseFloat(getComputedStyle(document.querySelector('{}')).fontSize)"
        assert await tab.value(size.format(".session-elapsed")) < 20
        await shown("sprint", f"{MOVES}.length")
        assert await tab.value(size.format(".session-clock")) >= 60
        await shown("end", f"{ANSWERS}{WORDS} === 'Break,Keep going,Stop here'")
        assert await tab.value(f"{MOVES}.length") == 0
        assert await tab.value(f"Math.min(...{ANSWERS}.map(b => b.offsetHeight))") >= 60
        await shown("break", "!!document.querySelector('.session-chat-open')")
        await tab.value("document.querySelector('.session-chat-open').click()")
        assert await tab.value(SHELL.replace(".session *", "#sheet-ask *")) == ""


async def test_the_biggest_text_fits_a_phone(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(
        erin, erin.id, BodyDoublePreferences,
        body_double_text_size=200, body_double_theme="kitchen",
    )  # fmt: skip
    for place in ("quiet", "break", "end"):
        await at(scenario, place)
        async with page_in_chrome(scenario, erin, width=390, height=844) as tab:
            assert await tab.value(SHELL) == "", place
            assert await tab.value("document.body.dataset.theme") == "kitchen"
            await tab.value("window.themiShell.open('menu')")
            assert await tab.value(SHELL.replace(".session *", "#sheet-menu *")) == ""


async def test_break_chat_keeps_the_countdown_and_the_typed_line(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    session = await at(scenario, "break")
    async with page_in_chrome(scenario, erin, width=390, height=844) as tab:
        await tab.value("document.querySelector('.session-chat-open').click()")
        left = "document.querySelector('.session-over').textContent"
        assert await until(lambda: tab.value(f"{left}.startsWith('4:')"))
        assert await tab.value("document.querySelector('.session-over').offsetHeight > 0")
        box = "document.querySelector('#sheet-ask input[name=text]')"
        assert await tab.value(f"document.activeElement === {box}")
        await tab.value(f"{box}.value = 'what is for d'; true")
        scenario.app.store.log_message(erin.id, "out", "Soup's on.", "chat", None)
        await tab.value("window.themiSession.view().then(() => window.themiSession.poll())")
        said = "document.querySelector('#sheet-ask ol').textContent"
        assert await until(lambda: tab.value(f"{said}.includes('Soup')"))
        assert await tab.value(f"{box}.value") == "what is for d"
        assert await tab.value(f"document.activeElement === {box}")
        await bd(scenario)._ask(session, "break_end")  # the break's over: that comes first
        await tab.value("window.themiSession.poll(); true")
        assert await until(lambda: tab.value(f"{ANSWERS}.length === 3"))
        assert await tab.value("document.querySelector('#sheet-ask').hidden")


async def test_another_kind_of_company_and_look_from_the_menu(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    await at(scenario, "quiet")
    async with page_in_chrome(scenario, erin, width=1180, height=820) as tab:
        await tab.value("window.themiStayed = true")
        await tab.value("document.querySelector('[data-sheet-open=menu]').click()")
        dark = "document.querySelector('#sheet-menu button[value=dark]')"
        await tab.value(f"{dark}.click()")
        assert await until(lambda: tab.value("document.body.dataset.theme === 'dark'"))
        assert await until(lambda: tab.value(f"{dark}.ariaPressed === 'true'"))
        assert await tab.value("window.themiShell.current()") == "menu"  # still open
        sprints = (
            "[...document.querySelectorAll('.session-modes button')]"
            ".find(b => b.textContent.trim() === 'Sprints')"
        )
        await tab.value(f"{sprints}.click()")
        assert await until(lambda: tab.value("!!document.querySelector('.session-clock')"))
        assert await tab.value("document.querySelector('.session-label').textContent") == (
            "Fold the laundry"
        )
        assert await tab.value("window.themiStayed === true")  # drawn in place, no reload
    current = bd(scenario).current(erin)
    assert current is not None and (current.mode, current.label) == (SPRINT, "Fold the laundry")


# The page's audio, faked: a headless Chrome has no sound, and what's asked is only whether
# the same player is still going.
AUDIO = """HTMLMediaElement.prototype.play = function () {
  this.going = true; return Promise.resolve(); };
HTMLMediaElement.prototype.pause = function () { this.going = false; };
Object.defineProperty(HTMLMediaElement.prototype, "paused",
  { get: function () { return !this.going; } });"""


async def test_the_music_goes_on_with_its_sheet_closed(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    await at(scenario, "sprint")
    async with page_in_chrome(scenario, erin, width=1180, height=820, before=AUDIO) as tab:
        playing = "!document.querySelector('audio').paused"
        opened = "document.querySelector('.shell-dock [data-sheet-open=music]')"
        await tab.value(f"{opened}.click()")
        await tab.value("document.querySelector('.session-sounds button[value=rain]').click()")
        await tab.value("document.querySelector('.session-play').click()")
        assert await until(lambda: tab.value(playing))
        await tab.value("document.querySelector('#sheet-music .sheet-close').click()")
        assert await tab.value(f"{opened}.textContent.trim()") == "Rain on"
        await tab.value(f"{MOVES}.pop().click()")  # [Break]: the page is drawn again
        assert await until(lambda: tab.value("!!document.querySelector('.session-chat-open')"))
        assert await tab.value(playing)
        assert await tab.value(f"{opened}.textContent.trim()") == "Rain on"

    def kept() -> Any:
        return scenario.app.store.preferences(erin.id, BodyDoublePreferences).body_double_sound

    assert kept() == "rain"


async def steps(scenario: Scenario, number: int = 9) -> None:
    clock.unfreeze()
    erin = scenario.member("Erin")
    board = scenario.app.services.get(core_keys.taskboard)
    task = await board.create(erin, "Clear the kitchen table", "physical", 3)
    words = ["Put all the paper in one pile", *(f"Wipe shelf number {n}" for n in range(1, number))]
    await board.update(task.id, erin, steps=words)
    await bd(scenario).start(erin, mode=GUIDED, task=board.get(task.id))


@pytest.mark.parametrize(("width", "height"), FIVE_SIZES)
async def test_step_by_step_fits_with_its_rail(scenario: Scenario, width: int, height: int) -> None:
    await steps(scenario)
    erin = scenario.member("Erin")
    async with page_in_chrome(scenario, erin, width=width, height=height) as tab:
        assert await tab.value(SHELL) == ""
        rail = "document.querySelector('.session-steps')"
        assert await tab.value(f"{rail}.scrollWidth > {rail}.clientWidth") is True
        last = f"[...{rail}.querySelectorAll('button')].pop()"
        await tab.value(f"{last}.click()")
        assert await until(lambda: tab.value(f"{MOVES}{WORDS} === ',All done'"))
        inside = (  # brought into sight, once it has slid there
            f"(() => {{ const r = {last}.getBoundingClientRect();"
            " return r.left >= 0 && r.right <= window.innerWidth; })()"
        )
        assert await until(lambda: tab.value(inside))
        assert await tab.value("document.documentElement.scrollLeft + window.scrollY") == 0
        assert await tab.value(SHELL) == ""
        await tab.value("document.querySelector('.session-moves .move-icon').click()")
        assert await until(lambda: tab.value(f"{MOVES}{WORDS} === ',Next: Wipe shelf number 8'"))
        # the picture over the scene once it's drawn, Themi small in its corner
        tall = "document.querySelector('.session-backdrop .cham').getBoundingClientRect().height"
        before = await tab.value(tall)
        await scenario.run_jobs()
        await tab.value("window.themiSession.poll(); true")
        shown = "!(document.querySelector('.session-picture img') || {hidden: true}).hidden"
        assert await until(lambda: tab.value(shown))
        assert await tab.value(tall) < before / 2
        assert await tab.value(SHELL) == ""
        await tab.value("document.querySelector('.session-change').click()")
        box = "document.querySelector('#sheet-picture input[name=words]')"
        await tab.value(f"{box}.value = 'from above'; true")
        await tab.value("window.themiSession.view().then(() => true)")
        assert await tab.value(f"{box}.value") == "from above"
        await tab.value("document.querySelector('#sheet-picture .primary').click()")
        assert await until(lambda: tab.value("document.querySelector('#sheet-picture').hidden"))
    queued = "SELECT COUNT(*) FROM job_queue WHERE kind = 'body_double.redo_picture'"
    assert await until(lambda: asyncio.sleep(0, scenario.app.db.scalar(queued)))


async def test_step_by_step_at_the_biggest_text_on_a_phone(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(
        erin, erin.id, BodyDoublePreferences, body_double_text_size=200
    )
    await steps(scenario)
    session = bd(scenario).current(erin)
    assert session is not None
    await bd(scenario).act(session, "goto:4")
    await scenario.run_jobs()
    async with page_in_chrome(scenario, erin, width=390, height=844) as tab:
        assert await tab.value(SHELL) == ""


@pytest.mark.parametrize(("width", "height"), [(1024, 768), (390, 844)])
async def test_the_steps_proposed_fit(scenario: Scenario, width: int, height: int) -> None:
    clock.unfreeze()
    erin = scenario.member("Erin")
    scenario.primary.queue_structured(
        {"steps": [{"text": f"Wipe shelf number {n}", "optional": False} for n in range(1, 13)]}
    )
    await bd(scenario).start(erin, mode=GUIDED, label="Fold the laundry")
    async with page_in_chrome(scenario, erin, width=width, height=height) as tab:
        assert await tab.value(f"{ANSWERS}{WORDS}") == "Go,Change them,No steps"
        assert await tab.value(SHELL) == ""
        await tab.value(f"{ANSWERS}[0].click()")
        assert await until(lambda: tab.value("!!document.querySelector('.session-steps')"))
