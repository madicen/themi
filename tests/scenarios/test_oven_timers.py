"""OV5: a step's timer can be the oven's too. Themi's timer and the upper oven's kitchen
timer start together; cancelling or moving either follows on the other at the next read;
the end is said once, by Themi's own timer. Pancakes, step 5 ("2 to 3 minutes", "1 to 2")."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from tests.fakes.smarthq import CODE, EMAIL, PASSWORD, FakeSmartHQ
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.cookbook import load
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_alerts import frame
from tests.integration.test_wall_screen import with_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_cook_screen import PANCAKE_LINKS, PANCAKES
from tests.scenarios.test_oven_cook_screen import Screen
from tests.unit.test_cook_screen import lines
from themi import clock
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.connectors.smarthq import LOWER, UPPER
from themi_home.connectors.smarthq import events as ov
from themi_home.cooking_screen import FIRED_SHOWN
from themi_home.wall_alerts import WallAlert, answer_alert
from themi_home.wall_view import WallView


async def at_step_5(scenario: Scenario, site: httpx.AsyncClient) -> Screen:
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "pancakes", "scale": ""})
    scenario.primary.queue_structured(lines(PANCAKES))
    await scenario.say("Erin", "Let's make pancakes")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("skip", "all here", "skip prep", "go to step 5"):
        await scenario.say("Erin", said)
    scenario.primary.queue_structured(PANCAKE_LINKS)  # CF1: step 3 is asked about once
    return Screen(scenario, site, csrf)


def oven_timer(kitchen: FakeSmartHQ) -> int | None:
    return ov.read(UPPER, kitchen.erds()).timer_minutes


async def poll(scenario: Scenario) -> None:
    await scenario.run_periodic("devices.oven")
    await scenario.app.outbox.flush()


async def test_both_timers_and_the_end_said_once(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    state = await screen.state()
    assert [o["oven"] for o in state["offers"]] == [True, True]
    page = (await site.get("/session/cook/view")).text
    assert 'value="oven_timer"' in page and "Oven timer" in page
    offer = state["offers"][0]  # 2 minutes
    shown = await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    assert shown["said"] == "Timer set, and the oven's timer too."
    assert [t["label"] for t in shown["timers"]] == ["Step 5"]
    assert oven_timer(kitchen) == 2
    await scenario.advance(minutes=2)
    await scenario.run_jobs()
    await poll(scenario)
    ends = [t for t in scenario.inbox("Erin") if "Time's up" in t or "oven timer" in t]
    assert ends == ["Time's up: 2 min for step 5 of Pancakes."]  # once, by Themi's timer


async def test_cancelling_themis_clears_the_ovens(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    offer = (await screen.state())["offers"][0]
    shown = await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    await screen.act("timer_cancel", timer=shown["timers"][0]["id"])
    await poll(scenario)
    assert oven_timer(kitchen) == 0


async def test_more_time_moves_both(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    offer = (await screen.state())["offers"][0]
    shown = await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    await screen.act("timer_add", timer=shown["timers"][0]["id"], minutes=5)
    await poll(scenario)
    assert oven_timer(kitchen) == 7


async def test_cleared_at_the_range_cancels_themis(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    offer = (await screen.state())["offers"][0]
    await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    await poll(scenario)
    kitchen.receive(ov.code(UPPER, ov.KITCHEN_TIMER), ov.timer_value(0))  # at the range
    await poll(scenario)
    assert (await screen.state())["timers"] == []
    clock.advance(timedelta(minutes=3))
    await scenario.run_jobs()
    await scenario.app.outbox.flush()
    assert not [t for t in scenario.inbox("Erin") if "Time's up" in t]


async def test_bug_215_a_cancel_clears_the_ovens_at_once(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    """F45f (bug #215): the oven heard the cancel 25 s later, at its next reading, and each
    clear was kept as a 0-minute oven timer never done."""
    screen = await at_step_5(scenario, site)
    offer = (await screen.state())["offers"][0]
    shown = await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    assert oven_timer(kitchen) == 2
    cancelled = await screen.act("timer_cancel", timer=shown["timers"][0]["id"])
    assert oven_timer(kitchen) == 0  # no reading needed
    assert cancelled["said"] == "Timer cancelled, and the oven's too."
    assert not scenario.app.db.scalar(
        "SELECT COUNT(*) FROM oven_timers WHERE done_at IS NULL"
    )  # the cleared one is done, and the clear isn't a timer of its own
    await poll(scenario)
    assert oven_timer(kitchen) == 0


async def test_cancel_the_timer_in_chat_clears_the_ovens_too(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    offer = (await screen.state())["offers"][0]
    await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    (reply,) = await scenario.say("Erin", "cancel the timer")
    assert reply == "Timer cancelled, and the oven's too."
    assert oven_timer(kitchen) == 0


# ----- F59h (idea #259): any timer can go to the oven, and the buttons sit by the time ----


async def test_a_timer_from_add_can_go_to_the_oven_with_its_time_left(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    shown = await screen.act("timer", minutes=15)  # [+ Add], 15 min
    (timer,) = shown["timers"]
    assert timer["oven"] is False
    page = (await site.get("/session/cook/view")).text
    assert "The oven&#39;s timer too, Step 5" in page or "The oven's timer too, Step 5" in page
    clock.advance(timedelta(seconds=14))  # 14:46 left
    sent = await screen.act("oven_timer", timer=timer["id"])
    assert sent["said"] == "The oven's timer is set too."
    assert oven_timer(kitchen) == 15  # 14:46, rounded up
    assert [t["oven"] for t in sent["timers"]] == [True]
    again = await screen.act("oven_timer", timer=timer["id"])  # already followed
    assert again["said"] == "The oven's timer follows this one already."
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM oven_timers WHERE done_at IS NULL") == 1
    await screen.act("timer_add", timer=timer["id"], minutes=5)
    await poll(scenario)
    assert oven_timer(kitchen) == 20  # +5 on Themi's moves the oven's


async def test_add_with_oven_timer_too_starts_both(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    page = (await site.get("/session/cook/view")).text
    assert 'name="oven" value="1"' in page and "Oven timer too" in page
    shown = await screen.act("timer", minutes=8, oven="1")
    assert shown["said"] == "Timer set, and the oven's timer too."
    assert oven_timer(kitchen) == 8


async def test_someone_elses_or_a_finished_timer_isnt_sent(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    shown = await screen.act("timer", minutes=1)
    timer_id = shown["timers"][0]["id"]
    await scenario.advance(minutes=1)
    await scenario.run_jobs()
    await screen.act("oven_timer", timer=timer_id)
    assert oven_timer(kitchen) in (0, None)
    await screen.act("oven_timer", timer=99999)
    assert oven_timer(kitchen) in (0, None)


async def test_a_timers_line_opens_its_buttons(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    await screen.act("timer", minutes=15)
    page = (await site.get("/session/cook/view")).text
    line = re.search(r'<details class="cook-timer".*?</details>', page, re.S)  # CK18
    assert line is not None
    shown, behind = line[0].split("</summary>")
    assert 'class="cook-timer-left"' in shown and "<button" not in shown
    assert behind.count('value="timer_add"') == 2 and 'value="timer_cancel"' in behind
    assert 'value="oven_timer"' in behind


async def test_without_the_oven_theres_no_oven_button(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    screen = await at_step_5(scenario, site)
    await screen.act("timer", minutes=15)
    page = (await site.get("/session/cook/view")).text
    assert 'class="cook-timer-moves"' in page  # the timer is there
    assert 'value="oven_timer"' not in page and "Oven timer too" not in page


# ----- F73b (idea #316): a timer set on the range itself shows on the wall -----------------


def by_hand(kitchen: FakeSmartHQ, minutes: int) -> None:
    kitchen.receive(ov.code(UPPER, ov.KITCHEN_TIMER), ov.timer_value(minutes))
    kitchen.writes.clear()  # the range's own buttons, not a write from Themi


def kitchen_rows(scenario: Scenario) -> list[dict[str, object]]:
    return list(scenario.app.db.query("SELECT * FROM oven_kitchen_timers ORDER BY id"))


def oven_cards(scenario: Scenario) -> list[WallAlert]:
    return [a for a in WallView(scenario.app.services).alerts() if a.key.startswith("oven-timer:")]


def on_the_wall(scenario: Scenario) -> list[dict[str, object]]:
    return scenario.app.services.get(keys.oven).wall_timers(clock.now(), FIRED_SHOWN)


@pytest.fixture
async def walled(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_smarthq: FakeSmartHQ
) -> AsyncIterator[Scenario]:
    """The wall, and the range linked and read once."""
    s = with_wall(family, fake_telegram, smarthq=fake_smarthq)
    await s.start()
    try:
        watcher = s.app.services.get(keys.smarthq)
        await watcher.sign_in(s.member("Erin"), EMAIL, PASSWORD, "US")
        await watcher.submit_code(s.member("Erin"), EMAIL, CODE)
        await s.run_periodic("devices.oven")
        yield s
    finally:
        await s.stop()


async def test_idea_316_the_rows_follow_the_ovens_timer(
    scenario: Scenario, kitchen: FakeSmartHQ
) -> None:
    by_hand(kitchen, 25)
    await poll(scenario)
    (row,) = kitchen_rows(scenario)
    started = clock.now()
    assert row["minutes"] == 25 and row["ended_at"] is None
    assert row["ends_at"] == to_utc_iso(started + timedelta(minutes=25))
    for _ in range(3):  # the minute-by-minute pushes (24, 23, 22) don't move its end
        await scenario.advance(minutes=1)
        await poll(scenario)
    assert kitchen_rows(scenario) == [row]
    by_hand(kitchen, 40)  # given more time on the range
    await poll(scenario)
    was, now = kitchen_rows(scenario)
    assert was["ended_at"] and not was["fired_at"]
    assert now["ends_at"] == to_utc_iso(clock.now() + timedelta(minutes=40))
    by_hand(kitchen, 0)  # cleared early: done, never up
    await poll(scenario)
    assert not kitchen_rows(scenario)[-1]["fired_at"] and kitchen_rows(scenario)[-1]["ended_at"]
    assert on_the_wall(scenario) == []


async def test_idea_316_a_timer_set_on_the_range_counts_down_on_the_wall(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    scenario, kitchen = walled, fake_smarthq
    by_hand(kitchen, 25)
    await poll(scenario)
    (card,) = oven_cards(scenario)
    assert (card.state, card.title, card.numerals, card.icon) == (
        "running",
        "Oven timer",
        "25:00",
        "oven",
    )
    await scenario.advance(minutes=25)
    await poll(scenario)
    (up,) = oven_cards(scenario)
    assert (up.state, up.label) == ("up", "Oven timer") and "25 minutes" in up.sub
    answer_alert(scenario.app.services, up.key, "got_it")
    assert oven_cards(scenario) == []
    assert kitchen.writes == []  # nothing sent to the oven: it beeps itself
    assert not [t for t in scenario.inbox("Erin") if "oven timer" in t.lower()]


async def test_idea_316_kitchen_alerts_off_shows_no_oven_card(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    scenario, kitchen = walled, fake_smarthq
    scenario.app.services.store.set_household_value("wall", "kitchen_alerts", False)
    by_hand(kitchen, 10)
    await poll(scenario)
    assert oven_cards(scenario) == []


async def test_idea_316_a_timer_themi_set_isnt_shown_twice(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    offer = (await screen.state())["offers"][0]
    await screen.act("oven_timer", minutes=offer["minutes"], step=offer["step"])
    await poll(scenario)
    assert len(kitchen_rows(scenario)) == 1  # the oven shows it
    assert on_the_wall(scenario) == []  # the cook timer's card stands (WA3)


# ----- F73d (Michael, 2026-12-03): a bake's cook time on the wall ---------------------------


async def test_f73d_a_bakes_cook_time_counts_down_on_the_wall(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    scenario, kitchen = walled, fake_smarthq
    kitchen.start_by_hand(LOWER, ov.BAKE, 350)
    kitchen.cook_time(LOWER, 45)
    kitchen.writes.clear()
    await poll(scenario)
    (card,) = oven_cards(scenario)
    assert (card.state, card.label, card.title, card.numerals, card.icon) == (
        "running", "Cook time", "Lower oven · Bake 350°F", "45:00", "oven",
    )  # fmt: skip
    for _ in range(3):  # the minute-by-minute readings don't move it
        await scenario.advance(minutes=15)
        await poll(scenario)
    (up,) = oven_cards(scenario)
    assert (up.state, up.label, up.numerals) == ("up", "Lower oven · Bake 350°F", "Bake's done")
    answer_alert(scenario.app.services, up.key, "got_it")
    assert oven_cards(scenario) == []
    assert kitchen.writes == []  # nothing sent to the oven


async def test_f73d_an_oven_turned_off_early_shows_nothing(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    scenario, kitchen = walled, fake_smarthq
    kitchen.start_by_hand(LOWER, ov.BAKE, 350)
    kitchen.cook_time(LOWER, 45)
    await poll(scenario)
    await scenario.advance(minutes=10)
    kitchen.receive(ov.code(LOWER, ov.COOK_MODE), ov.OFF_VALUE)  # off at the range
    await poll(scenario)
    assert oven_cards(scenario) == []


async def test_f73d_a_kitchen_timer_and_a_cook_time_at_once(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    scenario, kitchen = walled, fake_smarthq
    kitchen.start_by_hand(LOWER, ov.BAKE, 350)
    kitchen.cook_time(LOWER, 45)
    by_hand(kitchen, 10)
    await poll(scenario)
    (card,) = oven_cards(scenario)  # one running card: the soonest, the other its next line
    assert card.title == "Oven timer" and card.next_line == "Then: Lower oven · Bake 350°F"


# ----- F84 (Michael, 2026-12-15): off on one is off on all, and the wall in step -----------


async def set_by_hand(kitchen: FakeSmartHQ, minutes: int) -> None:
    by_hand(kitchen, minutes)
    await kitchen.push()


async def linked(scenario: Scenario, site: httpx.AsyncClient, minutes: int) -> Screen:
    """A cook timer of `minutes`, the oven's too."""
    screen = await at_step_5(scenario, site)
    await screen.act("timer", minutes=minutes, oven="1")
    return screen


async def ticked(scenario: Scenario, kitchen: FakeSmartHQ, minutes: int = 1) -> None:
    """Time passes with the range saying each minute as it turns."""
    for _ in range(minutes):
        await scenario.advance(minutes=1)
        await kitchen.push()


async def test_f84_a_push_is_read_at_once(walled: Scenario, fake_smarthq: FakeSmartHQ) -> None:
    await set_by_hand(fake_smarthq, 25)  # no poll
    (card,) = oven_cards(walled)
    assert card.numerals == "25:00"
    await set_by_hand(fake_smarthq, 0)
    assert oven_cards(walled) == []


async def test_f84_a_timer_seen_late_comes_into_step(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    by_hand(fake_smarthq, 10)
    clock.advance(timedelta(seconds=28))
    await poll(walled)  # seen 28 s late: ten minutes from now, as far as Themi can tell
    (late,) = oven_cards(walled)
    assert late.numerals == "10:00"
    clock.advance(timedelta(seconds=32))
    await fake_smarthq.push()  # it turns to 9, so exactly nine are left
    (card,) = oven_cards(walled)
    assert card.key == late.key and card.numerals == "9:00"
    assert card.bar_from == "of 10:00"  # the same timer, not a new one of nine


async def test_f84_a_minute_said_late_isnt_a_new_time(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 10)
    (before,) = oven_cards(walled)
    clock.advance(timedelta(seconds=80))  # 8:40 left; GE's cloud says 9 twenty seconds late
    await fake_smarthq.push()
    (card,) = oven_cards(walled)
    assert (card.key, card.ends_at) == (before.key, before.ends_at)


async def test_f84_a_minute_more_or_less_on_the_range_is_followed(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 10)
    await ticked(walled, fake_smarthq, 2)
    await set_by_hand(fake_smarthq, 9)  # 8 left, one more
    assert oven_cards(walled)[0].numerals == "9:00"
    clock.advance(timedelta(seconds=20))
    await set_by_hand(fake_smarthq, 8)
    assert oven_cards(walled)[0].numerals == "8:00"


async def test_f84_dialling_up_a_time_is_one_timer(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    for minutes in (1, 2, 3, 4, 5):
        await set_by_hand(fake_smarthq, minutes)
        clock.advance(timedelta(seconds=1))
    (row,) = kitchen_rows(walled)
    assert row["minutes"] == 5
    assert oven_cards(walled)[0].bar_from == "of 5:00"


async def test_f84_off_in_the_last_minute_isnt_times_up(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 5)
    await ticked(walled, fake_smarthq, 4)
    clock.advance(timedelta(seconds=20))  # 40 seconds left
    await set_by_hand(fake_smarthq, 0)
    assert oven_cards(walled) == []
    await set_by_hand(fake_smarthq, 2)  # and one left to run out is up
    await ticked(walled, fake_smarthq, 2)
    assert [c.state for c in oven_cards(walled)] == ["up"]


async def test_f84_off_at_the_range_in_the_last_minute_stops_the_cook_timer(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await linked(scenario, site, 5)
    await kitchen.push()
    await ticked(scenario, kitchen, 4)
    clock.advance(timedelta(seconds=20))
    await set_by_hand(kitchen, 0)
    assert (await screen.state())["timers"] == []
    clock.advance(timedelta(minutes=2))
    await scenario.run_jobs()
    await scenario.app.outbox.flush()
    assert not [t for t in scenario.inbox("Erin") if "Time's up" in t]


@pytest.mark.parametrize("to", [20, 3])
async def test_f84_a_new_time_at_the_range_moves_the_cook_timer(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ, to: int
) -> None:
    screen = await linked(scenario, site, 10)
    await kitchen.push()
    await ticked(scenario, kitchen, 2)
    await set_by_hand(kitchen, to)
    (timer,) = (await screen.state())["timers"]
    assert timer["ends_at"] == to_utc_iso(clock.now() + timedelta(minutes=to))
    assert timer["oven"] is True
    assert on_the_wall(scenario) == []  # one timer, not two
    assert kitchen.writes == []  # the range had it right: nothing goes back to it
    await scenario.advance(minutes=to - 1)
    await scenario.run_jobs()
    await scenario.app.outbox.flush()
    assert not [t for t in scenario.inbox("Erin") if "Time's up" in t]
    await scenario.advance(minutes=1)
    await scenario.run_jobs()
    await scenario.app.outbox.flush()
    assert len([t for t in scenario.inbox("Erin") if "Time's up" in t]) == 1


async def test_f84_a_second_timer_sent_to_the_oven_lets_the_first_go(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await linked(scenario, site, 20)
    await screen.act("timer", minutes=5, oven="1")  # the oven has one timer
    timers = {t["seconds"] // 60: t for t in (await screen.state())["timers"]}
    assert (timers[5]["oven"], timers[20]["oven"]) == (True, False)
    assert timers[20]["ends_at"] > timers[5]["ends_at"]  # not pulled in to 5
    await screen.act("timer_cancel", timer=timers[20]["id"])
    assert oven_timer(kitchen) == 5  # nor does its cancel stop the other


async def test_f84_a_timer_set_by_hand_after_a_cancel_shows(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await linked(scenario, site, 10)
    (timer,) = (await screen.state())["timers"]
    await screen.act("timer_cancel", timer=timer["id"])
    clock.advance(timedelta(seconds=20))
    await set_by_hand(kitchen, 15)
    assert [r["minutes"] for r in on_the_wall(scenario)] == [15]


async def wall_tap(scenario: Scenario, key: str, answer: str) -> str:
    async with web_client(scenario) as client:
        await frame(scenario, client)
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await client.get("/wall")).text)
        assert csrf is not None
        reply = await client.post(
            "/wall/alert", data={"key": key, "answer": answer},
            headers={"X-CSRF-Token": csrf.group(1)},
        )  # fmt: skip
        assert reply.status_code == 200
        return reply.text


async def test_f84_cancel_on_the_wall_clears_the_oven(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 25)
    (card,) = oven_cards(walled)
    assert [b.label for b in card.buttons] == ["Cancel"]
    page = await wall_tap(walled, card.key, "cancel")
    assert "wall-alert" not in page
    assert oven_timer(fake_smarthq) == 0


async def test_f84_a_bake_has_no_cancel_on_the_wall(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    fake_smarthq.start_by_hand(LOWER, ov.BAKE, 350)
    fake_smarthq.cook_time(LOWER, 45)
    await fake_smarthq.push()
    (card,) = oven_cards(walled)
    assert card.buttons == ()  # it'd turn the oven off
    await wall_tap(walled, card.key, "cancel")
    assert oven_cards(walled) and fake_smarthq.state(LOWER) != ov.STATE_OFF


async def test_f84_cancel_on_the_wall_stops_the_cook_timer_and_the_ovens(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    timers = walled.app.services.get(keys.cooking).timers
    assert timers is not None
    timer_id, _ = timers.start_alone(walled.member("Erin"), 10, "the tea")
    await walled.app.services.get(keys.oven).set_timer(walled.member("Erin"), 10, link=timer_id)
    (card,) = WallView(walled.app.services).alerts()
    assert card.key == f"timer:{timer_id}"
    await wall_tap(walled, card.key, "cancel")
    assert timers.running(walled.member("Erin")) == []
    assert oven_timer(fake_smarthq) == 0
    assert WallView(walled.app.services).alerts() == ()


async def test_f84_the_walls_mark_changes_only_with_the_timers(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    async with web_client(walled) as client:
        await frame(walled, client)
        marks = [(await client.get("/wall/alerts/mark")).text]
        await set_by_hand(fake_smarthq, 25)
        marks.append((await client.get("/wall/alerts/mark")).text)
        await ticked(walled, fake_smarthq, 3)
        marks.append((await client.get("/wall/alerts/mark")).text)
        await set_by_hand(fake_smarthq, 0)
        marks.append((await client.get("/wall/alerts/mark")).text)
    assert marks[0] != marks[1] == marks[2] != marks[3] == marks[0]


async def test_f84_what_the_range_sends_around_a_timer_is_logged(
    scenario: Scenario, kitchen: FakeSmartHQ, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="themi_home.connectors.smarthq.watch")
    kitchen.raw["0x5001"] = "00"
    await poll(scenario)
    kitchen.raw["0x5001"] = "01"
    await poll(scenario)
    assert "0x5001" not in caplog.text  # no timer about
    await set_by_hand(kitchen, 1)
    await ticked(scenario, kitchen)
    clock.advance(timedelta(seconds=15))
    kitchen.raw["0x5001"] = "02"  # the beep silenced, say
    await kitchen.push()
    assert "0x5105: 0001 -> 0000" in caplog.text
    assert "0x5001: 01 -> 02" in caplog.text


# ----- F107: silencing the oven's beep clears the wall's card -------------------------------


async def test_f107_a_button_on_the_range_clears_times_up(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    """As the family's range sent it, 20 Dec: 0 as it began to beep, a key 28 s later."""
    await set_by_hand(fake_smarthq, 1)
    await ticked(walled, fake_smarthq)
    (up,) = oven_cards(walled)
    assert up.state == "up"
    clock.advance(timedelta(seconds=28))
    await fake_smarthq.press()
    assert oven_cards(walled) == []
    assert fake_smarthq.writes == []


async def test_f107_a_button_leaves_a_running_timer_and_the_next_one(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 2)
    await fake_smarthq.press()
    (card,) = oven_cards(walled)
    assert card.state == "running"
    clock.advance(timedelta(seconds=30))
    await ticked(walled, fake_smarthq, 2)
    (card,) = oven_cards(walled)
    assert card.state == "up"  # the press before it ended doesn't count


async def test_f107_a_key_that_never_reads_let_go_is_one_press(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 1)
    fake_smarthq.raw[ov.KEY_PRESSED] = "05"
    await fake_smarthq.push()
    await ticked(walled, fake_smarthq)
    (card,) = oven_cards(walled)
    assert card.state == "up"


async def test_f107_times_up_goes_by_itself_after_two_minutes(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    await set_by_hand(fake_smarthq, 1)
    await ticked(walled, fake_smarthq)
    clock.advance(timedelta(seconds=110))
    assert len(oven_cards(walled)) == 1
    clock.advance(timedelta(seconds=10))
    assert oven_cards(walled) == []


async def test_f107_a_bakes_done_stays_until_a_button(
    walled: Scenario, fake_smarthq: FakeSmartHQ
) -> None:
    """Food's in the oven: that one doesn't go by itself."""
    fake_smarthq.start_by_hand(LOWER, ov.BAKE, 350)
    fake_smarthq.cook_time(LOWER, 10)
    await poll(walled)
    await walled.advance(minutes=10)
    await poll(walled)
    clock.advance(timedelta(minutes=5))
    (card,) = oven_cards(walled)
    assert card.numerals == "Bake's done"
    await fake_smarthq.press()
    assert oven_cards(walled) == []


async def test_f107_a_button_clears_the_cook_timer_sent_to_the_oven(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await linked(scenario, site, 2)
    await ticked(scenario, kitchen, 2)
    await scenario.run_jobs()
    (timer,) = (await screen.state())["timers"]
    assert timer["fired"]
    clock.advance(timedelta(seconds=20))
    await kitchen.press()
    assert (await screen.state())["timers"] == []
    cooking = scenario.app.services.get(keys.cooking)
    assert cooking.timers is not None
    assert cooking.timers.shown(clock.now(), FIRED_SHOWN) == []


async def test_f107_a_cook_timer_sent_to_the_oven_goes_after_two_minutes(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await linked(scenario, site, 2)
    await ticked(scenario, kitchen, 2)
    await scenario.run_jobs()
    clock.advance(timedelta(seconds=110))
    assert len((await screen.state())["timers"]) == 1
    clock.advance(timedelta(seconds=10))
    assert (await screen.state())["timers"] == []


async def test_f107_a_cook_timer_not_on_the_oven_stays(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    screen = await at_step_5(scenario, site)
    await screen.act("timer", minutes=1)
    await set_by_hand(kitchen, 1)
    await ticked(scenario, kitchen)
    await scenario.run_jobs()
    await kitchen.press()
    clock.advance(timedelta(minutes=5))
    assert len((await screen.state())["timers"]) == 1


async def test_f107_off_at_the_range_after_themis_rang_clears_both(
    scenario: Scenario, site: httpx.AsyncClient, kitchen: FakeSmartHQ
) -> None:
    """The oven takes whole minutes, so its own end can come up to a minute after Themi's."""
    screen = await linked(scenario, site, 2)
    scenario.app.db.execute(
        "UPDATE cooking_timers SET ends_at = ?", (to_utc_iso(clock.now() + timedelta(seconds=70)),)
    )
    await ticked(scenario, kitchen)
    clock.advance(timedelta(seconds=12))
    scenario.app.db.execute("UPDATE cooking_timers SET fired_at = ends_at")
    assert len((await screen.state())["timers"]) == 1
    await set_by_hand(kitchen, 0)
    assert (await screen.state())["timers"] == []
