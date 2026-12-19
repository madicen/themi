"""F83c, F83d (bugs #341, #328): the wall's alerts on the phone, in a real headless Chrome.
Every kind of card, alone and two at once, upright and sideways: its buttons are in view,
clear of the tabs, and what a tap on them hits; on each tab the card is over the page."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.web import web_client
from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_alerts import leaving
from tests.integration.test_wall_phone_browser import drawn, evening, rect
from tests.integration.test_wall_screen import frame
from tests.integration.test_wall_shape_browser import size
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home.wall_alerts import AlertRow, Button, WallAlert
from themi_home.wall_view import WallView

__all__ = ["leaving"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

LEAVE = (Button("off", "We're off", main=True), Button("not_going", "Not going"))
GOT_IT = (Button("got_it", "Got it", main=True),)
# Michael's phone with the browser's bars, a small phone, and a phone on its side
PHONES = [(393, 660), (375, 550), (740, 340)]


def every_card() -> dict[str, WallAlert]:
    now = clock.now()
    ready = WallAlert(
        key="leave-1", kind="leave", state="ready", label="Time to get ready",
        title="Pick up Erin from AMAE at 3:30", numerals="13:56", counts="down",
        sub="until we leave at 3:14",
        detail="Michael · 12 min drive with traffic, plus 4 to park and get in",
        ends_at=now + timedelta(minutes=13, seconds=56), rank=1, tone="green",
        calendar="Michael (Personal)", bar=93, bar_from="Ready from 2:59",
        bar_to="Out the door 3:14", chirp=True, buttons=LEAVE,
    )  # fmt: skip
    up = WallAlert(
        key="timer-1", kind="kitchen", state="up", label="Deli Ham Slices, step 7", title="",
        numerals="Kitchen time", sub="1 hr is up", detail="", ends_at=now, rank=0, icon="pot",
        next_line="Next: Noodles, step 5", next_at=now + timedelta(minutes=9), up_since=now,
        up_for="+0:42", chirp=True, buttons=GOT_IT,
    )  # fmt: skip
    parcel = WallAlert(
        key="parcels", kind="parcel", state="here", label="At the door",
        title="", numerals="3 parcels", sub="Came at 1:10 pm", detail="", ends_at=now, rank=5,
        rows=tuple(
            AlertRow(f"From {shop}", "Came at 1:10 pm. Left at the front porch.",
                     Button("not_there", "Not there", key=f"parcel:{n}"))
            for n, shop in enumerate(("Amazon", "Chewy", "Etsy"))
        ),
        scene="doorstep", chirp=True, buttons=GOT_IT,
    )  # fmt: skip
    return {
        "ready": ready,
        "almost": replace(ready, state="almost", label="Almost time", numerals="4:10"),
        "go": replace(ready, state="go", numerals="Time to go", counts="", bar=None),
        "behind": replace(ready, state="behind", label="Running behind", title="Leaving now",
                          numerals="4:17", counts="", bar=None,
                          sub="gets us there about then, and that's 12 minutes' drive"),
        "up": up,
        "running": replace(up, state="running", numerals="1:05:20", counts="down", up_since=None,
                           ends_at=now + timedelta(hours=1, minutes=5), bar=60, up_for=""),
        "parcel": parcel,
        "fridge": replace(up, kind="fridge", state="open", label="The fridge door is open",
                          icon="fridge", numerals="4:10", next_line="", up_since=None),
        "reminder": replace(up, kind="reminder", state="now", label="For Allie", icon="",
                            numerals="Bring the library book back to school", next_line="",
                            up_since=None),
    }  # fmt: skip


async def show(
    s: Scenario, tab: Tab, monkeypatch: pytest.MonkeyPatch, cards: list[WallAlert]
) -> None:
    """Put these cards in the page, as the alerts' poll does."""
    monkeypatch.setattr(WallView, "alerts", lambda self: tuple(cards))
    async with web_client(s) as client:
        await frame(s, client)
        part = (await client.get("/wall/part/alerts")).text
    await tab.value(
        f"document.getElementById('wall-alerts').innerHTML = {json.dumps(part)};"
        "document.querySelectorAll('[data-sound-unlock]').forEach(b => b.hidden = false);"
        f"document.body.classList.toggle('alerting', {json.dumps(bool(cards))}); true"
    )


