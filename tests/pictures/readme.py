"""`make pictures`: the README's pictures (and the install guide's Modules page), taken again.

A demo family in the tests' fakes, its real pages opened in a headless Chrome, and the drawn
cards from their golden files, saved to `docs/images/`. The names are made up and have to
stay so: the repo is public. It's written as tests to use their fixtures, and the file isn't
called `test_*`, so a test run never collects it: only `make pictures` writes to `docs/`.

The pages use this computer's own fonts, so the same page looks a little different from
another machine. A picture that hasn't changed isn't written.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
from collections.abc import AsyncIterator
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from PIL import Image, ImageChops

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fakes.weather import FakeWeather
from tests.fixtures import cookbook
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration import test_wall_alerts
from tests.integration.test_session_page_browser import Tab, page_in_chrome, until
from tests.integration.test_wall_screen import step, task, with_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import a_sitter_card, baby_logs
from tests.scenarios.test_school import chore, jobs
from tests.scenarios.test_triage import ERIN, link
from tests.unit.test_cook_screen import lines
from tests.unit.test_cooking_note_sort import answer, op
from themi import clock
from themi.accounts import Child
from themi.config import load_template, parse_config
from themi.core import keys as core_keys
from themi.drawing.render import to_png
from themi_home import keys
from themi_home.appliances import Appliances
from themi_home.baby import BabySettings
from themi_home.body_double import GUIDED

ROOT = Path(__file__).resolve().parents[2]
IMAGES = ROOT / "docs" / "images"
GOLDEN = ROOT / "tests" / "golden" / "pictures"
PACIFIC = ZoneInfo("America/Los_Angeles")
DAY = date(2026, 10, 21)  # a Wednesday, the scenarios' own day
HOME = "12 Main St, Springfield"

# The week: (start, end), the day of October, what it is, and where.
EVENTS = (
    ((12, 0), (13, 0), 21, "Lunch with Dad", ""),
    ((15, 0), (16, 0), 21, "Dentist", "Smile Dental"),
    ((18, 30), (20, 0), 21, "Book club", ""),
    ((16, 0), (17, 0), 22, "Leo's piano lesson", ""),
    ((18, 0), (20, 0), 23, "Date night", ""),
    ((10, 0), (11, 0), 24, "Leo's soccer game", ""),
    ((14, 0), (16, 0), 24, "Ava's birthday party", ""),
    ((11, 0), (13, 0), 25, "Brunch at Mom's", ""),
    ((17, 0), (18, 0), 27, "Parent-teacher conference", ""),
    ((16, 0), (17, 0), 28, "Swim class", ""),
)
# Each day's high, low and weather code, from Wednesday.
WEATHER = ((58, 46, 61), (61, 47, 2), (64, 48, 0), (66, 50, 1), (63, 49, 3), (59, 46, 61),
           (60, 45, 2))  # fmt: skip
MAIL = ("Gather the mail", "Open the envelopes", "Discard the junk mail", "Find the water bill",
        "Open the water bill", "Open the banking app", "Enter the bill details",
        "Authorize the payment", "File the receipt")  # fmt: skip

# ----- saving a picture ---------------------------------------------------------------------


def save(name: str, png: bytes, width: int, crop: tuple[int, int, int, int] | None = None) -> None:
    """`docs/images/<name>.png`, at most `width` wide, in 256 colours; left alone when it
    would look the same."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    if crop:
        image = image.crop(crop)
    if image.width > width:
        height = round(image.height * width / image.width)
        image = image.resize((width, height), Image.Resampling.LANCZOS)
    small = image.quantize(
        256, method=Image.Quantize.MAXCOVERAGE, kmeans=4, dither=Image.Dither.NONE
    )
    path = IMAGES / f"{name}.png"
    if path.exists():
        old = Image.open(path).convert("RGB")
        new = small.convert("RGB")
        if old.size == new.size and ImageChops.difference(old, new).getbbox() is None:
            print(f"  same     {name}.png")
            return
    small.save(path, optimize=True)
    print(f"  written  {name}.png")


