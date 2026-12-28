"""KB7: the baby card on the wall, day and night."""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, baby_logs, shifts
from themi import clock
from themi.accounts import Child
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.baby import TAPPABLE, BabySettings
from themi_home.baby_doses import ChildMedicines
from themi_home.baby_wall import BabyWall
from themi_home.wall import WallModule

PACIFIC = ZoneInfo("America/Los_Angeles")
GOLDEN = Path(__file__).parent.parent / "golden"


@pytest.fixture
async def wall(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PACIFIC)


async def get_part(s: Scenario, part: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        return (await client.get(f"/wall/part/{part}", headers={"HX-Request": "true"})).text


async def post_tap(s: Scenario, **form: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        page = await client.get("/wall")
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        response = await client.post("/wall/baby", data={**form, "csrf": csrf})
        assert response.status_code == 200
        return response.text


def card(html: str) -> str:
    """The card's words, as the family reads them."""
    found = re.search(r'<div class="wall-baby.*?<!-- /baby -->', html, re.DOTALL)
    assert found is not None, "no baby card"
    return unescape(words(found.group(0)))


def labels(html: str) -> list[str]:
    """What the card's buttons say to a screen reader: by day they're icons alone (F93)."""
    found = re.search(r'<div class="wall-baby.*', html, re.DOTALL)
    assert found is not None
    return [
        unescape(label)
        for label in re.findall(r'hx-post="/wall/baby"[^>]*aria-label="(.*?)"', found.group(0))
    ]


def golden(name: str, text: str) -> None:
    path = GOLDEN / name
    if os.environ.get("THEMI_WRITE_GOLDEN"):
        path.write_text(text + "\n")
    assert text + "\n" == path.read_text()


def an_afternoon(s: Scenario) -> Child:
    clock.freeze(at(13, 14, 0))
    allie = allie_as_a_baby(s)
    erin = s.member("Erin")
    logs = baby_logs(s)
    logs.log(allie.id, "diaper", {"diaper": "wet"}, at=at(13, 13, 50), by=erin)
    logs.log(allie.id, "feed", {"amount": "4oz", "side": "left"}, at=at(13, 14, 10), by=erin)
    logs.log(allie.id, "sleep", at=at(13, 14, 25), by=erin)
    shifts(s).set(erin, erin, date(2026, 12, 13))
    clock.freeze(at(13, 15, 0))
    return allie


async def test_the_day_layout(wall: Scenario) -> None:
    an_afternoon(wall)
    text = card(await get_part(wall, "columns"))
    golden("baby_card_day.txt", text)
    assert "total" not in text.lower()


async def test_the_night_layout(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    husband = wall.member("Husband")
    shifts(wall).set(husband, husband, date(2026, 12, 13))
    logs = baby_logs(wall)
    logs.log(allie.id, "wake", at=at(14, 0, 30), by=husband)
    logs.log(allie.id, "feed", {"amount": "4oz"}, at=at(14, 0, 40), by=husband)
    logs.log(allie.id, "sleep", at=at(14, 1, 5), by=husband)
    clock.freeze(at(14, 3, 10))
    golden("baby_card_night.txt", card(await get_part(wall, "night")))


async def test_a_tap_logs_it(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    html = await post_tap(wall, child=str(allie.id), kind="wake", amount="", diaper="")
    assert "Awake 0 min" in card(html)
    last = baby_logs(wall).last(allie.id, "wake")
    assert last is not None and last.at == clock.now() and last.logged_by is None
    # at night on a frame, it's the parent on shift's
    clock.freeze(at(14, 2, 0))
    await post_tap(wall, child=str(allie.id), kind="feed", amount="4oz", diaper="", part="night")
    fed = baby_logs(wall).last(allie.id, "feed")
    assert fed is not None and fed.by_name == "Erin" and fed.details == {"amount": "4oz"}
    # nothing that isn't a button
    await post_tap(wall, child=str(allie.id), kind="dose", amount="", diaper="")
    assert baby_logs(wall).last(allie.id, "dose") is None


async def test_no_card_without_a_baby(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    erin = wall.member("Erin")
    wall.app.store.create_child(
        erin,
        "Beatrice",
        date(2026, 9, 1),
        nickname="Bea",
        pronouns="she",
        guardians=adults(wall.app.store),
    )  # stage off
    assert "wall-baby" not in await get_part(wall, "columns")


async def test_no_card_without_the_module(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    clock.freeze(at(13, 15, 0))
    options = connector_options(timezone=family.family.timezone)
    modules = [m for m in family_modules(options) if m.name != "children_baby"]
    off = Scenario(family, fake_telegram, modules=[*modules, WallModule()])
    await off.start()
    try:
        assert off.app.services.maybe(keys.baby_wall) is None
        assert "wall-baby" not in await get_part(off, "columns")
    finally:
        await off.stop()


async def test_f88_no_card_by_day_until_something_is_logged(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    allie, erin = allie_as_a_baby(wall), wall.member("Erin")
    assert "wall-baby" not in await get_part(wall, "columns")
    shifts(wall).set(erin, erin, date(2026, 12, 13))
    baby_logs(wall).log(allie.id, "dose", {"medicine": "Tylenol"}, by=erin)
    assert "wall-baby" not in await get_part(wall, "columns")  # the card doesn't show a dose
    clock.freeze(at(14, 2, 0))  # at night, who's on is worth reading
    assert "Erin's on tonight" in unescape(words(await get_part(wall, "night")))
    clock.freeze(at(14, 15, 0))
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=erin)
    assert "Fed 3:00 · 4oz" in card(await get_part(wall, "columns"))


async def test_f89_a_second_down_on_the_wall_keeps_the_naps_start(wall: Scenario) -> None:
    allie = an_afternoon(wall)  # down since 2:25, no waking ever logged
    html = await post_tap(wall, child=str(allie.id), kind="sleep", amount="", diaper="")
    text = card(html)
    assert "since 2:25" in text and labels(html)[:3] == ["Log a feed", "Log a diaper", "She's up"]
    await post_tap(wall, child=str(allie.id), kind="wake", amount="", diaper="")
    clock.freeze(at(13, 15, 20))
    html = await post_tap(wall, child=str(allie.id), kind="wake", amount="", diaper="")
    assert "Awake 20 min" in card(html) and "Down for a nap" in labels(html)


async def test_f91_the_wall_asks_how_much(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    logs = baby_logs(wall)
    html = await post_tap(wall, child=str(allie.id), ask="feed")
    text = card(html)
    assert "How much? No amount" in text and "Log 4oz" in text and "Asleep" not in text
    assert 'name="ounces" min="1" max="8" step="0.5" value="4"' in html  # F95: the last feed's
    assert "data-hold-for" in html  # the columns' refresh waits for the answer
    assert "How much?" not in card(await post_tap(wall, child=str(allie.id), back="1"))
    html = await post_tap(wall, child=str(allie.id), kind="feed", ounces="5.5")
    assert "Fed 3:00 · 5.5oz" in card(html) and "Undo 5.5oz feed" in labels(html)
    assert 'value="5.5"' in await post_tap(wall, child=str(allie.id), ask="feed")
    fed = logs.last(allie.id, "feed")
    assert fed is not None
    text = card(await post_tap(wall, child=str(allie.id), undo=fed.key))
    assert "Fed 2:10 · 4oz" in text and "Undo" not in text  # a second tap finds nothing
    # at night it's the night card that asks
    clock.freeze(at(14, 2, 0))
    html = await post_tap(wall, child=str(allie.id), ask="feed", part="night")
    assert "wall-baby-night" in html and "How much?" in card(html)


async def test_f91_undo_goes_after_ten_minutes(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    logs = baby_logs(wall)
    logs.log(allie.id, "diaper", {"diaper": "wet"})
    assert "Undo wet diaper" in labels(await get_part(wall, "columns"))
    clock.freeze(at(13, 15, 11))
    assert "Undo" not in card(await get_part(wall, "columns"))
    wet = logs.last(allie.id, "diaper")
    assert wet is not None
    await post_tap(wall, child=str(allie.id), undo=wet.key)  # from a page left open
    assert logs.last(allie.id, "diaper") == wet


async def test_kb14_nursing_asks_which_side(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    allie = allie_as_a_baby(wall)
    baby_logs(wall).log(allie.id, "feed", {"side": "left"}, at=at(13, 12, 0))
    html = await get_part(wall, "columns")
    assert '"ask": "feed"' in unescape(html) and "Log a feed" in labels(html)
    assert "Fed 12:00 · left" in card(html)
    child = str(allie.id)
    html = await post_tap(wall, child=child, ask="feed")
    assert card(html).startswith("A Which side? Back Left Right Both") and "range" not in html
    html = await post_tap(wall, child=child, kind="feed", side="both")
    assert "Fed 3:00 · both" in card(html) and "Undo both sides feed" in labels(html)
    await post_tap(wall, child=child, kind="feed", side="<b>")
    fed = baby_logs(wall).last(allie.id, "feed")
    assert fed is not None and fed.details == {}
    clock.freeze(at(14, 2, 0))
    html = await post_tap(wall, child=child, ask="feed", part="night")
    assert "Which side? Back Left Right Both" in card(html)


async def test_kb14_who_does_both_has_the_slider_and_the_sides(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    allie, logs = allie_as_a_baby(wall), baby_logs(wall)
    child = str(allie.id)
    logs.log(allie.id, "feed", {"side": "left"}, at=at(13, 9, 0))
    await post_tap(wall, child=child, kind="feed", ml="120")  # the first bottle: both now
    fed = logs.last(allie.id, "feed")
    assert fed is not None and fed.details == {"amount": "120ml"}
    for part, hour in (("", 15), ("night", 23)):
        clock.freeze(at(13, hour, 30))
        html = await post_tap(wall, child=child, ask="feed", part=part)
        assert "Bottle or side?" in card(html) and "Log 120ml" in card(html)
        assert card(html).index("Log 120ml") < card(html).index("Left Right Both sides")
        assert "No amount" not in card(html)
        assert 'name="ml" min="30" max="240" step="10" value="120"' in html
    for hours in range(31):  # a month on, only bottles
        logs.log(allie.id, "feed", {"amount": "150ml"}, at=at(14, 0) + timedelta(hours=hours))
    clock.freeze(at(15, 9, 0))
    text = card(await post_tap(wall, child=child, ask="feed"))
    assert "How much? No amount" in text and "Log 150ml" in text and "Left" not in text


async def test_kb14_before_any_feed_the_settings_can_say(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    allie, logs = allie_as_a_baby(wall), baby_logs(wall)
    logs.log(allie.id, "wake")
    child = str(allie.id)
    asks = {"": None, "bottles": "How much?", "nursing": "Which side?", "both": "Bottle or side?"}
    for fed, question in asks.items():
        wall.app.store.save_household(wall.member("Erin"), BabySettings, fed=fed)
        html = await get_part(wall, "columns")
        assert ('"ask": "feed"' in unescape(html)) == bool(question)
        if question:
            assert question in card(await post_tap(wall, child=child, ask="feed"))
    logs.log(allie.id, "feed", {"side": "left"})


async def test_f92_the_wall_asks_which_diaper(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    assert "Log a diaper" in labels(await get_part(wall, "columns"))
    text = card(await post_tap(wall, child=str(allie.id), ask="diaper"))
    assert "What kind? Back Wet Dirty Both" in text
    html = await post_tap(wall, child=str(allie.id), kind="diaper", diaper="dirty")
    assert "Diaper 3:00" in card(html) and "Undo dirty diaper" in labels(html)
    clock.freeze(at(14, 2, 0))
    text = card(await post_tap(wall, child=str(allie.id), ask="diaper", part="night"))
    assert "What kind?" in text


async def test_f93_the_day_card_keeps_its_place_and_says_when_it_was_another_day(
    wall: Scenario,
) -> None:
    clock.freeze(at(13, 15, 0))
    allie = allie_as_a_baby(wall)
    logs = baby_logs(wall)
    logs.log(allie.id, "diaper", {"diaper": "wet"}, at=at(13, 14, 0))
    html = await get_part(wall, "columns")
    assert "Fed none yet" in card(html)  # and every button's there from the first log
    assert labels(html) == ["Log a feed", "Log a diaper", "Down for a nap", "Undo wet diaper"]
    logs.log(allie.id, "feed", {"amount": "4oz"}, at=at(12, 14, 0))
    assert "Fed Sat 2:00" in card(await get_part(wall, "columns"))  # not this afternoon's


async def test_f96_at_night_shes_a_few_words_and_plain_icons(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    clock.freeze(at(14, 2, 0))
    baby_logs(wall).log(allie.id, "wake", at=at(14, 1, 48))
    html = await get_part(wall, "night")
    assert card(html).startswith("Allie's awake, 12 min Fed 2:10 pm, 4oz, left side")
    assert labels(html)[:3] == ["Log a feed", "Log a diaper", "Down to sleep"]
    assert "tone-" not in html and "wall-baby-pill" not in html  # no colour, no box
    assert "on tonight" not in card(await get_part(wall, "columns"))
    html = await post_tap(wall, child=str(allie.id), kind="feed", ounces="4.5", part="night")
    assert "Fed 2:00 am, 4.5oz" in card(html) and "4.5oz feed logged Undo" in card(html)


async def test_no_button_on_the_card_stands_out(wall: Scenario) -> None:
    """Michael, 2026-12-16: the bottle was filled in, as if it were on, or a feed were due."""
    allie = an_afternoon(wall)
    day = await get_part(wall, "columns")
    clock.freeze(at(14, 2, 0))
    baby_logs(wall).log(allie.id, "wake", at=at(14, 1, 48))
    night = await get_part(wall, "night")
    for page, plain in ((day, "wall-baby-b"), (night, "baby-night-round")):
        assert re.findall(rf'class="({plain}(?: [^"]*)?)"', page) == [plain] * 3


# ----- KB11: the card opens, and a time can be picked ---------------------------------------


def sent(moment: datetime) -> str:
    return to_utc_iso(moment)


async def test_kb11_a_tap_opens_the_card_and_another_closes_it(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    closed = await get_part(wall, "columns")
    assert 'aria-expanded="false"' in closed and "wall-baby-more" not in closed
    html = await post_tap(wall, child=str(allie.id), pick="1", open="1")
    text = card(html)
    assert text.startswith(card(closed))  # what it said stays where it was
    assert "Now when it happened 15 min 30 min 1 hr 2 hr" in text
    assert 'aria-expanded="true"' in html and 'data-hold-for="60"' in html
    assert "dirty" not in text  # none was ever logged
    html = await post_tap(wall, child=str(allie.id), pick="1")
    assert card(html) == card(closed)
    # at night the card is as it was, whatever a page left open sends
    clock.freeze(at(14, 2, 0))
    html = await post_tap(wall, child=str(allie.id), pick="1", open="1", part="night")
    assert "wall-baby-more" not in html


async def test_kb11_what_was_forgotten_is_logged_when_it_happened(wall: Scenario) -> None:
    allie, logs = an_afternoon(wall), baby_logs(wall)
    then = sent(at(13, 13, 0))
    html = await post_tap(wall, child=str(allie.id), pick="1", open="1", at=then)
    assert "1:00 pm 2 hr ago" in card(html) and "wall-baby then" in html
    assert f'"at": "{sent(at(13, 12, 55))}"' in unescape(html)  # five minutes earlier
    html = await post_tap(
        wall, child=str(allie.id), kind="diaper", diaper="dirty", open="1", at=then
    )
    text = card(html)
    assert "Diaper 1:50" in text and "Dirty diaper at 1:00 Undo" in text  # not the last one
    assert "Now when it happened" in text  # and it's now again
    assert "Last dirty diaper at 1:00." in text
    dirty = logs.last_dirty(allie.id)
    assert dirty is not None and dirty.at == at(13, 13, 0)
    text = card(await post_tap(wall, child=str(allie.id), undo=dirty.key, open="1"))
    assert "dirty" not in text.lower() and logs.last_dirty(allie.id) is None


async def test_kb11_a_forgotten_nap_is_two_taps(wall: Scenario) -> None:
    allie, logs = an_afternoon(wall), baby_logs(wall)  # down since 2:25
    logs.log(allie.id, "wake", at=at(13, 11, 0))
    down, up = sent(at(13, 12, 30)), sent(at(13, 13, 10))
    child = str(allie.id)
    html = await post_tap(wall, child=child, pick="1", open="1", at=down)
    assert "Down for a nap" in labels(html)  # she was up then, whatever she is now
    await post_tap(wall, child=child, kind="sleep", open="1", at=down)
    html = await post_tap(wall, child=child, pick="1", open="1", at=up)
    assert "She's up" in labels(html)
    text = card(await post_tap(wall, child=child, kind="wake", open="1", at=up))
    assert "Asleep 35 min" in text and "Awake at 1:10" in text
    kinds = [(e.kind, e.at) for e in logs.between(allie.id, at(13, 12, 0), at(13, 15, 0))]
    assert ("sleep", at(13, 12, 30)) in kinds and ("wake", at(13, 13, 10)) in kinds


@pytest.mark.parametrize(
    "when", [at(13, 15, 30).isoformat(), at(12, 14, 0).isoformat(), "2026-12-13T13:00", "noon"]
)
async def test_kb11_a_time_it_cant_be_logs_nothing(wall: Scenario, when: str) -> None:
    """Still to come, over a day ago, without a zone, or not a time."""
    allie, logs = an_afternoon(wall), baby_logs(wall)
    text = card(await post_tap(wall, child=str(allie.id), kind="feed", open="1", at=when))
    assert "Fed 2:10 · 4oz" in text and "Undo" not in text
    fed = logs.last(allie.id, "feed")
    assert fed is not None and fed.at == at(13, 14, 10)


# ----- KB12: doses from the card ------------------------------------------------------------


async def test_kb12_a_dose_is_two_taps_and_asks_when_its_too_soon(wall: Scenario) -> None:
    allie, logs, erin = an_afternoon(wall), baby_logs(wall), wall.member("Erin")
    medicines = wall.app.services.get(ChildMedicines)
    child = str(allie.id)
    html = await post_tap(wall, child=child, ask="meds", open="1")
    assert "No medicines are saved. Tell Themi in chat" in card(html)
    tylenol = medicines.save(erin, allie.id, "Tylenol", "2.5ml", every_hours=6)
    medicines.save(erin, allie.id, "Amoxicillin", "5ml")
    medicines.stop(erin, allie.id, "Amoxicillin")
    # names are up only once Meds is tapped
    assert "Tylenol" not in await post_tap(wall, child=child, pick="1", open="1")
    text = card(await post_tap(wall, child=child, ask="meds", open="1"))
    assert "Which one?" in text and "Tylenol, 2.5ml none lately" in text
    assert "Amoxicillin" not in text

    one, picked = str(tylenol.id), sent(at(13, 13, 0))
    html = await post_tap(wall, child=child, ask="dose", medicine=one, open="1", at=picked)
    assert "Tylenol, 2.5ml" in card(html) and "This logs it as given at 1:00. Log it" in card(html)
    assert logs.last(allie.id, "dose") is None  # picking logs nothing
    log = {"child": child, "kind": "dose", "medicine": one, "open": "1"}
    text = card(await post_tap(wall, **log, seen="", at=picked))
    assert "Tylenol, 2.5ml last at 1:00" in text  # back at the list, which says so
    first = logs.last(allie.id, "dose")
    assert first is not None and first.at == at(13, 13, 0) and first.by_name == ""
    assert first.details == {"medicine": "Tylenol", "dose": "2.5ml"}
    # a second tap doesn't log another: it asks, in the guard's words
    text = card(await post_tap(wall, **log, seen="", at=picked))
    assert "Allie had Tylenol at 1:00, logged on the wall (0 minutes before this one)." in text
    html = await post_tap(wall, child=child, ask="dose", medicine=one, open="1")
    assert "(2 hours before this one). Her saved instructions say every 6 hours." in card(html)
    asks = labels(html)
    assert asks.index("Don't log it") < asks.index("Log it anyway")
    await post_tap(wall, **log, seen=first.key)
    second = logs.last(allie.id, "dose")
    assert second is not None and second.key != first.key and second.at == clock.now()
    await post_tap(wall, **log, seen=first.key)  # "anyway", tapped twice
    assert len([d for d in logs.between(allie.id, at(13, 0), at(14, 0)) if d.kind == "dose"]) == 2
    # no Undo, on the card or by its key
    assert "dose" not in TAPPABLE
    html = await post_tap(wall, child=child, undo=second.key, open="1")
    assert "Undo" not in card(html) and logs.last(allie.id, "dose") == second


async def test_kb12_only_a_saved_medicine_and_only_a_guardian(wall: Scenario) -> None:
    allie, logs, erin = an_afternoon(wall), baby_logs(wall), wall.member("Erin")
    medicines = wall.app.services.get(ChildMedicines)
    baby_wall = wall.app.services.get(BabyWall)
    old = medicines.save(erin, allie.id, "Tylenol", "2.5ml")
    medicines.stop(erin, allie.id, "Tylenol")
    log = {"child": str(allie.id), "kind": "dose", "open": "1"}
    for medicine in (str(old.id), "0", "", "x"):
        text = card(await post_tap(wall, **log, medicine=medicine))
        assert "Log it" not in text
    now = medicines.save(erin, allie.id, "Tylenol", "2.5ml")
    await post_tap(wall, **log, medicine=str(now.id), at=sent(at(13, 16, 0)))  # still to come
    form = {**log, "medicine": str(now.id)}
    stranger = replace(erin, id=9999)
    with pytest.raises(ValueError):
        baby_wall.give(form, stranger)
    assert logs.last(allie.id, "dose") is None
    assert baby_wall.give(form, erin)  # on her own phone, it's hers
    dose = logs.last(allie.id, "dose")
    assert dose is not None and dose.by_name == "Erin"


# ----- KB13: baths, and time away -----------------------------------------------------------


async def test_kb13_away_and_home_again_on_the_card(wall: Scenario) -> None:
    allie, logs = an_afternoon(wall), baby_logs(wall)
    child = str(allie.id)
    html = await post_tap(wall, child=child, ask="away", open="1")
    assert "Where to?" in card(html)
    assert labels(html)[-3:] == ["Grandparents'", "Daycare", "Somewhere else"]
    html = await post_tap(
        wall, child=child, kind="away", place="grandparents'", open="1", at=sent(at(13, 14, 40))
    )
    text = card(html)  # closed again, and the house in the moon's place
    assert text.startswith("A Allie at grandparents' Away 20m Fed 2:10 · 4oz Diaper 1:50")
    assert "wall-baby-more" not in html and "She's back home" in labels(html)
    await post_tap(wall, child=child, kind="away", place="daycare")  # a second tap: nothing
    gone = logs.away(allie.id)
    assert gone is not None and gone.details == {"place": "grandparents'"}

    clock.freeze(at(13, 17, 0))
    html = await post_tap(wall, child=child, ask="home")
    assert "Welcome back" in card(html) and 'name="slept"' in html
    assert "Don't know" in card(html) and "Save" in card(html)
    text = card(
        await post_tap(wall, child=child, kind="home", slept="90", fed="", wet="1", dirty="1")
    )
    assert "Awake 0 min" in text and "Home Undo" in text
    home = logs.last(allie.id, "home")
    assert home is not None and home.details == {"slept": "90", "wet": "1", "dirty": "1"}
    text = card(await post_tap(wall, child=child, pick="1", open="1"))
    assert "The last dirty diaper was while she was away." in text
    # Undo: away again, since when she left
    text = card(await post_tap(wall, child=child, undo=home.key))
    assert "Away 2h" in text
    await post_tap(wall, child=child, kind="home")  # "Don't know": home, and nothing made up
    home = logs.last(allie.id, "home")
    assert home is not None and home.details == {}


async def test_kb13_a_place_it_doesnt_offer_isnt_kept(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    text = card(await post_tap(wall, child=str(allie.id), kind="away", place="<b>x</b>"))
    assert text.startswith("A Allie Away 0m")


async def test_kb13_at_night_home_is_one_tap(wall: Scenario) -> None:
    allie, logs = an_afternoon(wall), baby_logs(wall)
    logs.log(allie.id, "away", {"place": "daycare"})
    clock.freeze(at(13, 23, 30))
    html = await get_part(wall, "night")
    assert "Allie's away, 8 hr 30 min" in card(html) and "She's back home" in labels(html)
    assert '"kind": "home"' in unescape(html) and '"ask": "home"' not in unescape(html)
    await post_tap(wall, child=str(allie.id), kind="home", part="night")
    assert logs.away(allie.id) is None


async def test_kb13_a_bath_is_a_tap_with_undo(wall: Scenario) -> None:
    allie, logs = an_afternoon(wall), baby_logs(wall)
    child = str(allie.id)
    await post_tap(wall, child=child, kind="bath", open="1")
    text = card(await post_tap(wall, child=child, kind="bath", open="1"))  # twice: one bath
    assert "Bath Undo" in text and "Bath last 3:00" in text
    bath = logs.last(allie.id, "bath")
    assert bath is not None and bath.at == clock.now()
    await post_tap(wall, child=child, undo=bath.key, open="1")
    assert logs.last(allie.id, "bath") is None


# ----- KB15: her day and week ---------------------------------------------------------------


async def test_kb15_her_day_opens_from_the_card(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    html = await post_tap(wall, child=str(allie.id), pick="1", open="1")
    assert f'hx-get="/wall/view/baby/{allie.id}"' in html and "Her day and week" in card(html)
    html = await post_tap(wall, child=str(allie.id), pick="1", open="1", part="baby")
    assert f'hx-get="/wall/view/baby/{allie.id}?on=together"' in html
    async with web_client(wall) as client:
        address = f"/wall/view/baby/{allie.id}"
        assert "wall-sheet" not in (await client.get(address)).text  # nobody's looking
        await frame(wall, client)
        page = (await client.get(address)).text
        said = unescape(words(page))
        assert "Allie's day" in said and "Slept 35 min. Fed once, 4oz in all. 1 diaper." in said
        assert "Averages come after 3 full days of logs." in said
        assert "Asleep since 2:25 pm, 35 min so far" in said and "4oz at 2:10 pm" in said
        assert "Her pediatrician can say what's usual for her." in said
        assert 'style="' not in page  # the site's CSP refuses it
        yesterday = unescape(words((await client.get(f"{address}?day=2026-12-12")).text))
        assert "Allie's Saturday" in yesterday and "Nothing is logged for this day." in yesterday
        assert "Allie's day" in unescape(words((await client.get(f"{address}?day=x")).text))
        back = (await client.get(f"{address}?on=together")).text
        assert 'hx-get="/wall/view/together"' in back and "&amp;on=together" in back
        assert (await client.get("/wall/view/baby/999")).status_code == 404


async def test_kb15_her_page_is_her_guardians(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    async with web_client(wall) as client:
        assert (await client.get("/children/baby")).status_code == 303  # signed out
        await sign_in(wall, client, "Erin")
        assert f"/children/baby?child={allie.id}" in unescape((await client.get("/children")).text)
        page = await client.get(f"/children/baby?child={allie.id}&day=2026-12-13")
        assert "Allie's day" in unescape(words(page.text)) and 'style="' not in page.text
        assert (await client.get("/children/baby?child=999")).status_code == 404
        children = wall.app.services.get(keys.children)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(children, "can_act_for", lambda member, child: False)
            assert (await client.get(f"/children/baby?child={allie.id}")).status_code == 404
            assert (await client.get(f"/wall/view/baby/{allie.id}")).status_code == 404


async def test_kb16_the_page_sends_itself_as_a_picture(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    address = f"/wall/view/baby/{allie.id}"
    async with web_client(wall) as client:
        await frame(wall, client)
        page = await client.get(address)
        assert "Send us today as a picture" in page.text and "Send us the week" in page.text
        csrf = (await client.get("/wall")).text.split('"X-CSRF-Token": "')[1].split('"')[0]
        sent = await client.post(f"{address}/picture", data={"which": "day", "csrf": csrf})
        assert "Sent to Erin and Husband." in sent.text
        gone = await client.post("/wall/view/baby/999/picture", data={"csrf": csrf})
        assert gone.status_code == 404
    assert len(wall.pictures("Erin")) == len(wall.pictures("Husband")) == 1
    async with web_client(wall) as client:
        await sign_in(wall, client, "Erin")
        page = (await client.get(f"/children/baby?child={allie.id}")).text
        csrf = page.split('name="csrf" value="')[1].split('"')[0]
        assert "Send me the week as a picture" in page
        form = {"child": str(allie.id), "day": "2026-12-13", "which": "week"}
        assert (await client.post("/children/baby", data=form)).status_code == 403
        sent = await client.post("/children/baby", data={**form, "csrf": csrf})
        assert sent.status_code == 303
        assert "Sent to you." in (await client.get(sent.headers["location"])).text
        form["child"] = "999"
        other = await client.post("/children/baby", data={**form, "csrf": csrf})
        assert other.status_code == 404
    assert len(wall.pictures("Erin")) == 2 and len(wall.pictures("Husband")) == 1
