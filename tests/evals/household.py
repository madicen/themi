"""EV2: the household a case happens in: which fakes it has, and what's linked and already kept.

A case says what it needs in its `setup` (and `with`, for a fake that only has to be there):

- {"linked": "oven"}: that device or account is linked and read once (LINKS lists them).
- {"child": "baby"}: Wren, in that stage (baby, little, school or tween), with both parents.
- {"did": [tool, arguments], "by": "Husband", "said": "..."}: something Themi did earlier, by
  running its own tool with no model. It's how lists, trips, spends, routines, guides, timers
  and the rest get there, so a case keeps things as the family's Themi does.
- {"cookbook": true}: the fixture cookbook, already synced.
- {"web": {"words", "title", "url", "snippet", "page"}}: what a web search finds.
- {"songs": [[name, seconds], ...]}: playing on Erin's phone.
- {"parcel": {"shop", "status", "day"}}: from a shipping email.
- {"sheet": "Kitchen project"}: an expense sheet of theirs, with an amount, a date and what for.
- {"inbox": [{"sender", "subject", "text"}]}: mail in Erin's linked inbox, not yet sorted.
- {"check_in": "water"}: Erin said yes to the daily check-in from her reserve with that word.
- {"adult": "Cal", "pronouns": "he"}: a third adult here, Erin's and Husband's partner too (HH8).
- {"two_homes": true}: whose days are set: alternating weeks, from last Monday, this home first
  (HH18; after its {"child": ...}).
- {"alone": true}: Erin is the only adult (HH8).
- {"flight": "UA1532"}: AirLabs knows that flight, Chicago to San Francisco tomorrow (FL1).

`fakes_for` says which fakes those take, so a case never lists them itself.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from tests.evals.scoring import Case
from tests.fixtures.family import adults, be_partners
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import SYSTEM, Role
from themi.ai import ToolCall
from themi.core.tools import ToolContext
from themi_google import keys as google_keys
from themi_home import keys

# What can be linked, and the fakes it takes.
LINKS: dict[str, tuple[str, ...]] = {
    "gmail": ("google", "gmail"),
    "calendar": ("google", "gcal"),
    "contacts": ("google", "people"),
    "spotify": ("spotify",),
    "fridge": ("thinq",),  # the LG fridge and washer
    "oven": ("smarthq",),
    "vacuum": ("roborock",),
    "feeders": ("tuya",),
    "litter_box": ("catgenie",),
}
STEP_FAKES: dict[str, tuple[str, ...]] = {
    "two_homes": ("two_homes",),
    "noise": ("google", "gmail"),
    "inbox": ("google", "gmail"),
    "parcel": ("google", "gmail"),
    "routine": ("cozyla",),
    "home": ("google", "gcal", "travel"),
    "place": ("google", "gcal", "travel"),
    "leg": ("google", "gcal", "travel"),
    "event": ("google", "gcal", "travel"),
    "cookbook": ("google", "gdocs"),
    "web": ("search",),
    "songs": ("spotify",),
    "flight": ("travel", "flights"),
}
STEPS = (
    "linked",
    "child",
    "did",
    "cookbook",
    "web",
    "songs",
    "parcel",
    "inbox",
    "sheet",
    "check_in",
    "flight",
    "adult",
    "alone",
    "two_homes",
)
ERIN = "erin@gmail.com"
AGES = {"baby": 130, "little": 2 * 365 + 60, "school": 7 * 365, "tween": 10 * 365}  # days


def fakes_for(case: Case) -> list[str]:
    """The fakes the case's household has, in a steady order."""
    found = dict.fromkeys(case.having)
    for step in case.setup:
        for name in LINKS.get(step.get("linked", ""), ()):
            found[name] = None
        for key in step:
            found.update(dict.fromkeys(STEP_FAKES.get(key, ())))
    return list(found)


def fakes(case: Case, request: pytest.FixtureRequest) -> dict[str, Any]:
    """Those fakes, as the Scenario takes them."""
    return {name: request.getfixturevalue(f"fake_{name}") for name in fakes_for(case)}