HITS = """JSON.stringify([...document.querySelectorAll(%s)].filter(b => b.offsetParent)
  .map(b => { const r = b.getBoundingClientRect();
    const at = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return {text: b.textContent.trim(), left: r.left, right: r.right, top: r.top,
            bottom: r.bottom, height: r.height, hit: !!at && (at === b || b.contains(at))}; }))"""


async def hits(tab: Tab, selector: str) -> list[dict[str, Any]]:
    return list(json.loads(await tab.value(HITS % json.dumps(selector))))


async def test_bug_341_every_cards_buttons_can_be_tapped(
    leaving: Scenario, fake_gcal: FakeGcal, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = await evening(leaving, fake_gcal)
    cards = every_card()
    shown = {name: [card] for name, card in cards.items()}
    shown["behind and parcels"] = [cards["behind"], cards["parcel"]]
    shown["up and ready"] = [cards["up"], cards["ready"]]
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=393, height=660
    ) as tab:
        await drawn(tab, page)
        for width, height in PHONES:
            await size(tab, width, height)
            upright = width < height
            shape = "phone" if upright else "phone-wide"
            assert await until(
                lambda shape=shape: tab.value(
                    f"document.documentElement.dataset.shape === {json.dumps(shape)}"
                )
            )
            tabs = await rect(tab, ".wall-tabs")
            for name, up in shown.items():
                await show(leaving, tab, monkeypatch, up)
                buttons = await hits(tab, "#wall-alerts .alert-buttons .alert-button")
                where = f"{name} at {width} x {height}: {buttons}"
                assert len(buttons) >= len(up), where
                for b in buttons:
                    assert b["hit"] and b["height"] >= 44, where
                    assert b["top"] >= 0 and b["left"] >= 0 and b["right"] <= width, where
                    assert b["bottom"] <= (tabs["top"] if upright else height), where
                    assert upright or b["left"] >= tabs["right"], where
                wide = await tab.value(
                    "[...document.querySelectorAll('.wall-alert')].some("
                    "c => c.scrollWidth > c.clientWidth + 1)"
                )
                assert not wide, f"{name} at {width} x {height} is cut off at the side"
            # a parcel's own button is a scroll away at most
            await show(leaving, tab, monkeypatch, [cards["parcel"]])
            found: list[dict[str, Any]] = []

            async def last_is_hit(found: list[dict[str, Any]] = found) -> bool:
                # scrolled and looked at again until it's so: a busy machine can still be
                # laying the card out (PR 192's run)
                await tab.value(
                    "[...document.querySelectorAll('.alert-row .alert-button')].pop()"
                    ".scrollIntoView({block: 'center'}); true"
                )
                found[:] = await hits(tab, ".alert-row .alert-button")
                return bool(found[-1]["hit"])

            assert await until(last_is_hit), f"parcel at {width} x {height}: {found}"


@pytest.mark.parametrize(("width", "height"), [(393, 760), (844, 390)])
async def test_bug_328_the_card_is_over_the_page_on_every_tab(
    leaving: Scenario,
    fake_gcal: FakeGcal,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    height: int,
) -> None:
    page = await evening(leaving, fake_gcal)
    card = every_card()["behind"]
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=width, height=height
    ) as tab:
        await drawn(tab, page)
        for name in ("today", "lists", "people"):
            await tab.value(f"document.querySelector('.wall-tab[data-tab={name}]').click(); true")
            if name == "people":
                assert await until(
                    lambda: tab.value("!!document.querySelector('#wall-view .wall-page')")
                )
            await show(leaving, tab, monkeypatch, [card])
            parts = await hits(tab, "#wall-alerts :is(.alert-count, .alert-button)")
            assert len(parts) == 3 and all(p["hit"] for p in parts), (name, parts)
            # tucked, the strip is over the page's top, and the page starts under it
            await tab.value("document.getElementById('wall-alerts').click(); true")
            strip = await rect(tab, ".wall-alert")
            assert (await rect(tab, ".wall-top"))["top"] >= strip["bottom"], name
            if name == "people":
                assert (await rect(tab, "#wall-view .wall-page"))["top"] >= strip["bottom"]
            assert (await hits(tab, "#wall-alerts .alert-count"))[0]["hit"], name
            await tab.value("document.querySelector('.wall-alert').click(); true")
        # a sheet opened from People is still over the card (bug #285)
        await tab.value(
            "document.getElementById('wall-view').innerHTML ="
            ' \'<div class="wall-sheet" id="sheet">A sheet</div>\'; true'
        )
        assert await tab.value(
            "document.elementFromPoint(innerWidth / 2, innerHeight / 2).id === 'sheet'"
        )
