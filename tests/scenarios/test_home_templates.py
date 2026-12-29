"""TP6 to TP8: a day on each of the home pack's templates, as a new Themi starts on it: only the
website's chat, no accounts, with Private and without. And what each one says to whom."""

from __future__ import annotations

import re
from datetime import date, time, timedelta

import pytest

from tests.fixtures.households import House
from tests.scenarios.harness import START
from themi.accounts.at_home import at_home
from themi.config import available_modules, load_template, parse_config, resolve_start
from themi.settings import Settings
from themi.standard.burnout import NOBODY_TEXT
from themi.standard.day_summary import DaySummaryPreferences
from themi.storage.secrets import generate_key
from themi.web.welcome import steps
from themi_home.groceries import GroceryList as Groceries

TODAY = START.date()
NEW = ("just_me", "gentle_start", "housemates", "new_baby", "kitchen", "kitchen_wall")
OF_ONE = ("just_me", "gentle_start", "kitchen")
FAMILY_WORDS = re.compile(r"\b(?:partners?|famil(?:y|ies)|husband|wife|spouse)\b", re.IGNORECASE)
VALUES = re.compile(r"'family'")  # an argument's value, for a tool the model calls


def on(template: str, *adults: str, private: bool = False) -> House:
    return House("Number 9", *(adults or ("Ash",)), template=template, private=private)


def model_texts(house: House) -> dict[str, str]:
    """Everything the model is sent about what it is and can do, by where it's from."""
    services = house.app.services
    texts = {"system": services.system_text()}
    texts |= {f"group {g.name}": g.description for g in services.tools.groups()}
    for spec in services.tools.specs():
        fields = spec.input_schema.get("properties", {}).values()
        texts[spec.name] = " ".join([spec.description, *(p.get("description", "") for p in fields)])
    return texts


def with_google(template: str, *adults: str) -> House:
    """Every module on, set up with accounts that nothing here ever calls."""
    env = {
        "THEMI_SECRET_KEY": generate_key(), "GOOGLE_CLIENT_ID": "id",
        "GOOGLE_CLIENT_SECRET": "secret", "GOOGLE_MAPS_API_KEY": "maps", "TAVILY_API_KEY": "key",
    }  # fmt: skip
    modules, report = resolve_start(
        parse_config({"template": template}), Settings.from_mapping(env)
    )
    assert {m.name for m in modules} - {"mail", "calendars", "contact_books"} == set(
        load_template(template).modules
    )
    return House("Number 9", *adults, template=template, ready=(modules, report))


# ----- the words --------------------------------------------------------------------------------


@pytest.mark.parametrize("template", [*OF_ONE, "housemates"])
def test_the_model_is_told_of_no_family(template: str) -> None:
    house = with_google(template, "Ash")
    found = {
        where: FAMILY_WORDS.findall(VALUES.sub("", text))
        for where, text in model_texts(house).items()
    }
    assert {w: f for w, f in found.items() if f} == {}


@pytest.mark.parametrize("words", ["alone", "housemates"])
def test_every_phrase_said_another_way_is_still_there(words: str) -> None:
    """One the tools don't say any more is out of date: the family's wording is back."""
    using = [t for t in NEW if t in OF_ONE] if words == "alone" else ["housemates"]
    said, swaps = "", load_template(using[0]).swaps  # the same file for each
    for template in using:
        house = with_google(template, "Ash")
        house.app.services.tools._swaps = []  # as they'd be without it
        said += " ".join(" ".join(t.split()) for t in model_texts(house).values())
    # a longer phrase may be said before a shorter one it holds
    gone = [was for was in swaps if " ".join(was.split()) not in said]
    assert gone == []


def test_fixed_words_go_by_the_home() -> None:
    family = on("new_baby").store
    house = on("housemates", "Ash", "Bo").store
    text = "It'll show on the family calendar in a few minutes."
    assert at_home(family, text) == text
    assert at_home(house, text) == "It'll show on the shared calendar in a few minutes."
    assert at_home(house, "Family to-do") == "Shared to-do"
    assert at_home(house, "Family") == "Everyone"


# ----- a day --------------------------------------------------------------------------------------


@pytest.mark.parametrize("private", [False, True], ids=["", "private"])
@pytest.mark.parametrize("template", NEW)
async def test_a_day(template: str, private: bool) -> None:
    house = on(template, private=private)
    names = {m.name for m in house.app.modules}
    needs_account = {
        n for n in load_template(template).modules
        if (cls := available_modules()[n]).settings is not None or cls.requires
    }  # fmt: skip
    assert set(load_template(template).modules) - names <= needs_account | {"claude", "gemini"}
    house.primary.queue_text("Hello, Ash.")
    assert await house.say("Ash", "hello") == ["Hello, Ash."]
    if "tasks" in names:
        await a_chore(house)
    if "groceries" in names:
        house.primary.queue_tool_call("add_to_grocery_list", {"items": ["rice"]})
        house.primary.queue_text("Rice is on the list.")
        assert await house.say("Ash", "Add rice to the grocery list")
        assert [i.name for i in house.app.services.get(Groceries).needed()] == ["rice"]
    if "burnout" in names:
        (said,) = await house.burnt_out("Ash")
        assert "partner" not in said.lower() and NOBODY_TEXT not in said
    for page in await menu(house, "Ash"):
        await house.page("Ash", page)  # each one opens