async def shot(tab: Tab, width: int, height: int, scale: float = 1, *, dark: bool = False) -> bytes:
    """What the tab shows at that size, in its light or dark look."""
    await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                   deviceScaleFactor=scale, mobile=False)  # fmt: skip
    look = [
        {"name": "prefers-color-scheme", "value": "dark" if dark else "light"},
        {"name": "prefers-reduced-motion", "value": "reduce"},
    ]  # nothing caught mid-pulse
    await tab.call("Emulation.setEmulatedMedia", features=look)
    await asyncio.sleep(1.2)  # its transitions, and the wall fitting itself to the size
    answer = await tab.call("Page.captureScreenshot", format="png")
    return base64.b64decode(answer["result"]["data"])


async def both(
    tab: Tab, name: str, size: tuple[int, int, float], width: int,
    crop: tuple[int, int, int, int] | None = None,
) -> None:  # fmt: skip
    """The light picture and the dark one."""
    for dark in (False, True):
        save(f"{name}{'-dark' if dark else ''}", await shot(tab, *size, dark=dark), width, crop)


async def go(tab: Tab, path: str, ready: str = "main") -> None:
    """Another page of the site, as the person signed in on the tab."""
    await tab.call("Emulation.setScrollbarsHidden", hidden=True)  # from the next page on
    await tab.value("window.leaving = true")
    await tab.value(f"window.location.href = {json.dumps(path)}; true")
    assert await until(lambda: tab.value(
        "!window.leaving && document.readyState === 'complete'"
        f" && !!document.querySelector({json.dumps(ready)})"
    )), f"{path} never loaded"  # fmt: skip


async def hold(tab: Tab, shown: str, words: str) -> None:
    """Waits until `shown` says `words`, then stops the page's timers, so a countdown reads
    the same on every run and in both looks."""
    stop = "for (let i = setTimeout(() => {}); i; i--) { clearTimeout(i); clearInterval(i); }"
    said = f"(document.querySelector({json.dumps(shown)}) || {{}}).textContent"
    assert await until(
        lambda: tab.value(
            f"(() => {{ if (({said} || '').trim() !== {json.dumps(words)}) return false;"
            f" {stop} return true; }})()"
        ),
        seconds=15,
    ), f"{shown} never said {words}"


# ----- the demo family ----------------------------------------------------------------------


def at(hour: int, minute: int = 0, day: int = 21) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


@pytest.fixture
async def house(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
    fake_weather: FakeWeather,
) -> AsyncIterator[Scenario]:
    """The wall, Erin's calendar shared with the house, home on the map and the weather."""
    s = with_wall(family, fake_telegram, google=fake_google, gcal=fake_gcal, travel=fake_travel,
                  weather=fake_weather)  # fmt: skip
    await s.start()
    try:
        async with web_client(s) as site:
            await link(s, site, fake_google, "Erin", ERIN)
        fake_travel.place(HOME, 37.700, -122.400)
        fake_travel.place("Smile Dental", 37.780, -122.420)
        fake_travel.minutes = 35
        await s.app.services.get(keys.travel).set_home(HOME)
        for day, (high, low, code) in enumerate(WEATHER):
            fake_weather.day(day, high=high, low=low, code=code)
        fake_weather.span(0, 17, 21, chance=80, rain=0.1, code=61)
        await s.app.services.get(core_keys.weather).refresh()
        test_wall_alerts.share(s)
        yield s
    finally:
        await s.stop()


def maya(s: Scenario) -> Child:
    """The baby, eleven weeks old."""
    erin = s.member("Erin")
    child = s.app.store.create_child(erin, "Maya", date(2026, 8, 3), pronouns="she")
    s.app.services.get(keys.children).turn_on(erin, child.id, "baby")
    return child


async def leo(s: Scenario) -> Child:
    """Eight, with his own column: two jobs he chose and a routine done with him."""
    erin, children = s.member("Erin"), s.app.services.get(keys.children)
    child = s.app.store.create_child(erin, "Leo", date(2018, 5, 14), pronouns="he")
    for stage in ("little", "school"):
        children.turn_on(erin, child.id, stage)
    for grant in ("wall_column", "tick"):
        children.give(erin, child.id, grant)
    board = s.app.services.get(core_keys.taskboard)
    chosen = [await chore(s, "Feed the birds", "Husband"), await chore(s, "Set the table")]
    for job in chosen:
        await board.reschedule(job.id, DAY)
    jobs(s).choose(erin, child.id, [job.id for job in chosen])
    routines = s.app.services.get(core_keys.routines)
    ready, _ = routines.set(erin, "Getting ready", time(7), time(12))
    for title in ("Get dressed", "Breakfast", "Brush teeth"):
        routines.add_item(ready, title)
    s.app.services.get(keys.little_routines).mark(erin, ready.id, child.id)
    return child


