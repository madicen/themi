"""CK12: the tablet layout in a real (headless) Chrome: a tap on the step strip jumps to that
step, a timer's bar empties as it counts, an ingredient ticks the moment it's tapped, and
the footer says the screen stays awake only once the wake lock took. CK14: the mixes' Next
plays another track of the same kind. Skipped where Chrome isn't installed."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from tests.fixtures.cookbook import load, recipe
from tests.integration.test_cook_screen_browser import short_timer, to_step_three
from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.scenarios.harness import Scenario
from tests.unit.test_cook_screen import lines
from themi import clock
from themi_home import keys

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def test_a_tap_on_the_strip_jumps_to_that_step(scenario: Scenario) -> None:
    clock.unfreeze()
    await to_step_three(scenario)  # Alfredo Sauce, on step 2 of 3
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        strip = "[...document.querySelectorAll('.cook-steps li')].slice(-3)"  # past the stages
        marks = f"JSON.stringify({strip}.map(li => li.className))"
        assert json.loads(await tab.value(marks)) == ["done", "current", "later"]
        boxes = await tab.value(
            f"JSON.stringify({strip}.map(li => Math.round(li.getBoundingClientRect().top)))"
        )
        assert len(set(json.loads(boxes))) == 1  # one row across the top
        await tab.value(f"{strip}[2].querySelector('button').click()")
        count = "document.querySelector('.cook-count').textContent"
        assert await until(lambda: tab.value(f"({count}).startsWith('Step 3 of 3')"))
        assert await until(lambda: tab.value(f"{strip}[2].className === 'current'"))
    row = scenario.app.db.one("SELECT step FROM cooking_sessions ORDER BY id DESC")
    assert row is not None and row["step"] == 2


async def test_a_timers_bar_empties_as_it_counts(scenario: Scenario) -> None:
    clock.unfreeze()
    await to_step_three(scenario)
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None and cooking.timers is not None
    erin = scenario.member("Erin")
    session = cooking.current(erin)
    assert session is not None
    recipe = cooking.recipes.get(session.recipe_id)
    assert recipe is not None
    cooking.timers.start(erin, session, recipe, "2", 0.1)  # six seconds
    async with page_in_chrome(scenario, erin, ".cook-moves", width=1180, height=820) as tab:
        bar = "parseFloat(document.querySelector('.cook-bar span').style.width || '100')"
        assert await tab.value("document.querySelector('.cook-timer-left').title") == "of 0:06"
        first = await until(lambda: tab.value(f"{bar} < 100 ? {bar} : 0"))
        assert first, "the bar never moved"
        assert await until(lambda: tab.value(f"{bar} < {first} - 10"))


async def test_a_redrawn_timer_bar_doesnt_restart_full(scenario: Scenario) -> None:
    """A redraw of the screen used to put each bar back to full and slide it down again."""
    clock.unfreeze()
    await to_step_three(scenario)
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None and cooking.timers is not None
    erin = scenario.member("Erin")
    session = cooking.current(erin)
    assert session is not None
    recipe = cooking.recipes.get(session.recipe_id)
    assert recipe is not None
    cooking.timers.start(erin, session, recipe, "2", 1)  # a minute
    async with page_in_chrome(scenario, erin, ".cook-moves", width=1180, height=820) as tab:
        bar = "parseFloat(document.querySelector('.cook-bar span').style.width || '100')"
        assert await until(lambda: tab.value(f"{bar} < 95"))
        # CK16: the next poll redraws in place: the same bar, where it was, sliding on
        await tab.value(
            "(() => { window.bar = document.querySelector('.cook-bar span');"
            " window.least = 100; window.was = parseFloat(window.bar.style.width);"
            " window.draws = 0; new MutationObserver(() => { window.draws += 1; }).observe("
            "  document.querySelector('.cook-main'), {attributes: true});"
            " document.querySelector('.cook-main').dataset.drawn = 'stale'; return true; })()"
        )
        assert await until(lambda: tab.value(
            "window.draws > 1 && document.querySelector('.cook-main').dataset.drawn !== 'stale'"
        ))  # fmt: skip
        assert await tab.value("document.querySelector('.cook-bar span') === window.bar")
        assert await tab.value("parseFloat(window.bar.style.width) <= window.was")


async def test_an_ingredient_ticks_at_once(scenario: Scenario) -> None:
    clock.unfreeze()
    await to_step_three(scenario)
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        line = "document.querySelector('.cook-amounts .cook-amount')"
        assert await tab.value(f"{line}.getAttribute('aria-pressed')") == "false"
        total = await tab.value("document.querySelectorAll('.cook-amounts .cook-amount').length")
        # the tick shows in the same moment, before the server answers
        ticked = await tab.value(
            f"(() => {{ {line}.click(); return {line}.getAttribute('aria-pressed'); }})()"
        )
        assert ticked == "true"
        added = "document.querySelector('.cook-added').textContent"
        assert await tab.value(added) == f"1 of {total} added"

        async def saved() -> bool:
            row = scenario.app.db.one("SELECT used FROM cooking_sessions ORDER BY id DESC")
            return row is not None and row["used"] != "[]"

        assert await until(saved)
        assert await until(lambda: tab.value(f"{line}.getAttribute('aria-pressed') === 'true'"))


async def test_the_footer_says_awake_only_with_the_wake_lock(scenario: Scenario) -> None:
    clock.unfreeze()
    await to_step_three(scenario)
    await short_timer(scenario)
    with_lock = (
        "navigator.wakeLock = { request: () => Promise.resolve("
        "{ addEventListener: () => {}, release: () => Promise.resolve() }) };"
    )
    no_lock = "delete Navigator.prototype.wakeLock; delete navigator.wakeLock;"
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              before=with_lock) as tab:  # fmt: skip
        assert await until(lambda: tab.value("!document.querySelector('.cook-awake').hidden"))
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              before=no_lock) as tab:  # fmt: skip
        assert await tab.value("document.querySelector('.cook-awake').hidden")


QUIET_AUDIO = (  # no sound in a test: play() resolves, as after a tap
    "HTMLMediaElement.prototype.play = function () {"
    " Object.defineProperty(this, 'paused', {value: false, configurable: true});"
    " return Promise.resolve(); };"
)


async def test_next_plays_another_track_of_the_same_kind(scenario: Scenario) -> None:
    """Rain: a kind without chords, so Next never asks for a made mix (CK15b)."""
    from themi_home.body_double_music import set_sound

    clock.unfreeze()
    set_sound(scenario.app.store, scenario.member("Erin"), "rain")
    await to_step_three(scenario)
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        await tab.value(QUIET_AUDIO)
        lofi = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.cook-tracks[data-sound=rain] li')]"
            ".map(li => li.textContent))"
        ))  # fmt: skip
        assert len(lofi) >= 2
        name = "document.querySelector('[data-live=track-name]').textContent"
        src = "document.querySelector('.cook-music audio').getAttribute('src')"
        before = (await tab.value(name), await tab.value(src))
        assert before[0] in lofi
        assert await tab.value("document.querySelector('[data-live=playing]').textContent") == (
            "Ready to play"
        )
        for _ in range(4):  # never the same one twice running
            await tab.value("document.querySelector('.cook-track-next').click()")
            after = (await tab.value(name), await tab.value(src))
            assert after[0] in lofi and after != before
            before = after
        assert await until(lambda: tab.value(
            "document.querySelector('.session-play').getAttribute('aria-pressed') === 'true'"
        ))  # fmt: skip
        assert await tab.value("document.querySelector('[data-live=playing]').textContent") == (
            "Playing"
        )


async def test_a_mix_plays_live_from_its_settings(scenario: Scenario) -> None:
    """CK15a: a track with a mix and no file plays through mix.js: its chords in order at its
    tempo, and Pause stops it. (The audio context may stay suspended without a real tap;
    what's scheduled is still the mix's.)"""
    from themi_home.music_mix import Mix, Noise

    clock.unfreeze()
    # The first "Slow simmer"'s settings (F48a composed the built-in lofi on real instruments)
    mix = Mix("Slow simmer", "lofi", bpm=72, chords=("Dm9", "G13", "Cmaj9", "Am9"), strikes=2,
              decay=1.4, level=0.045, tone=2600, beat=True,
              noise=Noise("white", 0.012, highpass=3000))  # fmt: skip
    page = json.dumps(mix.for_page())
    await to_step_three(scenario)
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        assert await tab.value("window.themiMix.supported")
        plan = json.loads(await tab.value(
            f"JSON.stringify(window.themiMix.events({page}, 0, {mix.bar_seconds * 2}))"
        ))  # fmt: skip
        strikes = [e for e in plan if e["kind"] == "strike"]
        step = mix.bar_seconds / mix.strikes
        assert [round(e["at"], 3) for e in strikes] == [round(k * step, 3) for k in range(4)]
        assert [e["chord"] for e in strikes] == [0, 0, 1, 1]
        assert [e["at"] for e in plan if e["kind"] == "kick"][:2] == pytest.approx(
            [0, 2 * mix.bar_seconds / mix.beats]
        )
        await tab.value(
            "(() => { const li = document.createElement('li');"
            f" li.dataset.mix = JSON.stringify({page}); li.textContent = 'Mushroom simmer';"
            " document.querySelector('.cook-tracks[data-sound=lofi]').appendChild(li);"
            " window.themiCook.music.load(li, true); })()"
        )
        assert await tab.value("window.themiCook.music.player().mix.bpm") == mix.bpm
        assert await until(lambda: tab.value(
            "window.themiCook.music.player().scheduled.length > 0"
        ))  # fmt: skip
        assert await tab.value("window.themiCook.music.player().scheduled[0]") == 0
        name = "document.querySelector('[data-live=track-name]').textContent"
        assert await tab.value(name) == "Mushroom simmer"
        assert await tab.value("document.querySelector('.cook-play-label').textContent") == "Pause"
        assert await tab.value("document.querySelector('.cook-music audio').paused")
        await tab.value("document.querySelector('.session-play').click()")
        assert not await tab.value("window.themiCook.music.playing()")
        assert await tab.value("document.querySelector('[data-live=playing]').textContent") == (
            "Paused"
        )


async def test_play_makes_a_mix_for_the_recipe_and_it_takes_over(scenario: Scenario) -> None:
    """CK15b: the first Play of lofi starts a built-in track at once and asks for a mix made
    from the recipe's name; when it comes, it plays live in the built-in track's place."""
    from tests.unit.test_cook_mixes import SIMMER

    clock.unfreeze()
    await to_step_three(scenario)
    scenario.primary.queue_structured(SIMMER)
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        await tab.value(QUIET_AUDIO)
        name = "document.querySelector('[data-live=track-name]').textContent"
        assert await tab.value(name) != "Alfredo simmer"  # a built-in to start
        await tab.value("document.querySelector('.session-play').click()")
        assert await until(lambda: tab.value(f"({name}) === 'Alfredo simmer'"))
        assert await until(lambda: tab.value(
            "!!(window.themiCook.music.player() && window.themiCook.music.player().playing)"
        ))  # fmt: skip
        assert await tab.value("window.themiCook.music.player().mix.bpm") == SIMMER["bpm"]
        made = "document.querySelectorAll('.cook-tracks[data-sound=lofi] li[data-made]').length"
        assert await tab.value(made) == 1
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM music_mixes") == 1


async def test_the_lock_screen_shows_themi_and_the_track(scenario: Scenario) -> None:
    """F49f (bug #223): iOS showed "Cooking · Themi" with the old icon: no page set
    navigator.mediaSession, so it took the page's home-screen icon."""
    from themi_home.music_mix import Mix

    clock.unfreeze()
    page = json.dumps(Mix("Slow simmer", "lofi", bpm=72, chords=("Dm9", "G13")).for_page())
    await to_step_three(scenario)
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        await tab.value(
            "(() => { const li = document.createElement('li');"
            f" li.dataset.mix = JSON.stringify({page}); li.textContent = 'Mushroom simmer';"
            " document.querySelector('.cook-tracks[data-sound=lofi]').appendChild(li);"
            " window.themiCook.music.load(li, true); })()"
        )
        shown = json.loads(await tab.value(
            "(() => { const m = navigator.mediaSession.metadata; return JSON.stringify(m &&"
            " {title: m.title, artist: m.artist, album: m.album,"
            "  artwork: [...m.artwork].map(a => a.src.split('?')[0].split('/').pop())}); })()"
        ))  # fmt: skip
    assert shown == {
        "title": "Lofi · Mushroom simmer",
        "artist": "Themi",
        "album": "Cooking",
        "artwork": ["icon-192.png", "icon-512.png"],
    }


@pytest.mark.parametrize(("width", "height"), [(1180, 820), (390, 844)])
async def test_the_rail_scrolls_with_its_titles_whole(
    scenario: Scenario, width: int, height: int
) -> None:
    """CK17: the stages and every step, as wide as their titles, scrolling on their own with
    the one they're on in view; someone's own scroll stays until the next move."""
    clock.unfreeze()
    steps = [f"Stir in the {n} and cook it for a while." for n in "abcdefghijkl"]
    load(scenario.app.services, recipe("Long Stew", ["1 Cup lentils"], steps))
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    erin = scenario.member("Erin")
    scenario.primary.queue_structured(lines(["lentils"]))
    (stew,) = cooking.recipes.all()
    session = await cooking.start(erin, stew)
    await cooking.advance(session, "goto:7")
    rail, here = (
        "document.querySelector('.cook-steps')",
        "document.querySelector('.cook-steps .current')",
    )
    inside = (
        f"(() => {{ const r = {rail}.getBoundingClientRect(), c = {here}.getBoundingClientRect();"
        " return c.left >= r.left - 1 && c.right <= r.right + 1; })()"
    )
    async with page_in_chrome(scenario, erin, ".cook-moves", width=width, height=height) as tab:
        assert await tab.value(f"{rail}.querySelectorAll('li').length") == 14  # Gather, Prep, 12
        assert await tab.value(f"{rail}.scrollWidth > {rail}.clientWidth")
        assert await tab.value("document.documentElement.scrollWidth <= innerWidth")
        titles = "[...document.querySelectorAll('.cook-steps-title')]"
        cut = f"{titles}.some(t => t.scrollWidth > t.clientWidth + 1)"
        assert await tab.value(cut) is False
        assert await until(lambda: tab.value(inside))
        await tab.value(f"{rail}.scrollLeft = 0")
        await tab.value("window.themiCook.view().then(() => true)")
        assert await tab.value(f"{rail}.scrollLeft") == 0  # drawn again, not moved: left alone
        await tab.value("document.querySelector('form[data-move=next] button').click()")
        assert await until(lambda: tab.value(f"{here}.textContent.includes('8')"))
        assert await until(lambda: tab.value(inside))
        await tab.value(f"{rail}.querySelector('li[data-key=gather] button').click()")
        assert await until(
            lambda: tab.value(
                "document.querySelector('.cook-title')?.textContent === 'What it uses'"
            )
        )
        assert await until(lambda: tab.value(inside))


async def test_all_steps_is_for_reading_and_a_tap_goes_there(scenario: Scenario) -> None:
    clock.unfreeze()
    await to_step_three(scenario)  # on step 2 of 3
    async with page_in_chrome(scenario, scenario.member("Erin"), ".cook-moves",
                              width=1180, height=820) as tab:  # fmt: skip
        assert await tab.value("document.querySelector('[data-sheet-open=steps]').click(); true")
        goes = "[...document.querySelectorAll('#sheet-steps .cook-every-go')]"
        assert (
            await tab.value(f"{goes}.map(b => b.getAttribute('aria-current')).join()") == ",step,"
        )
        assert await tab.value("document.querySelector('.sheet-close').click(); true")
        assert await tab.value("document.querySelector('.cook-main').dataset.phase") == "cook"
        row = scenario.app.db.one("SELECT step FROM cooking_sessions ORDER BY id DESC")
        assert row is not None and row["step"] == 1  # reading moved nothing
        await tab.value("window.themiShell.open('steps')")
        await tab.value(f"{goes}[2].click()")
        count = "document.querySelector('.cook-count').textContent"
        assert await until(lambda: tab.value(f"({count}).startsWith('Step 3 of 3')"))
        assert await tab.value("window.themiShell.current()") == ""


@pytest.mark.parametrize(("width", "height"), [(1180, 820), (390, 844)])
async def test_timers_are_lines_that_open(scenario: Scenario, width: int, height: int) -> None:
    """CK18: three timers are three lines in less than a third of the main area; a tap opens
    one's buttons, one at a time, and it stays open when the screen is drawn again."""
    clock.unfreeze()
    await to_step_three(scenario)
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None and cooking.timers is not None
    erin = scenario.member("Erin")
    session = cooking.current(erin)
    assert session is not None
    alfredo = cooking.recipes.get(session.recipe_id)
    assert alfredo is not None
    for label, minutes in (("Cakes", 33), ("Rice", 15), ("Green beans", 4)):
        cooking.timers.begin(erin, session, alfredo, "2", minutes, label)
    timers = "[...document.querySelectorAll('.cook-timer')]"
    async with page_in_chrome(scenario, erin, ".cook-moves", width=width, height=height) as tab:
        high = "(s => document.querySelector(s).getBoundingClientRect().height)"
        assert await tab.value(f"{timers}.length") == 3
        assert await tab.value(f"{high}('.cook-rail') < {high}('.cook-area') / 3")
        assert (
            await tab.value(f"new Set({timers}.map(t => t.getBoundingClientRect().left)).size") == 1
        )
        name = "t => t.querySelector('.cook-timer-label').textContent"
        opened = f"{timers}.filter(t => t.open).map({name}).join()"
        await tab.value(f"{timers}[0].querySelector('summary').click()")
        await tab.value(f"{timers}[1].querySelector('summary').click()")
        assert await until(lambda: tab.value(f"{opened} === 'Rice'"))
        before = cooking.state(erin)["timers"][1]["ends_at"]
        for button in (1, 2):  # +1 min, +5 min
            add = f".cook-timer-moves form:nth-child({button}) button"
            await tab.value(f"{timers}[1].querySelector('{add}').click()")
            left = "parseInt(" + timers + "[1].querySelector('.cook-timer-left').textContent)"
            assert await until(lambda: tab.value(f"{left} >= {15 if button == 1 else 20}"))  # noqa: B023
        assert cooking.state(erin)["timers"][1]["ends_at"] > before
        assert await tab.value(opened) == "Rice"  # drawn again twice, still open
        await tab.value(f"{timers}[1].querySelector('[aria-label=\"Cancel Rice\"]').click()")
        assert await until(lambda: tab.value(f"{timers}.length === 2"))
        # a new one from the sheet: Return in the label doesn't start the first preset
        await tab.value("document.querySelector('.cook-new').click()")
        form = "document.querySelector('.cook-new-timer')"
        await tab.value(f"{form}.elements.label.value = 'Eggs'; {form}.requestSubmit(); true")
        assert await tab.value("window.themiShell.current()") == "timer"
        assert await tab.value(
            "document.querySelector('#sheet-timer').scrollWidth"
            " <= document.querySelector('#sheet-timer').clientWidth"
        )
        await tab.value(f"{form}.querySelector('.cook-presets button:nth-child(4)').click()")
        assert await until(lambda: tab.value("window.themiShell.current() === ''"))
        assert await until(lambda: tab.value(f"{timers}.length === 3"))
    assert [t["label"] for t in cooking.state(erin)["timers"]] == ["Green beans", "Eggs", "Cakes"]


async def at_the_stew(scenario: Scenario) -> tuple[Any, Any]:
    """A 20-line recipe in two groups, on step 2 of 3: the first uses four lines."""
    clock.unfreeze()
    names = (
        "lentils carrots celery onions potatoes thyme oregano paprika cumin garlic tomatoes "
        "parsley basil lemons butter flour cream vinegar mustard chives"
    ).split()
    written = [f"{n} Cups {name}" for n, name in enumerate(names, start=1)]
    load(
        scenario.app.services,
        recipe(
            "Long Stew",
            ["## First", *written[:10], "## Second", *written[10:]],
            [
                "Put the lentils, carrots, celery and onions in the pot.",
                "Add the lentils and the potatoes.",
                "Serve.",
            ],
        ),
    )
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    scenario.primary.queue_structured(lines([str(n) for n in names]))
    (stew,) = cooking.recipes.all()
    session = await cooking.start(scenario.member("Erin"), stew)
    await cooking.advance(session, "goto:1")
    return cooking, session


@pytest.mark.parametrize(("width", "height"), [(1180, 820), (390, 844)])
async def test_added_ones_fold_away_only_when_asked_or_on_a_new_step(
    scenario: Scenario, width: int, height: int
) -> None:
    """CK19: ticking moves no row; [Hide] and [Show]; the phone's list is behind a bar."""
    await at_the_stew(scenario)
    async with page_in_chrome(
        scenario, scenario.member("Erin"), ".cook-moves", width=width, height=height
    ) as tab:
        if width < 700:
            assert await tab.value("document.querySelector('.cook-amounts').offsetHeight") == 0
            bar = "document.querySelector('.cook-uses-bar')"
            assert await tab.value(f"{bar}.innerText.replace(/\\s+/g, ' ').trim()") == (
                "Ingredients 0 of 4 added"
            )
            await tab.value(f"{bar}.click()")
            box = "document.querySelector('#sheet-uses .cook-uses')"
        else:
            assert await tab.value("document.querySelector('.cook-uses-bar').offsetHeight") == 0
            box = "document.querySelector('.cook-amounts .cook-uses')"
        rows = f"[...{box}.querySelectorAll('li')]"
        tops = f"{rows}.map(r => Math.round(r.getBoundingClientRect().top)).join()"
        before = await tab.value(tops)
        await tab.value(f"{rows}[0].querySelector('button').click()")
        await tab.value(f"{rows}[2].querySelector('button').click()")
        count = "document.querySelector('.cook-main .cook-added').textContent"
        assert await until(lambda: tab.value(f"({count}).startsWith('2 of 4')"))
        assert await tab.value(tops) == before
        hide, show = (f"{box}.querySelector('[data-fold={w}]')" for w in ("hide", "show"))
        assert await tab.value(f"{hide}.textContent") == "Hide 2 added"
        await tab.value(f"{hide}.click()")
        seen = f"{rows}.filter(r => r.offsetHeight).length"
        assert await tab.value(seen) == 2
        assert await tab.value(f"{show}.textContent") == "2 added · Show"
        await tab.value("window.themiCook.view().then(() => true)")
        assert await tab.value(seen) == 2  # drawn again: still folded
        await tab.value(f"{show}.click()")
        assert await tab.value(seen) == 4
        await tab.value("window.themiShell.close()")
        await tab.value("document.querySelector('form[data-move=next] button').click()")
        assert await until(lambda: tab.value(f"({count}) === '1 of 2 added'"))
        assert await tab.value(f"{rows}.map(r => r.dataset.folded || '').join()") == "1,"
        await tab.value("document.querySelector('form[data-move=next] button').click()")
        # the last step uses nothing: no card, no bar, and All ingredients is still there
        gone = "!document.querySelector('.cook-uses-bar, .cook-amounts')"
        assert await until(lambda: tab.value(gone))
        assert await tab.value("!!document.querySelector('.cook-step [data-sheet-open=all]')")


@pytest.mark.parametrize(("width", "height"), [(1180, 820), (390, 844)])
async def test_all_ingredients_can_be_read_and_noted(
    scenario: Scenario, width: int, height: int
) -> None:
    """CK19: a row a line with a pencil at its end; a note on one lights only its own and
    leaves the sheet and its scroll; the scale is at the top."""
    cooking, session = await at_the_stew(scenario)
    erin = scenario.member("Erin")
    async with page_in_chrome(scenario, erin, ".cook-moves", width=width, height=height) as tab:
        await tab.value("window.themiShell.open('all')")
        rows = "[...document.querySelectorAll('#sheet-all .cook-noted-line')]"
        assert await tab.value(f"{rows}.length") == 20
        assert await tab.value(f"Math.max(...{rows}.map(r => r.offsetHeight))") <= 64
        columns = f"new Set({rows}.map(r => Math.round(r.getBoundingClientRect().left))).size"
        assert await tab.value(columns) == (2 if width > 700 else 1)
        assert await tab.value(f"{rows}[2].innerText.includes('Note')") is False
        pencils = f"{rows}.map(r => r.querySelector('.cook-pencil'))"
        small = f"{pencils}.some(p => p.offsetWidth < 44 || p.offsetHeight < 44)"
        assert await tab.value(small) is False
        assert await tab.value(f"{pencils}[2].getAttribute('aria-label')") == (
            "Note on 3 Cups celery"
        )
        sheet = "document.querySelector('#sheet-all')"
        await tab.value(f"{pencils}[3].click()")
        await tab.value(f"{pencils}[15].click(); {pencils}[15].scrollIntoView(); true")
        opened = "[...document.querySelectorAll('.cook-line-note')].filter(f => !f.hidden).length"
        assert await tab.value(opened) == 1
        at = await tab.value(f"{sheet}.scrollTop")
        form = "document.querySelector('#line-note-15')"
        await tab.value(
            f"{form}.elements.said.value = 'Less of this'; {form}.requestSubmit(); true"
        )
        lit = f"{pencils}.map((p, n) => p.classList.contains('on') ? n : '').join('')"
        assert await until(lambda: tab.value(f"{lit} === '15'"))
        assert await tab.value("window.themiShell.current()") == "all"
        assert await until(lambda: tab.value(f"{opened} === 0"))
        least = f"Math.min({at}, {sheet}.scrollHeight - {sheet}.clientHeight) - 2"
        assert await tab.value(f"{sheet}.scrollTop >= {least}")  # closing the field is shorter
        double = "[...document.querySelectorAll('#sheet-all .cook-scale button')][2]"
        await tab.value(f"{double}.click()")
        assert await until(lambda: tab.value(f"{rows}[0].innerText.includes('2 Cups')"))
        assert await tab.value("window.themiShell.current()") == "all"
    assert cooking.state(erin)["notes"]["lines"] == [15]
    (note,) = cooking.notes.for_session(session.id)
    assert (note.said, note.line) == ("Less of this", 15)


# A slow connection: each tap takes a while to reach the server.
SLOW = """(() => { const real = window.fetch;
  window.fetch = (url, how) => String(url).endsWith('/act')
    ? new Promise(done => setTimeout(done, 250)).then(() => real(url, how)) : real(url, how);
})()"""


async def test_quick_ticks_and_a_move_after_them_all_count(scenario: Scenario) -> None:
    """PR #189's CI: a tick moved the session's `seq` on, so a second tick (or Next) tapped
    before the screen was drawn again came "from an older screen" and was lost."""
    cooking, session = await at_the_stew(scenario)
    erin = scenario.member("Erin")
    async with page_in_chrome(
        scenario, erin, ".cook-moves", width=1180, height=820, before=SLOW
    ) as tab:
        rows = "document.querySelectorAll('.cook-amounts .cook-uses li button')"
        await tab.value(
            f"{rows}[0].click(); {rows}[2].click();"
            " document.querySelector('form[data-move=next] button').click(); true"
        )

        def now() -> tuple[int, int]:
            fresh = cooking.get(session.id)
            assert fresh is not None
            return len(fresh.used), fresh.step

        assert await until(lambda: asyncio.sleep(0, now() == (2, 1))), now()

        here = cooking.get(session.id)
        assert here is not None
        await cooking.advance(here, "stage:gather")
        await tab.value("window.themiCook.poll(); true")
        items = "document.querySelectorAll('.cook-step .cook-item')"
        assert await until(lambda: tab.value(f"{items}.length > 3"))
        await tab.value(f"{items}[0].click(); {items}[1].click(); {items}[2].click(); true")
        assert await until(
            lambda: tab.value(f"[...{items}].filter(b => b.ariaPressed === 'true').length === 3")
        )
    fresh = cooking.get(session.id)
    assert fresh is not None and sorted(fresh.gathered) == [0, 1, 2]