async def a_chore(house: House) -> None:
    ash = house.member("Ash")
    house.store.save_preferences(ash, ash.id, DaySummaryPreferences, morning_summary="08:30")
    chore = await house.task("Ash", "Water the plants", TODAY + timedelta(days=1))
    await house.at(START + timedelta(hours=23, minutes=30))
    if any(t.name == "calendar.morning" for t in house.app.periodic):
        await house.run_periodic("calendar.morning")
        await house.advance()
        assert any(t.startswith("Morning, Ash.") for t in house.inbox("Ash"))
    await house.board.complete(chore.id, ash)
    assert house.board.get(chore.id).status == "done"


async def menu(house: House, name: str) -> list[str]:
    """The pages More leads to."""
    more = await house.page(name, "/more")
    found = re.findall(r'href="(/[a-z][a-z/_-]*)"', more)
    skip = ("/static", "/logout", "/more")
    return [p for p in dict.fromkeys(found) if not p.startswith(skip)]


# ----- TP7: a baby, and a wall --------------------------------------------------------------------


async def test_new_baby_starts_with_no_child() -> None:
    house = on("new_baby", "Ash")
    page = await house.page("Ash", "/children")
    assert "Add" in page
    house.store.create_child(house.member("Ash"), "Robin", date(2026, 10, 1), pronouns="they")
    assert "Robin" in await house.page("Ash", "/children")
    assert "partner" not in house.app.services.system_text().lower()


async def test_the_wall_with_no_calendar_has_the_rest() -> None:
    house = on("kitchen_wall", "Ash", "Bo")
    ash, words = house.member("Ash"), {"family": "Family"}
    assert not next(s for s in steps(house.app, ash, words) if s.key == "wall").done
    assert "calendar" not in {m.name for m in house.app.modules}
    await house.task("Ash", "Water the plants")
    wall = await house.wall()
    assert "Water the plants" in wall and "Ash" in wall and "Bo" in wall
    assert next(s for s in steps(house.app, ash, words) if s.key == "wall").done


# ----- TP8: housemates ----------------------------------------------------------------------------


def seen(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.DOTALL)
    return " ".join(re.sub(r"<[^>]+>", " ", page).split())


@pytest.fixture
def housemates() -> House:
    return on("housemates", "Dana", "Eli", "Finn")


async def test_no_page_says_family_or_partner(housemates: House) -> None:
    """Your people is where two of them who are a couple can say so: the one place that asks."""
    for name in ("Dana", "Finn"):  # an admin, and someone who isn't
        for path in [*await menu(housemates, name), "/", "/more"]:
            page = seen(await housemates.page(name, path))
            if path.startswith(("/people", "/settings", "/more")):
                page = re.sub(r"\b(?:[Yy]our|My) partners\b|\bPartners\b", "", page)
                page = page.replace("Not my partner", "").replace("My partner", "")
            assert FAMILY_WORDS.findall(page) == [], path


async def test_a_compiled_page_is_reworded_for_each_home(housemates: House) -> None:
    """Jinja works out a filter on fixed words once, as it compiles: the words must not stay
    those of the home it was compiled for."""
    store = housemates.store
    for words, calendar in (("family", "the family calendar"), ("house", "the shared calendar")):
        store.home_words = words
        assert calendar in seen(await housemates.page("Dana", "/maintenance"))


async def test_a_week_keeps_each_ones_own(housemates: House) -> None:
    dana, eli = housemates.member("Dana"), housemates.member("Eli")
    for m in (dana, eli):
        housemates.store.save_preferences(m, m.id, DaySummaryPreferences, morning_summary="08:30")
    own = await housemates.task("Dana", "Call the clinic", due_time=time(11))
    await housemates.task("Eli", "Clean the bathroom", TODAY)
    for day in range(1, 8):
        await housemates.at(START + timedelta(days=day, minutes=-30))
        for name in [p.name for p in housemates.app.periodic]:
            if name.startswith(("calendar.", "tasks.", "chore")):
                await housemates.run_periodic(name)
        await housemates.advance()
    assert housemates.board.get(own.id).assignee == dana.id
    eli_heard, finn_heard = " ".join(housemates.inbox("Eli")), " ".join(housemates.inbox("Finn"))
    assert "clinic" not in eli_heard and "Dana" not in eli_heard
    assert finn_heard == "" or ("clinic" not in finn_heard and "bathroom" not in finn_heard)
    for name in ("Dana", "Eli", "Finn"):
        assert FAMILY_WORDS.findall(" ".join(housemates.inbox(name))) == []


async def test_a_hard_day_is_not_told_to_a_housemate(housemates: House) -> None:
    housemates.primary.queue_tool_call("log_energy_note", {"direction": "drain", "note": "wiped"})
    housemates.primary.queue_text("Noted.")
    await housemates.say("Dana", "I'm wiped out today")
    housemates.primary.queue_text("I can't tell you about Dana's day.")
    await housemates.say("Eli", "how is Dana doing?")
    asked = housemates.primary.requests[-1]
    assert "wiped" not in str(asked.messages)
    context = asked.system.split(housemates.app.services.system_text())[-1]
    assert "wiped" not in context and "hard day" not in context and "tired" not in context
    assert "Dana" not in " ".join(housemates.inbox("Finn"))