async def lists_and_chores(s: Scenario, gcal: FakeGcal) -> None:
    for start, end, day, title, place in EVENTS:
        gcal.add_event(ERIN, at(*start, day=day).isoformat(), at(*end, day=day).isoformat(),
                       summary=title, location=place)  # fmt: skip
    for title in ("Make the bed", "Take meds", "Water the plants"):
        step(s, "Erin", "Morning", title)
    for title in ("Feed the cats", "Unload the dishwasher"):
        step(s, "Husband", "Morning", title)
    await task(s, "Erin", "Clean the upstairs bathroom", due=DAY, chore=True)
    await task(s, "Husband", "Refill pet feeders", due=DAY, chore=True)
    for who, title in (("Erin", "Return library books"), ("Erin", "Book flu shots"),
                       ("Husband", "Fix the squeaky gate"),
                       ("Husband", "Order a new air filter")):  # fmt: skip
        await task(s, who, title)
    for title in ("Plan the pumpkin patch trip", "Hang the porch lights"):
        await task(s, "Erin", title, both="shared")
    erin, lists = s.member("Erin"), s.app.services.get(core_keys.lists)
    s.app.services.get(core_keys.groceries).add(
        ["Milk", "Eggs", "Bananas", "Coffee", "Spinach", "Diapers"], by=erin
    )
    for name, items in (("Hardware store", ["Furnace filter", "AA batteries"]),
                        ("Packing for Tahoe", ["Snow boots", "Tire chains"])):  # fmt: skip
        lists.add(lists.create(erin, name, personal=False), items, erin)


async def wednesday(
    s: Scenario, gcal: FakeGcal, now: datetime, *, baby: bool = True, child: bool = False
) -> None:
    """The family's day, at `now`: the baby down 35 minutes ago, fed 45 minutes before."""
    await lists_and_chores(s, gcal)
    if child:
        await leo(s)
    if baby:
        born, erin, sam = maya(s), s.member("Erin"), s.member("Husband")
        for ago, kind, details, by in ((125, "wake", {}, erin),
                                       (80, "feed", {"amount": "4oz"}, sam),
                                       (50, "diaper", {"diaper": "wet"}, erin),
                                       (35, "sleep", {}, erin)):  # fmt: skip
            clock.freeze(now - timedelta(minutes=ago))  # logged then: no Undo showing now
            baby_logs(s).log(born.id, kind, details, by=by)
    clock.freeze(now)
    await s.run_periodic("calendar.busy")
    s.app.db.execute("UPDATE members SET name = 'Sam' WHERE id = ?", (s.member("Husband").id,))


# ----- the pictures -------------------------------------------------------------------------


async def test_wall(house: Scenario, fake_gcal: FakeGcal) -> None:
    """The wall in landscape, and Leo's column close up."""
    await wednesday(house, fake_gcal, at(10, 5), child=True)
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=1920, height=1080) as tab:
        await go(tab, "/wall", ".wall-screen")
        await both(tab, "wall", (1920, 1080, 1), 1400)
        column = await tab.value(
            "JSON.stringify([...document.querySelectorAll('.wall-col')].pop()"
            ".getBoundingClientRect())"
        )
        box = json.loads(column)
        crop = (int(box["left"]) - 10, int(box["top"]) - 10, int(box["right"]) + 10,
                int(box["top"]) + 542)  # fmt: skip
        left, top, right, foot = crop
        await both(tab, "child-column", (1920, 1080, 2), 600,
                   (2 * left, 2 * top, 2 * right, 2 * foot))  # fmt: skip


async def test_wall_frame_and_phone(house: Scenario, fake_gcal: FakeGcal) -> None:
    await wednesday(house, fake_gcal, at(10, 5))
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=1080, height=1920) as tab:
        await go(tab, "/wall", ".wall-screen")
        await both(tab, "wall-frame", (1080, 1920, 1), 720)
        await shot(tab, 390, 844)  # the phone's size before its page loads
        await go(tab, "/wall", ".wall-screen")
        await both(tab, "wall-phone", (390, 844, 2), 600)