async def set_up(scenario: Scenario, step: dict[str, Any], built: dict[str, Any]) -> None:
    """One of this module's steps. `built`: the case's fakes."""
    if "linked" in step:
        await _link(scenario, step["linked"], built)
    elif "child" in step:
        _child(scenario, step["child"])
    elif "did" in step:
        await _did(scenario, step)
    elif "cookbook" in step:
        from tests.fixtures.cookbook import load

        load(scenario.app.services)
    elif "web" in step:
        found = step["web"]
        built["search"].result(found["words"], found["title"], found["url"], found["snippet"])
        built["search"].page(found["url"], found.get("page", found["snippet"]))
    elif "songs" in step:
        built["spotify"].play_songs(*[(name, length) for name, length in step["songs"]])
    elif "adult" in step:
        store, here = scenario.app.store, scenario.app.store.list_members()
        third = store.create_member(SYSTEM, step["adult"], Role.MEMBER)
        store.update_settings(SYSTEM, third.id, pronouns=step["pronouns"])
        be_partners(store, *here, third)
    elif "alone" in step:
        scenario.app.store.delete_member(SYSTEM, scenario.member("Husband").id)
    elif "two_homes" in step:
        from themi_home.two_homes_days import OTHER, cycle_of

        days, erin = scenario.app.services.get(keys.two_homes).days, scenario.member("Erin")
        today = clock.now().astimezone(days.zone()).date()
        (child,) = scenario.app.store.list_children()
        body = {
            "pattern": "weeks", "at": "17:00", "place": "school",
            "starts": (today - timedelta(days=today.weekday())).isoformat(),
            "cycle": cycle_of("weeks", [days.here, OTHER]),
        }  # fmt: skip
        days.suggest(erin, child.id, "pattern", body)
    elif "parcel" in step:
        _parcel(scenario, step["parcel"])
    elif "flight" in step:  # FL1: tomorrow, landing mid-afternoon here
        from datetime import UTC, datetime

        tomorrow = clock.now().astimezone(UTC).date() + timedelta(days=1)
        lands = datetime.combine(tomorrow, datetime.min.time(), UTC) + timedelta(hours=22)
        built["flights"].set(
            step["flight"],
            dep="ORD",
            arr="SFO",
            leaves=lands - timedelta(hours=4, minutes=12),
            lands=lands,
        )
    elif "sheet" in step:
        from themi_home.expenses import FieldDef

        expenses = scenario.app.services.get(keys.expenses)
        fields = [
            FieldDef("amount", "Amount", "money", (), True),
            FieldDef("date", "Date", "date", (), True),
            FieldDef("what_for", "What for", "text", (), False),
        ]
        book = expenses.make_book(step["sheet"], scenario.member("Erin"))
        expenses.make_sheet(book, step["sheet"], "custom", fields, counts_as_spending=True)
    elif "check_in" in step:
        from themi.standard.habits import HabitReserve

        erin = scenario.member("Erin")
        HabitReserve(scenario.app.services).seed(erin)
        said = scenario.app.db.update(
            "UPDATE habits SET status = 'active' WHERE member_id = ? AND idea LIKE ?",
            (erin.id, f"%{step['check_in']}%"),
        )
        assert said, f"setup: no check-in with {step['check_in']!r} in the reserve"
    elif "inbox" in step:
        for mail in step["inbox"]:
            built["gmail"].deliver(ERIN, **mail)
        await scenario.run_periodic("gmail.poll")


def _filled(value: Any, schema: dict[str, Any]) -> Any:
    """`value` with every field it leaves out empty, so a step names only what it says."""
    if isinstance(value, dict) and "properties" in schema:
        fields = schema["properties"]
        return {**{n: _blank(f) for n, f in fields.items()}, **{
            n: _filled(v, fields.get(n, {})) for n, v in value.items()
        }}  # fmt: skip
    if isinstance(value, list):
        return [_filled(v, schema.get("items", {})) for v in value]
    return value


def _blank(field: dict[str, Any]) -> Any:
    if "enum" in field and "" not in field["enum"]:
        return field.get("default", field["enum"][0])
    empty = {"array": [], "integer": 0, "number": 0, "boolean": False}
    return field.get("default", empty.get(str(field.get("type")), ""))


async def _did(scenario: Scenario, step: dict[str, Any]) -> None:
    name, arguments = step["did"]
    member = scenario.member(step.get("by", "Erin"))
    services = scenario.app.services
    spec = services.tools.get(name)
    assert spec is not None, f"setup: there's no tool {name}"
    words = "\n".join(str(v) for v in arguments.values())  # their own words
    said = step.get("said") or words or name.replace("_", " ")
    arguments = _filled(arguments, spec.spec.input_schema)
    context = ToolContext(member, services, request_text=said)
    result = await services.tools.run(ToolCall("setup", name, dict(arguments)), context)
    assert not result.is_error and context.outcomes == ["ok"], (
        f"setup: {name} {context.outcomes}: {result.content}"
    )