async def test_wall_alert(house: Scenario, fake_gcal: FakeGcal) -> None:
    """Almost time to go to the dentist, as a frame that's been tapped once shows it."""
    await wednesday(house, fake_gcal, at(14))
    await test_wall_alerts.at(house, 14, 10)  # the heads-up goes
    await test_wall_alerts.at(house, 14, 21)
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=1080, height=1920) as tab:
        await go(tab, "/wall", ".wall-alert")
        await tab.value(  # "Tap for sound" shows only until the first tap
            "(() => { const s = new CSSStyleSheet();"
            " s.replaceSync('.alert-sound { display: none !important }');"
            " document.adoptedStyleSheets = [s]; return true; })()"
        )
        await hold(tab, ".wall-alert .alert-count", "3:55")
        await both(tab, "wall-alert", (1080, 1920, 1), 720)


async def test_wall_at_night(house: Scenario, fake_gcal: FakeGcal) -> None:
    await wednesday(house, fake_gcal, at(23, 33))
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=390, height=860) as tab:
        await go(tab, "/wall", ".wall-screen")
        save("child-night", await shot(tab, 390, 860, 2), 600)  # black in both looks


async def test_sitter_card(house: Scenario) -> None:
    erin, child, logs = house.member("Erin"), maya(house), baby_logs(house)
    house.app.store.save_household(
        erin,
        BabySettings,
        sitter_routine=("7:00 Bottle, 4 to 5oz, warmed", "7:30 Bed, white noise on"),
        allergies="No known allergies",
        good_to_know=("She settles fastest with the green blanket",),
        contacts=("Erin (555) 010-2231", "Sam (555) 010-2232"),
    )
    for when, kind, details in ((at(13), "sleep", {}), (at(14, 10), "wake", {}),
                                (at(17, 15), "diaper", {"diaper": "wet"}),
                                (at(17, 30), "feed", {"amount": "4oz"})):  # fmt: skip
        clock.freeze(when)
        logs.log(child.id, kind, details, by=erin)
    clock.freeze(at(18, 40))
    token = await a_sitter_card(house, allow_logs=True)
    clock.resume()
    async with page_in_chrome(house, erin, "body", width=390, height=880) as tab:
        await go(tab, f"/sitter/{token}")
        await both(tab, "child-sitter", (390, 880, 2), 600)


async def test_cook_screen(scenario: Scenario) -> None:
    """Lasagna, on step 2 with its timer going and the oil in."""
    clock.unfreeze()
    cookbook.load(scenario.app.services)
    erin, cooking = scenario.member("Erin"), scenario.app.services.get(keys.cooking)
    lasagna = next(r for r in cooking.recipes.all() if r.name == "Lasagna")
    scenario.primary.queue_structured(
        lines(["bechamel sauce", "olive oil", "onion", "peeled tomatoes", "lasagna sheets",
               "parsley"])
    )  # fmt: skip
    session = await cooking.start(erin, lasagna)
    scenario.primary.queue_structured({"jobs": []})
    for action in ("next", "next", "goto:2"):
        await cooking.advance(session, action)
    async with page_in_chrome(scenario, erin, ".cook-moves", width=1180, height=720) as tab:
        await tab.value("document.querySelector('.cook-amounts .cook-amount').click(); true")
        assert cooking.timers is not None
        cooking.timers.start(erin, session, lasagna, "2", 2)
        await tab.value("window.themiCook.poll(); true")
        await hold(tab, ".cook-timer-left", "1:55")
        await both(tab, "cook-screen", (1180, 720, 1.4), 1400)


async def test_recipes(scenario: Scenario) -> None:
    """Pancakes' page, with a note from last time under step 4."""
    cookbook.load(scenario.app.services)
    scenario.app.db.execute("UPDATE recipe_books SET title = 'Our Family Cookbook' WHERE id = 1")
    erin, cooking = scenario.member("Erin"), scenario.app.services.get(keys.cooking)
    pancakes = next(r for r in cooking.recipes.all() if r.name == "Pancakes")
    heat = pancakes.steps[3].text
    assert cooking.notes is not None
    cooking.notes.add_on_page(pancakes, erin, step=3, said="browned too fast, lower heat")
    lower = op("replace_step", old=heat, new=[heat.replace("medium-low", "low")])
    scenario.primary.queue_structured(answer("change", summary="Lower the heat", ops=[lower]))
    await scenario.run_jobs()
    clock.resume()
    async with page_in_chrome(scenario, erin, "body", width=1120, height=900) as tab:
        await go(tab, f"/recipes/{pancakes.id}")
        await both(tab, "recipe-page", (1120, 900, 1.4), 1400)