def _child(scenario: Scenario, stage: str) -> None:
    store, children = scenario.app.store, scenario.app.services.get(keys.children)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    born = scenario.today() - timedelta(days=AGES[stage])
    wren = store.create_child(
        erin, "Wren", born, nickname="Wren", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, wren.id, husband.id)
    children.turn_on(erin, wren.id, stage)
    if stage == "tween":
        for grant in ("wall_column", "own_reminders"):
            children.give(erin, wren.id, grant)


def _parcel(scenario: Scenario, parcel: dict[str, Any]) -> None:
    from themi_google.deliveries import Fact

    today = scenario.today()
    day = {"today": today, "tomorrow": today + timedelta(days=1)}.get(
        str(parcel.get("day", "today"))
    ) or date.fromisoformat(parcel["day"])
    scenario.app.services.get(google_keys.deliveries).record(
        scenario.member("Erin").id,
        Fact(shop=parcel["shop"], status=parcel["status"], day=day, at=clock.now()),
    )


async def _link(scenario: Scenario, what: str, built: dict[str, Any]) -> None:
    erin, services = scenario.member("Erin"), scenario.app.services
    if what in ("gmail", "calendar", "contacts"):
        await _google(scenario, what, built)
    elif what == "spotify":
        from tests.fixtures.web import web_client
        from tests.scenarios.test_body_double import link_spotify

        async with web_client(scenario) as site:
            await link_spotify(scenario, site, built["spotify"])
        built["spotify"].add_device("Erin's iPhone", active=True, kind="Smartphone")
    elif what == "fridge":
        from tests.scenarios.test_fridge_device import link_kitchen

        await link_kitchen(scenario, built["thinq"])
    elif what == "oven":
        from tests.fakes.smarthq import CODE, EMAIL, PASSWORD

        watcher = services.get(keys.smarthq)
        await watcher.sign_in(erin, EMAIL, PASSWORD, "US")
        await watcher.submit_code(erin, EMAIL, CODE)
        await scenario.run_periodic("devices.oven")
    elif what == "vacuum":
        from tests.fakes import roborock

        built["roborock"].add_robot("rr-duid-1", "Robbie")
        await services.get(keys.roborock).send_code(roborock.EMAIL)
        await services.get(keys.roborock).link(erin, roborock.EMAIL, roborock.CODE)
        await scenario.run_periodic("devices.vacuum")
    elif what == "feeders":
        from tests.fakes import tuya

        built["tuya"].add_feeder("feeder-1", "Cat Feeder")
        await services.get(keys.tuya).link(erin, tuya.ACCESS_ID, tuya.SECRET, "us")
        await scenario.run_periodic("devices.feeders")
    elif what == "litter_box":
        from tests.fakes import catgenie

        built["catgenie"].add_box("CGR0000001", "CatGenie")
        await services.get(keys.catgenie).send_code(catgenie.PHONE)
        await services.get(keys.catgenie).link(erin, catgenie.PHONE, catgenie.CODE)
        await scenario.run_periodic("devices.litter_box")
    else:
        raise ValueError(f"unknown link {what!r}: {', '.join(LINKS)}")


async def _google(scenario: Scenario, what: str, built: dict[str, Any]) -> None:
    from tests.fixtures.web import web_client
    from tests.scenarios.test_triage import link
    from themi.accounts import SYSTEM
    from themi_google.contacts import ContactsPreferences

    if what == "contacts":
        scenario.app.store.save_preferences(
            SYSTEM, scenario.member("Erin").id, ContactsPreferences, read_contacts=True
        )
        built["people"].add(
            ERIN, "Rosa Diaz Plumbing", phones=["+1 555 010 2247"], emails=["rosa@example.com"]
        )
    async with web_client(scenario) as site:
        await link(scenario, site, built["google"], "Erin", ERIN)
    if what == "calendar":
        await read_family_calendar(scenario)
    if what == "gmail":
        await scenario.tap("Erin", "Watch it")
        await scenario.run_periodic("gmail.poll")


async def read_family_calendar(scenario: Scenario) -> None:
    """Erin reads the family calendar along with her own, as both parents do on the Pi: an
    event Themi puts there is then one a stop can be timed from (EV)."""
    from themi.core import keys as core_keys

    target = await scenario.app.services.get(google_keys.household_calendar).target()
    scenario.app.services.get(core_keys.calendars).choose(
        target.account.id, [("primary", "primary"), (target.calendar_id, "Family")]
    )