async def test_body_double(scenario: Scenario) -> None:
    """Step 3 of sorting the mail."""
    clock.unfreeze()
    erin, board = scenario.member("Erin"), scenario.app.services.get(core_keys.taskboard)
    mail = await board.create(erin, "Sort the mail and pay the water bill", "errand", 3)
    await board.update(mail.id, erin, steps=list(MAIL))
    double = scenario.app.services.get(keys.body_double)
    await double.start(erin, mode=GUIDED, task=board.get(mail.id))
    for action in ("go", "next", "next"):
        session = double.current(erin)
        assert session is not None
        await double.act(session, action)
    async with page_in_chrome(scenario, erin, "body", width=390, height=760) as tab:
        await hold(tab, ".session-elapsed", "0:05")
        await both(tab, "body-double", (390, 760, 2), 520)


async def test_website(
    house: Scenario, fake_gcal: FakeGcal, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Home on a phone, from the list down; and on a computer, from the top (WS21)."""
    await wednesday(house, fake_gcal, at(10, 5), baby=False)
    around = ["Washer: finished at 9:42 am", "Robbie: stopped with a problem",
              "Cat Feeder: plenty of food (64% left)"]  # fmt: skip
    monkeypatch.setattr(Appliances, "at_a_glance", lambda _: around)  # no devices linked here
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=390, height=844) as tab:
        await go(tab, "/")
        await shot(tab, 390, 844, 2)
        await tab.value(
            "[...document.querySelectorAll('h2')].find(h => h.textContent.trim() ==="
            " 'On your list').scrollIntoView(); window.scrollBy(0, -92); true"
        )
        await both(tab, "phone-home", (390, 844, 2), 600)
        await tab.value("window.scrollTo(0, 0); true")
        await both(tab, "home-wide", (1280, 860, 1.25), 1400)  # WS21: Home on a computer


# Off in these pictures, so Browse has something to offer: the demo family runs nearly all of it.
NOT_YET = (
    "talks", "habits", "drawings", "cooking", "cooking_timers", "recipe_ideas", "gram_weights",
    "cookbook_save", "web_recipes", "recipe_groceries", "leftovers", "step_pictures",
    "music_offers", "spotify", "roborock", "catgenie", "tuya", "smarthq", "takeout",
    "expense_sync", "children_milestones", "children_tween", "trips", "noise_digest",
    "calendar_twins", "contacts", "safeway", "ourgroceries", "keep", "lg_fridge",
)  # fmt: skip


async def test_modules(house: Scenario) -> None:
    """The Modules page: Yours for the install guide; Browse and Cooking along's own page for
    the README."""
    services = house.app.services
    family = load_template("family").modules
    for name in NOT_YET:
        services.start_report.modules.pop(name, None)
    services.instance_config = parse_config({"modules": [f"-{n}" for n in NOT_YET if n in family]})
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=1000, height=780) as tab:
        await go(tab, "/modules")
        save("modules-page", await shot(tab, 1000, 780, 1.4), 1400)
        await go(tab, "/modules/browse")
        await both(tab, "modules-browse", (1000, 780, 1.4), 1400)
        await go(tab, "/modules/cooking")
        await both(tab, "module-cooking", (1000, 780, 1.4), 1400)


@pytest.mark.parametrize(
    ("golden", "name"),
    [
        ("busy", "day-card"),
        ("busy_dark", "day-card-dark"),
        ("week", "week"),
        ("week_dark", "week-dark"),
        ("tasks_family_chores", "chores"),
        ("recipe_grams", "recipe"),
    ],
)
def test_drawn_cards(golden: str, name: str) -> None:
    """The golden drawings (`make golden` writes those), without the family's own names."""
    svg = (GOLDEN / f"{golden}.svg").read_text()
    svg = svg.replace("Michael", "Sam").replace("MADICEN FAMILY", "FAMILY")
    save(name, to_png(svg, 1000), 1000)
